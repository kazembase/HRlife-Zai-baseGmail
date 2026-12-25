import secrets
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from . import engine


class Role(models.TextChoices):
    JOB_OWNER = "job_owner", "مالک شغل"
    RECRUITER = "recruiter", "کارشناس جذب"
    RECRUITMENT_MANAGER = "recruitment_manager", "مدیر جذب"
    HR_DEPUTY = "hr_deputy", "معاونت منابع انسانی"
    BOARD_CHAIR = "board_chair", "رئیس هیئت‌مدیره"
    ADMINISTRATION = "administration", "امور اداری"
    IT_ADMIN = "it_admin", "مدیر فنی"


class UserRole(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="roles")
    role = models.CharField(max_length=32, choices=Role.choices)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "role"], name="uniq_user_role")]


class Job(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "فعال"
        DRAFT = "draft", "پیش‌نویس"
        CLOSED = "closed", "بسته"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title


class JobAssignment(models.Model):
    """Job-scoped access (roadmap §11.6 step 2): which user works on which job.
    Users holding an organization-wide role see every job without an assignment row."""

    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="assignments")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="job_assignments")
    role = models.CharField(max_length=32, choices=Role.choices)  # the capacity this user holds on the job
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["job", "user", "role"], name="uniq_job_assignment")]


class WorkflowVersion(models.Model):
    """Immutable, versioned workflow definition of one job. Applications pin the
    version they started with, so editing a workflow never rewires cases in flight."""

    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="versions")
    version = models.PositiveIntegerField()
    definition = models.JSONField()
    is_active = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["job", "version"], name="uniq_job_version"),
            models.UniqueConstraint(fields=["job"], condition=Q(is_active=True), name="one_active_version_per_job"),
        ]

    def parsed(self) -> engine.Definition:
        return engine.load(self.definition)

    def save(self, *args, **kwargs):
        if self._state.adding:
            engine.load(self.definition)  # never persist an invalid definition
        elif self.pk and WorkflowVersion.objects.filter(pk=self.pk).exclude(definition=self.definition).exists():
            raise ValueError("workflow versions are immutable; publish a new version")
        super().save(*args, **kwargs)


def resume_path(instance, filename):
    return f"resumes/{instance.id}.pdf"  # server-chosen name: never trust the uploaded one


def new_case_number(today) -> str:
    return f"CAR-{today:%Y%m%d}-{secrets.token_hex(3).upper()}"


class Application(models.Model):
    class Source(models.TextChoices):
        MANUAL = "manual", "ورود دستی"
        JOBVISION = "jobvision", "جاب‌ویژن"
        JOBINJA = "jobinja", "جابینجا"
        PORTAL = "portal", "درگاه HRLIFEIRAN"

    class Status(models.TextChoices):
        OPEN = "open", "باز"
        PAUSED = "paused", "متوقف برای بررسی"
        CLOSED = "closed", "مختومه"
        COMPLETED = "completed", "تکمیل‌شده"
        REJECTED = "rejected", "ردشده"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case_number = models.CharField(max_length=32, unique=True)
    job = models.ForeignKey(Job, on_delete=models.PROTECT, related_name="applications")
    workflow_version = models.ForeignKey(WorkflowVersion, on_delete=models.PROTECT)
    applicant_name = models.CharField(max_length=200)
    phone = models.CharField(max_length=32)
    email = models.EmailField(blank=True)
    source = models.CharField(max_length=16, choices=Source.choices)
    resume = models.FileField(upload_to=resume_path, blank=True)
    portfolio_url = models.URLField(blank=True)
    linkedin_url = models.URLField(blank=True)
    motivation = models.TextField(blank=True)
    current_step = models.CharField(max_length=64)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["job", "current_step"]), models.Index(fields=["status"])]


class AuditEvent(models.Model):
    """Append-only history of every state change."""

    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="events")
    from_step = models.CharField(max_length=64, blank=True)
    to_step = models.CharField(max_length=64)
    branch_label = models.CharField(max_length=100)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("audit events are append-only")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("audit events are append-only")
