import copy
import json
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from recruitment import services
from recruitment.models import Application, Job, JobAssignment, Role, UserRole

FIXTURE = json.loads((Path(__file__).parent.parent / "fixtures" / "workflow.recruitment.json").read_text())
User = get_user_model()
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF"
TMP = tempfile.mkdtemp()


def user(name, role, pw="pw-12345-x"):
    u = User.objects.create_user(username=name, password=pw)
    UserRole.objects.create(user=u, role=role)
    return u


def pdf(name="cv.pdf", data=PDF):
    return SimpleUploadedFile(name, data, content_type="application/pdf")


@override_settings(MEDIA_ROOT=TMP)
class ApiBase(TestCase):
    def setUp(self):
        cache.clear()
        self.job = Job.objects.create(title="مهندس فرایند تولید", status=Job.Status.ACTIVE)
        services.publish_workflow(self.job, copy.deepcopy(FIXTURE))
        self.rec, self.hr = user("rec", "recruiter"), user("hr", "hr_deputy")
        JobAssignment.objects.create(job=self.job, user=self.rec, role=Role.RECRUITER)  # §11.6 step 2: recruiters are job-scoped
        self.anon = APIClient()
        self.c = APIClient(); self.c.force_authenticate(self.rec)
        self.hrc = APIClient(); self.hrc.force_authenticate(self.hr)

    def apply(self, **over):
        data = {"applicant_name": "نوید", "phone": "09121234567", "resume": pdf(), **over}
        return self.anon.post(f"/api/v1/portal/jobs/{self.job.id}/apply/", data, format="multipart")

    def make_app(self):
        return services.create_application(job=self.job, applicant_name="a", phone="0912345", source="manual")


class PortalTests(ApiBase):
    def test_apply_ok_and_resume_stored_under_server_name(self):
        r = self.apply()
        self.assertEqual(r.status_code, 201, r.content)
        app = Application.objects.get(case_number=r.json()["case_number"])
        self.assertEqual(app.current_step, "identified")
        self.assertEqual(app.source, "portal")
        self.assertEqual(app.resume.name, f"resumes/{app.id}.pdf")

    def test_rejects_non_pdf_content_with_pdf_extension(self):
        self.assertEqual(self.apply(resume=pdf(data=b"MZ\x90 not a pdf")).status_code, 400)
        self.assertEqual(self.apply(resume=pdf(name="cv.exe")).status_code, 400)

    def test_rejects_oversize_and_missing_fields(self):
        with override_settings(MAX_RESUME_BYTES=10):
            self.assertEqual(self.apply().status_code, 400)
        r = self.anon.post(f"/api/v1/portal/jobs/{self.job.id}/apply/", {"applicant_name": "x"}, format="multipart")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.apply(phone="abc").status_code, 400)

    def test_honeypot_pretends_success_but_stores_nothing(self):
        r = self.apply(website="http://spam")
        self.assertEqual(r.status_code, 201)
        self.assertNotIn("case_number", r.json())
        self.assertEqual(Application.objects.count(), 0)

    def test_closed_or_unknown_job_is_404(self):
        self.job.status = Job.Status.CLOSED; self.job.save()
        self.assertEqual(self.apply().status_code, 404)
        r = self.anon.post("/api/v1/portal/jobs/00000000-0000-0000-0000-000000000000/apply/", {}, format="multipart")
        self.assertEqual(r.status_code, 404)

    def test_public_job_list_hides_inactive(self):
        Job.objects.create(title="draft", status=Job.Status.DRAFT)
        titles = [j["title"] for j in self.anon.get("/api/v1/portal/jobs/").json()]
        self.assertEqual(titles, ["مهندس فرایند تولید"])

    def test_apply_is_throttled(self):
        codes = [self.apply().status_code for _ in range(11)]
        self.assertEqual(codes[:10], [201] * 10)
        self.assertEqual(codes[10], 429)


