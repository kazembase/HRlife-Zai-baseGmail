import uuid

from django.contrib.auth import authenticate, login, logout
from django.http import FileResponse, Http404
from django.middleware.csrf import get_token
from django.views.decorators.csrf import ensure_csrf_cookie
from django.utils.decorators import method_decorator
from rest_framework import serializers, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import ValidationError
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView
from django.conf import settings

from . import engine, services
from .models import Application, Job


# ---------- permissions / auth helpers ----------
class HasAnyRole(BasePermission):
    message = "no role assigned"

    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.roles.exists())


class CsrfEnforcedSession(SessionAuthentication):
    """Enforce CSRF even for not-yet-authenticated requests (login CSRF)."""

    def authenticate(self, request):
        self.enforce_csrf(request)
        return None


class ApplyThrottle(AnonRateThrottle):
    scope = "apply"


class LoginThrottle(AnonRateThrottle):
    scope = "login"


# ---------- serializers ----------
def _defn(ctx, version):
    cache = ctx.setdefault("_defs", {})
    if version.pk not in cache:
        cache[version.pk] = version.parsed()
    return cache[version.pk]


class ApplicationListSerializer(serializers.ModelSerializer):
    job = serializers.SerializerMethodField()
    current_step_name = serializers.SerializerMethodField()

    class Meta:
        model = Application
        fields = ["id", "case_number", "job", "applicant_name", "source", "status",
                  "current_step", "current_step_name", "created_at"]

    def get_job(self, a):
        return {"id": str(a.job_id), "title": a.job.title}

    def get_current_step_name(self, a):
        return _defn(self.context, a.workflow_version).steps[a.current_step].name


class ApplicationDetailSerializer(ApplicationListSerializer):
    events = serializers.SerializerMethodField()
    available_actions = serializers.SerializerMethodField()
    has_resume = serializers.SerializerMethodField()
    workflow = serializers.SerializerMethodField()

    class Meta(ApplicationListSerializer.Meta):
        fields = ApplicationListSerializer.Meta.fields + [
            "phone", "email", "portfolio_url", "linkedin_url", "motivation",
            "has_resume", "closed_at", "events", "available_actions", "workflow"]

    def get_workflow(self, a):
        d = _defn(self.context, a.workflow_version)
        return {"initial": d.initial,
                "steps": [{"key": s.key, "name": s.name, "is_terminal": s.is_terminal, "outcome": s.outcome}
                          for s in d.steps.values()]}

    def get_has_resume(self, a):
        return bool(a.resume)

    def get_events(self, a):
        steps = _defn(self.context, a.workflow_version).steps
        name = lambda k: steps[k].name if k in steps else k
        return [{"from_step": e.from_step, "to_step": e.to_step, "branch": e.branch_label,
                 "from_step_name": name(e.from_step) if e.from_step else "", "to_step_name": name(e.to_step),
                 "actor": e.actor.username if e.actor else None, "reason": e.reason,
                 "at": e.created_at} for e in a.events.select_related("actor")]

    def get_available_actions(self, a):
        return [{"label": b.label, "requires_reason": b.requires_reason}
                for b in services.available_actions(a, self.context["request"].user)]


class ApplySerializer(serializers.Serializer):
    applicant_name = serializers.CharField(max_length=200)
    phone = serializers.RegexField(r"^[0-9۰-۹+\-\s()]{7,20}$", max_length=20)
    email = serializers.EmailField(required=False, allow_blank=True)
    resume = serializers.FileField()
    portfolio_url = serializers.URLField(required=False, allow_blank=True, max_length=300)
    linkedin_url = serializers.URLField(required=False, allow_blank=True, max_length=300)
    motivation = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    website = serializers.CharField(required=False, allow_blank=True)  # honeypot

    def validate_resume(self, f):
        if f.size > settings.MAX_RESUME_BYTES:
            raise ValidationError("file too large")
        if not f.name.lower().endswith(".pdf"):
            raise ValidationError("only PDF is accepted")
        head = f.read(5); f.seek(0)
        if head != b"%PDF-":
            raise ValidationError("file is not a valid PDF")
        return f


