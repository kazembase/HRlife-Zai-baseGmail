from collections import defaultdict

from django.db import IntegrityError, transaction
from django.db.models import Count, Max, Prefetch, Q
from django.utils import timezone

from . import engine
from .models import Application, AuditEvent, Job, Role, WorkflowVersion, new_case_number


class NoActiveWorkflow(engine.WorkflowError):
    pass


class JobNotActive(engine.WorkflowError):
    pass


class StaleStep(engine.WorkflowError):
    """The caller acted on an outdated view of the case (someone else moved it)."""


class NotActionable(engine.WorkflowError):
    pass


# Roles that oversee the whole organization; job scoping does not restrict them.
ORG_WIDE_ROLES = frozenset({Role.RECRUITMENT_MANAGER, Role.HR_DEPUTY, Role.BOARD_CHAIR, Role.IT_ADMIN})


@transaction.atomic
def publish_workflow(job: Job, definition: dict, actor=None) -> WorkflowVersion:
    engine.load(definition)  # raises InvalidDefinition with all problems
    job = Job.objects.select_for_update().get(pk=job.pk)
    last = job.versions.aggregate(m=Max("version"))["m"] or 0
    job.versions.filter(is_active=True).update(is_active=False)
    return WorkflowVersion.objects.create(job=job, version=last + 1, definition=definition,
                                          is_active=True, created_by=actor)


def create_application(*, job: Job, applicant_name: str, phone: str, source: str, email: str = "",
                       resume=None, portfolio_url: str = "", linkedin_url: str = "",
                       motivation: str = "") -> Application:
    if job.status != Job.Status.ACTIVE:
        raise JobNotActive(str(job.pk))
    version = job.versions.filter(is_active=True).first()
    if version is None:
        raise NoActiveWorkflow(str(job.pk))
    defn = version.parsed()
    for attempt in range(5):
        try:
            with transaction.atomic():
                app = Application.objects.create(
                    case_number=new_case_number(timezone.localdate()), job=job, workflow_version=version,
                    applicant_name=applicant_name.strip(), phone=phone.strip(), email=email.strip(),
                    source=source, current_step=defn.initial, resume=resume or "",
                    portfolio_url=portfolio_url, linkedin_url=linkedin_url, motivation=motivation)
                AuditEvent.objects.create(application=app, from_step="", to_step=defn.initial, branch_label="created")
                return app
        except IntegrityError:
            if attempt == 4:
                raise


@transaction.atomic
def advance(*, application_id, branch_label: str, actor, expected_step: str, reason: str = "") -> Application:
    app = Application.objects.select_for_update().select_related("workflow_version").get(pk=application_id)
    if app.current_step != expected_step:
        raise StaleStep(f"case is at '{app.current_step}', not '{expected_step}'")
    if app.status != Application.Status.OPEN:
        raise NotActionable(f"case status is '{app.status}'")
    defn = app.workflow_version.parsed()
    roles = set(actor.roles.values_list("role", flat=True))
    t = engine.next_step(defn, app.current_step, branch_label, roles, reason)

    app.current_step = t.to_key
    target = defn.steps[t.to_key]
    fields = ["current_step"]
    if target.is_terminal:
        app.status = Application.Status.COMPLETED if target.outcome == "accepted" else Application.Status.REJECTED
        app.closed_at = timezone.now()
        fields += ["status", "closed_at"]
    app.save(update_fields=fields)
    AuditEvent.objects.create(application=app, from_step=t.from_key, to_step=t.to_key,
                              branch_label=t.label, actor=actor, reason=t.reason)
    return app


def available_actions(app: Application, actor) -> list[engine.Branch]:
    """Branches the actor may take right now (for the UI to render buttons)."""
    if app.status != Application.Status.OPEN:
        return []
    step = app.workflow_version.parsed().steps[app.current_step]
    roles = set(actor.roles.values_list("role", flat=True))
    return list(step.branches) if step.role in roles else []


def user_roles(user) -> set[str]:
    return set(user.roles.values_list("role", flat=True))


def actionable_for(user):
    """Open cases whose current step is owned by one of the user's roles AND are inside
    the user's job scope ("my pending decisions"; roadmap §11.6 step 2)."""
    roles = user_roles(user)
    q = Q(pk__in=[])
    versions = WorkflowVersion.objects.filter(application__status=Application.Status.OPEN).distinct()
    for v in versions:
        keys = [k for k, s in v.parsed().steps.items() if not s.is_terminal and s.role in roles]
        if keys:
            q |= Q(workflow_version=v, current_step__in=keys)
    qs = Application.objects.filter(status=Application.Status.OPEN).filter(q)
    if not (roles & ORG_WIDE_ROLES):
        qs = qs.filter(job__assignments__user=user)
    return qs.distinct()


def visible_applications(user):
    """Job-scoped visibility (roadmap §11.6 step 2): org-wide roles see every case;
    anyone else only the cases of the jobs they are assigned to. Out-of-scope cases
    are treated as nonexistent (404), never as "forbidden" (403)."""
    if user_roles(user) & ORG_WIDE_ROLES:
        return Application.objects.all()
    return Application.objects.filter(job__assignments__user=user).distinct()


def visible_jobs(user):
    """Jobs the user may work on (same rule as visible_applications)."""
    if user_roles(user) & ORG_WIDE_ROLES:
        return Job.objects.all()
    return Job.objects.filter(assignments__user=user).distinct()


def can_design_workflow(user, job: Job) -> bool:
    """Workflow designer access (§11.6 step 4): organization-wide roles may design
    any job's workflow; a job_owner assigned to the job designs their own job.
    Other job-scoped staff (e.g. recruiters) work cases but never change the graph."""
    roles = user_roles(user)
    if roles & ORG_WIDE_ROLES:
        return True
    return job.assignments.filter(user=user, role=Role.JOB_OWNER).exists()


def funnel_for_user(user):
    """Funnel dashboard data (§11.6 step 3): for every job inside the caller's
    scope, the active workflow's ordered steps with open-case counts ("mine" =
    steps owned by the caller's roles) plus per-status totals. Jobs without an
    active workflow version report an empty step list."""
    roles = user_roles(user)
    jobs = (visible_jobs(user)
            .prefetch_related(Prefetch("versions", queryset=WorkflowVersion.objects.filter(is_active=True),
                                       to_attr="active_versions")))
    per_step = defaultdict(int)
    per_status = defaultdict(int)
    for row in (visible_applications(user)
                .values("job_id", "current_step", "status")
                .annotate(n=Count("id"))):
        per_status[(row["job_id"], row["status"])] += row["n"]
        if row["status"] == Application.Status.OPEN:
            per_step[(row["job_id"], row["current_step"])] += row["n"]
    out = []
    for job in jobs:
        version = job.active_versions[0] if job.active_versions else None
        steps = []
        if version:
            for key, s in version.parsed().steps.items():
                open_n = per_step[(job.pk, key)]
                steps.append({"key": key, "name": s.name, "open": open_n,
                              "mine": open_n if (not s.is_terminal and s.role in roles) else 0,
                              "is_terminal": s.is_terminal, "outcome": s.outcome})
        out.append({"job": {"id": str(job.pk), "title": job.title, "status": job.status},
                    "steps": steps,
                    "totals": {st: per_status[(job.pk, st)]
                               for st in ("open", "paused", "closed", "completed", "rejected")}})
    return out