class StaffAccess(ApiBase):
    def test_anonymous_and_roleless_users_blocked(self):
        app = self.make_app()
        for path in ("/api/v1/applications/", f"/api/v1/applications/{app.id}/", "/api/v1/tasks/",
                     f"/api/v1/applications/{app.id}/resume/"):
            self.assertIn(self.anon.get(path).status_code, (401, 403), path)
        norole = APIClient(); norole.force_authenticate(User.objects.create_user("nr", password="x"))
        self.assertEqual(norole.get("/api/v1/applications/").status_code, 403)

    def test_list_filter_and_detail(self):
        a = self.make_app()
        services.create_application(job=self.job, applicant_name="دیگری", phone="0912999", source="manual")
        self.assertEqual(self.c.get("/api/v1/applications/").json()["count"], 2)
        r = self.c.get("/api/v1/applications/", {"q": a.case_number}).json()
        self.assertEqual(r["count"], 1)
        self.assertEqual(r["results"][0]["current_step_name"], "دریافت رزومه")
        self.assertEqual(self.c.get("/api/v1/applications/", {"job": "not-a-uuid"}).status_code, 400)
        d = self.c.get(f"/api/v1/applications/{a.id}/").json()
        self.assertEqual(d["available_actions"], [{"label": "تکمیل و بازبینی مدارک", "requires_reason": False}])
        self.assertEqual(len(d["events"]), 1)
        self.assertEqual(d["events"][0]["to_step_name"], "دریافت رزومه")
        self.assertEqual(self.hrc.get(f"/api/v1/applications/{a.id}/").json()["available_actions"], [])

    def test_resume_download_is_protected_attachment(self):
        r = self.apply()
        app = Application.objects.get(case_number=r.json()["case_number"])
        resp = self.c.get(f"/api/v1/applications/{app.id}/resume/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(b"".join(resp.streaming_content), PDF)
        self.assertIn("attachment", resp["Content-Disposition"])
        self.assertEqual(self.c.get(f"/api/v1/applications/{self.make_app().id}/resume/").status_code, 404)


class AdvanceAndTasks(ApiBase):
    def adv(self, client, app, label, step=None, reason=""):
        return client.post(f"/api/v1/applications/{app.id}/advance/",
                           {"branch_label": label, "expected_step": step or Application.objects.get(pk=app.pk).current_step,
                            "reason": reason}, format="json")

    def test_status_codes_for_each_failure_mode(self):
        app = self.make_app()
        self.assertEqual(self.adv(self.hrc, app, "تکمیل و بازبینی مدارک").status_code, 403)   # wrong role
        self.assertEqual(self.adv(self.c, app, "پرش").status_code, 400)                          # unknown branch
        self.assertEqual(self.adv(self.c, app, "تکمیل و بازبینی مدارک", step="evaluated").status_code, 409)  # stale
        r = self.adv(self.c, app, "تکمیل و بازبینی مدارک")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["current_step"], "document_ready")
        self.assertEqual(self.c.post(f"/api/v1/applications/{app.id}/advance/", {}, format="json").status_code, 400)

    def test_reason_required_returns_400_with_code(self):
        app = self.make_app()
        for label in ["تکمیل و بازبینی مدارک", "ادامه", "ادامه", "نتیجه آماده", "ادامه", "ادامه"]:
            self.assertEqual(self.adv(self.c, app, label).status_code, 200)
        r = self.adv(self.hrc, app, "رد با دلیل")
        self.assertEqual((r.status_code, r.json()["error"]), (400, "reason_required"))
        r = self.adv(self.hrc, app, "رد با دلیل", reason="عدم تطابق")
        self.assertEqual((r.status_code, r.json()["status"]), (200, "rejected"))
        self.assertEqual(self.adv(self.c, app, "ادامه", step="rejected").status_code, 409)

    def test_my_tasks_follow_role_and_step(self):
        app = self.make_app()
        self.assertEqual(self.c.get("/api/v1/tasks/").json()["count"], 1)
        self.assertEqual(self.hrc.get("/api/v1/tasks/").json()["count"], 0)
        for label in ["تکمیل و بازبینی مدارک", "ادامه", "ادامه", "نتیجه آماده", "ادامه", "ادامه"]:
            self.adv(self.c, app, label)
        self.assertEqual(self.c.get("/api/v1/tasks/").json()["count"], 0)
        self.assertEqual(self.hrc.get("/api/v1/tasks/").json()["count"], 1)


class SessionAuth(TestCase):
    def setUp(self):
        cache.clear()
        user("rec", "recruiter", pw="s3cret-pass")

    def test_login_requires_csrf_then_works_and_logout(self):
        c = APIClient(enforce_csrf_checks=True)
        self.assertEqual(c.post("/api/v1/auth/login/", {"username": "rec", "password": "s3cret-pass"}, format="json").status_code, 403)
        token = c.get("/api/v1/auth/me/").json()["csrf_token"]
        bad = c.post("/api/v1/auth/login/", {"username": "rec", "password": "nope"}, format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(bad.status_code, 400)
        ok = c.post("/api/v1/auth/login/", {"username": "rec", "password": "s3cret-pass"}, format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual((ok.status_code, ok.json()["roles"]), (200, ["recruiter"]))
        me = c.get("/api/v1/auth/me/").json()
        self.assertTrue(me["authenticated"])
        # authenticated writes need CSRF too
        self.assertEqual(c.post("/api/v1/auth/logout/").status_code, 403)
        self.assertEqual(c.post("/api/v1/auth/logout/", HTTP_X_CSRFTOKEN=me["csrf_token"]).status_code, 204)
        self.assertFalse(c.get("/api/v1/auth/me/").json()["authenticated"])

    def test_login_is_throttled(self):
        c = APIClient()
        token = c.get("/api/v1/auth/me/").json()["csrf_token"]
        codes = [c.post("/api/v1/auth/login/", {"username": "rec", "password": "x"}, format="json",
                        HTTP_X_CSRFTOKEN=token).status_code for _ in range(11)]
        self.assertEqual(codes[-1], 429)