class AdvanceSerializer(serializers.Serializer):
    branch_label = serializers.CharField()
    expected_step = serializers.CharField()
    reason = serializers.CharField(required=False, allow_blank=True, max_length=2000)


# ---------- public portal ----------
class PortalJobList(ListAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    pagination_class = None

    def get_queryset(self):
        return Job.objects.filter(status=Job.Status.ACTIVE, versions__is_active=True).distinct()

    def list(self, request, *a, **k):
        return Response([{"id": str(j.id), "title": j.title, "description": j.description}
                         for j in self.get_queryset()])


class PortalApply(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ApplyThrottle]

    def post(self, request, job_id):
        try:
            job = Job.objects.get(pk=job_id, status=Job.Status.ACTIVE)
        except (Job.DoesNotExist, ValueError, ValidationError):
            raise Http404
        ser = ApplySerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        if d.get("website"):  # bot filled the hidden field: pretend success, store nothing
            return Response({"status": "received"}, status=status.HTTP_201_CREATED)
        try:
            app = services.create_application(
                job=job, applicant_name=d["applicant_name"], phone=d["phone"], source=Application.Source.PORTAL,
                email=d.get("email", ""), resume=d["resume"], portfolio_url=d.get("portfolio_url", ""),
                linkedin_url=d.get("linkedin_url", ""), motivation=d.get("motivation", ""))
        except (services.NoActiveWorkflow, services.JobNotActive):
            raise Http404
        return Response({"status": "received", "case_number": app.case_number}, status=status.HTTP_201_CREATED)


# ---------- session auth ----------
@method_decorator(ensure_csrf_cookie, name="dispatch")
class Me(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]

    def get(self, request):
        u = request.user
        if not u.is_authenticated:
            return Response({"authenticated": False, "csrf_token": get_token(request)})
        return Response({"authenticated": True, "username": u.username, "roles": sorted(services.user_roles(u)),
                         "csrf_token": get_token(request)})


class Login(APIView):
    authentication_classes = [CsrfEnforcedSession]
    permission_classes = [AllowAny]
    throttle_classes = [LoginThrottle]

    def post(self, request):
        user = authenticate(request, username=str(request.data.get("username", "")),
                            password=str(request.data.get("password", "")))
        if user is None or not user.is_active:
            return Response({"detail": "invalid credentials"}, status=status.HTTP_400_BAD_REQUEST)
        login(request, user)  # rotates the session key
        return Response({"username": user.username, "roles": sorted(services.user_roles(user))})


class Logout(APIView):
    def post(self, request):
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------- staff API ----------
class StaffMixin:
    permission_classes = [IsAuthenticated, HasAnyRole]

    def get_serializer_context(self):
        return {"request": self.request}


def _uuid_param(request, name):
    v = request.query_params.get(name)
    if not v:
        return None
    try:
        return uuid.UUID(v)
    except ValueError:
        raise ValidationError({name: "invalid UUID"})


class ApplicationList(StaffMixin, ListAPIView):
    serializer_class = ApplicationListSerializer

    def get_queryset(self):
        qs = services.visible_applications(self.request.user).select_related("job", "workflow_version").order_by("-created_at", "-id")
        p = self.request.query_params
        if (job := _uuid_param(self.request, "job")):
            qs = qs.filter(job_id=job)
        for field in ("status", "source"):
            if p.get(field):
                qs = qs.filter(**{field: p[field]})
        if p.get("step"):
            qs = qs.filter(current_step=p["step"])
        if p.get("q"):
            q = p["q"].strip()
            qs = qs.filter(applicant_name__icontains=q) | qs.filter(case_number__icontains=q)
        return qs

    def get_serializer(self, *a, **k):
        k["context"] = {**self.get_serializer_context(), "_defs": {}}
        return super().get_serializer(*a, **k)


class MyTasks(ApplicationList):
    def get_queryset(self):
        return services.actionable_for(self.request.user).select_related("job", "workflow_version").order_by("created_at", "id")


class JobList(StaffMixin, ListAPIView):
    """Jobs visible to the current role-holder (roadmap §11.6 step 2: job-based access)."""
    pagination_class = None

    def list(self, request, *a, **k):
        qs = services.visible_jobs(self.request.user).order_by("title")
        return Response([{"id": str(j.id), "title": j.title, "status": j.status,
                          "can_design": services.can_design_workflow(request.user, j)} for j in qs])


# ---------- workflow designer (roadmap §11.6 step 4) ----------
def _designable_job(request, job_id):
    """The job inside the caller's visibility scope, else 404 (out-of-scope jobs
    look nonexistent, same rule as cases since §11.6 step 2)."""
    try:
        return services.visible_jobs(request.user).get(pk=job_id)
    except (Job.DoesNotExist, ValueError, ValidationError):
        raise Http404


class WorkflowDetail(StaffMixin, APIView):
    """GET the active workflow definition of a job; POST publishes a new immutable
    version (full engine validation; nothing is stored on validation failure)."""

    FORBIDDEN = {"detail": "workflow design is not allowed for your roles on this job"}

    def _job(self, request, job_id):
        job = _designable_job(request, job_id)
        if not services.can_design_workflow(request.user, job):
            return Response(self.FORBIDDEN, status=status.HTTP_403_FORBIDDEN)
        return job

    def get(self, request, job_id):
        r = self._job(request, job_id)
        if isinstance(r, Response):
            return r
        version = r.versions.filter(is_active=True).first()
        return Response({"job": {"id": str(r.pk), "title": r.title},
                         "version": version.version if version else 0,
                         "definition": version.definition if version else None})

    def post(self, request, job_id):
        r = self._job(request, job_id)
        if isinstance(r, Response):
            return r
        if not isinstance(request.data, dict):
            raise ValidationError({"definition": "must be a JSON object"})
        try:
            version = services.publish_workflow(r, request.data, actor=request.user)
        except engine.InvalidDefinition as e:
            return Response({"error": "invalid_definition", "errors": e.errors},
                            status=status.HTTP_400_BAD_REQUEST)
        return Response({"job": {"id": str(r.pk), "title": r.title}, "version": version.version},
                        status=status.HTTP_201_CREATED)


class Funnel(StaffMixin, ListAPIView):
    """Funnel dashboard: open cases per step of each visible job's active workflow (§11.6 step 3)."""
    pagination_class = None

    def list(self, request, *a, **k):
        return Response(services.funnel_for_user(self.request.user))


class ApplicationDetail(StaffMixin, RetrieveAPIView):
    serializer_class = ApplicationDetailSerializer
    lookup_field = "pk"

    def get_queryset(self):
        return services.visible_applications(self.request.user).select_related("job", "workflow_version")


class ApplicationResume(StaffMixin, APIView):
    def get(self, request, pk):
        try:
            app = services.visible_applications(request.user).get(pk=pk)
        except (Application.DoesNotExist, ValueError):
            raise Http404
        if not app.resume:
            raise Http404
        resp = FileResponse(app.resume.open("rb"), content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="{app.case_number}.pdf"'
        resp["X-Content-Type-Options"] = "nosniff"
        return resp


class ApplicationAdvance(StaffMixin, APIView):
    ERRORS = {
        services.StaleStep: (409, "stale_step"), services.NotActionable: (409, "not_actionable"),
        engine.TransitionDenied: (403, "forbidden_role"), engine.ReasonRequired: (400, "reason_required"),
        engine.UnknownBranch: (400, "unknown_branch"), engine.TerminalStep: (409, "terminal"),
    }

    def post(self, request, pk):
        ser = AdvanceSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        try:
            scoped = services.visible_applications(request.user).filter(pk=pk).exists()
        except ValueError:  # malformed UUID
            scoped = False
        if not scoped:
            raise Http404
        try:
            app = services.advance(application_id=pk, branch_label=d["branch_label"], actor=request.user,
                                   expected_step=d["expected_step"], reason=d.get("reason", ""))
        except Application.DoesNotExist:
            raise Http404
        except tuple(self.ERRORS) as e:
            code, name = next(v for k, v in self.ERRORS.items() if isinstance(e, k))
            return Response({"error": name, "detail": str(e)}, status=code)
        return Response(ApplicationDetailSerializer(app, context={"request": request, "_defs": {}}).data)
