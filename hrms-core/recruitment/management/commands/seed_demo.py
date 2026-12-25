"""Create a throw-away demo dataset (users per role, one job, six cases at different stages).

Passwords are random and printed once; nothing secret is stored in the repo."""
import json
import secrets
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from recruitment import services
from recruitment.models import Application, Job, JobAssignment, UserRole

WORKFLOW = Path(__file__).resolve().parents[2] / "fixtures" / "workflow.recruitment.json"
DEMO_USERS = {"demo_recruiter": "recruiter", "demo_hr_deputy": "hr_deputy",
              "demo_board_chair": "board_chair", "demo_administration": "administration"}
TITLE = "مهندس فرایند تولید (دمو)"
# (applicant, [(branch label, role, reason), ...])
FIRST = [("تکمیل و بازبینی مدارک", "recruiter", ""), ("ادامه", "recruiter", ""), ("ادامه", "recruiter", "")]
UPTO_HR = FIRST + [("نتیجه آماده", "recruiter", ""), ("ادامه", "recruiter", ""), ("ادامه", "recruiter", "")]
CASES = [
    ("نوید طمبوشی", []),
    ("پارسا رادمنش", FIRST),
    ("سارا احمدی", UPTO_HR),
    ("مینا کریمی", UPTO_HR + [("تأیید با دلیل", "hr_deputy", "مطابق معیارها")]),
    ("رضا محمدی", UPTO_HR + [("رد با دلیل", "hr_deputy", "عدم تطابق با معیارهای مصوب")]),
    ("الهام صادقی", UPTO_HR + [("تأیید با دلیل", "hr_deputy", "مطابق معیارها"), ("تأیید", "board_chair", ""),
                               ("ادامه", "recruiter", ""), ("ثبت رسید", "administration", "")]),
]


class Command(BaseCommand):
    help = "Seed demo users, a job with the reference workflow and six sample cases."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="delete previous demo data first")

    @transaction.atomic
    def handle(self, *args, reset=False, **opts):
        User = get_user_model()
        exists = User.objects.filter(username__in=DEMO_USERS).exists() or Job.objects.filter(title=TITLE).exists()
        if exists and not reset:
            raise CommandError("demo data already exists; run with --reset to recreate (new passwords)")
        if reset:
            Application.objects.filter(job__title=TITLE).delete()
            Job.objects.filter(title=TITLE).delete()
            User.objects.filter(username__in=DEMO_USERS).delete()

        users, passwords = {}, {}
        for name, role in DEMO_USERS.items():
            pw = secrets.token_urlsafe(9)
            u = User.objects.create_user(username=name, password=pw)
            UserRole.objects.create(user=u, role=role)
            users[role], passwords[name] = u, pw

        job = Job.objects.create(title=TITLE, status=Job.Status.ACTIVE, description="شغل نمونه برای نمایش سامانه")
        services.publish_workflow(job, json.loads(WORKFLOW.read_text()))
        # Job-scoped access (roadmap §11.6 step 2): hr_deputy and board_chair are
        # organization-wide; recruiter and administration see only this job.
        for role in ("recruiter", "administration"):
            JobAssignment.objects.create(job=job, user=users[role], role=role)
        for name, moves in CASES:
            app = services.create_application(job=job, applicant_name=name, phone="09121234567", source="portal",
                                              motivation="علاقه‌مند به همکاری")
            for label, role, reason in moves:
                app = services.advance(application_id=app.pk, branch_label=label, actor=users[role],
                                       expected_step=app.current_step, reason=reason)
        self.stdout.write(self.style.SUCCESS(f"Seeded {len(CASES)} cases. Log in with (shown once):"))
        for name, pw in passwords.items():
            self.stdout.write(f"  {name:22s} {pw}")
