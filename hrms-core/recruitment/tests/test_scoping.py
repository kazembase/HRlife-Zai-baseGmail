"""Roadmap §11.6 step 2 — job-scoped access: org-wide roles see everything,
assigned users only see their jobs, and out-of-scope cases look nonexistent (404)."""
import copy
import json
import tempfile
from io import StringIO
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from recruitment import services
from recruitment.models import Application, Job, JobAssignment, Role, UserRole

FIXTURE = json.loads((Path(__file__).parent.parent / "fixtures" / "workflow.recruitment.json").read_text())
User = get_user_model()
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF"
TMP = tempfile.mkdtemp()


def make_user(name, role):
    u = User.objects.create_user(username=name, password="pw-12345-x")
    UserRole.objects.create(user=u, role=role)
    return u


def client(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


@override_settings(MEDIA_ROOT=TMP)
class JobScoping(TestCase):
    def setUp(self):
        cache.clear()
        self.jobs = []
        for i in (1, 2):
            job = Job.objects.create(title=f"شغل {i}", status=Job.Status.ACTIVE)
            services.publish_workflow(job, copy.deepcopy(FIXTURE))
            app = services.create_application(job=job, applicant_name=f"متقاضی {i}", phone="09123456789", source="manual")
            app.resume.save("cv.pdf", ContentFile(PDF))
            self.jobs.append((job, app))
        self.scoped = make_user("scoped", Role.RECRUITER)
        JobAssignment.objects.create(job=self.jobs[0][0], user=self.scoped, role=Role.RECRUITER)
        self.free = make_user("free", Role.RECRUITER)            # same role, but no assignment at all
        self.wide = make_user("wide", Role.RECRUITMENT_MANAGER)  # organization-wide role
        self.c, self.f, self.w = client(self.scoped), client(self.free), client(self.wide)
        self.anon = APIClient()

    def test_list_and_jobs_endpoints_are_scoped(self):
        self.assertEqual(self.c.get("/api/v1/applications/").json()["count"], 1)
        self.assertEqual(self.f.get("/api/v1/applications/").json()["count"], 0)
        self.assertEqual(self.w.get("/api/v1/applications/").json()["count"], 2)
        self.assertEqual({j["title"] for j in self.c.get("/api/v1/jobs/").json()}, {self.jobs[0][0].title})
        self.assertEqual(self.f.get("/api/v1/jobs/").json(), [])
        self.assertEqual(len(self.w.get("/api/v1/jobs/").json()), 2)
        self.assertIn(self.anon.get("/api/v1/jobs/").status_code, (401, 403))

    def test_out_of_scope_case_is_404_never_leaked(self):
        _, other = self.jobs[1]
        mine = self.jobs[0][1]
        for path in (f"/api/v1/applications/{other.id}/", f"/api/v1/applications/{other.id}/resume/"):
            self.assertEqual(self.c.get(path).status_code, 404, path)
        self.assertEqual(self.c.post(f"/api/v1/applications/{other.id}/advance/",
            {"branch_label": "تکمیل و بازبینی مدارک", "expected_step": other.current_step}, format="json").status_code, 404)
        self.assertEqual(self.c.get(f"/api/v1/applications/{mine.id}/resume/").status_code, 200)
        self.assertEqual(self.w.get(f"/api/v1/applications/{other.id}/resume/").status_code, 200)

    def test_tasks_and_advance_respect_job_scope(self):
        self.assertEqual(self.c.get("/api/v1/tasks/").json()["count"], 1)   # first open step is owned by recruiters
        self.assertEqual(self.f.get("/api/v1/tasks/").json()["count"], 0)   # same role, but no assignment
        job1, app1 = self.jobs[0]
        for label in ("تکمیل و بازبینی مدارک", "ادامه", "ادامه", "نتیجه آماده", "ادامه", "ادامه"):
            app1 = services.advance(application_id=app1.pk, branch_label=label, actor=self.scoped,
                                    expected_step=app1.current_step)
        self.assertEqual(app1.current_step, "hr_pending")
        self.assertEqual(self.c.get("/api/v1/tasks/").json()["count"], 0)   # moved off the recruiter's step
        deputy = client(make_user("dep", Role.HR_DEPUTY))
        self.assertEqual(deputy.get("/api/v1/tasks/").json()["count"], 1)   # org-wide role: no assignment needed
        _, other = self.jobs[1]
        r = self.f.post(f"/api/v1/applications/{other.id}/advance/",
                        {"branch_label": "تکمیل و بازبینی مدارک", "expected_step": other.current_step}, format="json")
        self.assertEqual(r.status_code, 404)  # knows the URL? still nothing there for them

    def test_malformed_pk_is_404_not_500(self):
        for c in (self.c, self.w):
            self.assertEqual(c.get("/api/v1/applications/not-a-uuid/").status_code, 404)
            self.assertEqual(c.get("/api/v1/applications/not-a-uuid/resume/").status_code, 404)
            self.assertEqual(c.post("/api/v1/applications/not-a-uuid/advance/",
                {"branch_label": "x", "expected_step": "y"}, format="json").status_code, 404)

    def test_seed_demo_assigns_scoped_roles(self):
        call_command("seed_demo", stdout=StringIO())
        demo = User.objects.get(username="demo_recruiter")
        demo_wide = User.objects.get(username="demo_hr_deputy")
        self.assertTrue(demo.job_assignments.exists())
        self.assertFalse(demo_wide.job_assignments.exists())
        # the demo recruiter still sees the six seeded cases through the assignment
        self.assertEqual(client(demo).get("/api/v1/applications/").json()["count"], 6)
        # the organization-wide role additionally sees the two cases created in setUp
        self.assertGreater(client(demo_wide).get("/api/v1/applications/").json()["count"], 6)
