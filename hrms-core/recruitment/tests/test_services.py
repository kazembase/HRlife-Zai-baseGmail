import copy
import json
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase

from recruitment import engine, services
from recruitment.models import Application, AuditEvent, Job, UserRole, WorkflowVersion

FIXTURE = json.loads((Path(__file__).parent.parent / "fixtures" / "workflow.recruitment.json").read_text())
User = get_user_model()


def make_user(name, *roles):
    u = User.objects.create(username=name)
    for r in roles:
        UserRole.objects.create(user=u, role=r)
    return u


class Base(TestCase):
    def setUp(self):
        self.job = Job.objects.create(title="مهندس فرایند تولید", status=Job.Status.ACTIVE)
        self.v1 = services.publish_workflow(self.job, copy.deepcopy(FIXTURE))
        self.rec = make_user("rec", "recruiter")
        self.hr = make_user("hr", "hr_deputy")
        self.board = make_user("board", "board_chair")
        self.adm = make_user("adm", "administration")

    def new_app(self):
        return services.create_application(job=self.job, applicant_name=" نوید ", phone="0912", source="portal")

    def go(self, app, label, actor, reason=""):
        return services.advance(application_id=app.pk, branch_label=label, actor=actor,
                                expected_step=Application.objects.get(pk=app.pk).current_step, reason=reason)


class FullLifecycle(Base):
    def test_accepted_path_to_completed(self):
        app = self.new_app()
        self.assertTrue(app.case_number.startswith("CAR-"))
        self.assertEqual(app.current_step, "identified")
        for label, actor, reason in [
            ("تکمیل و بازبینی مدارک", self.rec, ""), ("ادامه", self.rec, ""), ("ادامه", self.rec, ""),
            ("نتیجه آماده", self.rec, ""), ("ادامه", self.rec, ""), ("ادامه", self.rec, ""),
            ("تأیید با دلیل", self.hr, "مطابق معیارها"), ("تأیید", self.board, ""),
            ("ادامه", self.rec, ""), ("ثبت رسید", self.adm, ""),
        ]:
            app = self.go(app, label, actor, reason)
        self.assertEqual((app.current_step, app.status), ("completed", Application.Status.COMPLETED))
        self.assertIsNotNone(app.closed_at)
        self.assertEqual(AuditEvent.objects.filter(application=app).count(), 11)  # creation + 10 moves

    def test_rejection_path(self):
        app = self.new_app()
        for label in ["تکمیل و بازبینی مدارک", "ادامه", "ادامه", "نتیجه آماده", "ادامه", "ادامه"]:
            app = self.go(app, label, self.rec)
        app = self.go(app, "رد با دلیل", self.hr, "عدم تطابق")
        self.assertEqual(app.status, Application.Status.REJECTED)
        self.assertEqual(app.events.last().reason, "عدم تطابق")

    def test_terminal_case_cannot_move(self):
        app = self.new_app()
        Application.objects.filter(pk=app.pk).update(status="rejected")
        with self.assertRaises(services.NotActionable):
            self.go(app, "ادامه", self.rec)


class Guards(Base):
    def test_wrong_role_changes_nothing(self):
        app = self.new_app()
        with self.assertRaises(engine.TransitionDenied):
            self.go(app, "تکمیل و بازبینی مدارک", self.hr)
        app.refresh_from_db()
        self.assertEqual(app.current_step, "identified")
        self.assertEqual(app.events.count(), 1)

    def test_stale_click_rejected(self):
        app = self.new_app()
        self.go(app, "تکمیل و بازبینی مدارک", self.rec)
        with self.assertRaises(services.StaleStep):
            services.advance(application_id=app.pk, branch_label="تکمیل و بازبینی مدارک",
                             actor=self.rec, expected_step="identified")

    def test_user_without_roles_denied(self):
        nobody = make_user("nobody")
        with self.assertRaises(engine.TransitionDenied):
            self.go(self.new_app(), "تکمیل و بازبینی مدارک", nobody)

    def test_available_actions_follow_role(self):
        app = self.new_app()
        self.assertEqual(len(services.available_actions(app, self.rec)), 1)
        self.assertEqual(services.available_actions(app, self.hr), [])


class Versioning(Base):
    def test_in_flight_case_keeps_its_version(self):
        app = self.new_app()
        v2_def = copy.deepcopy(FIXTURE)
        steps = v2_def["workflow"]["steps"]
        for s in steps:  # v2 drops the supplementary assessment step
            if s["key"] == "interview_pending":
                s["branches"] = [{"label": "نتیجه آماده", "to": "package_ready"}]
        v2_def["workflow"]["steps"] = [s for s in steps if s["key"] != "assessment_pending"]
        v2 = services.publish_workflow(self.job, v2_def)
        self.assertEqual(v2.version, 2)
        self.assertEqual(self.job.versions.filter(is_active=True).count(), 1)
        app.refresh_from_db()
        self.assertEqual(app.workflow_version_id, self.v1.pk)
        self.assertEqual(self.new_app().workflow_version_id, v2.pk)

    def test_invalid_definition_not_published(self):
        bad = copy.deepcopy(FIXTURE); bad["workflow"]["initial_step"] = "x"
        with self.assertRaises(engine.InvalidDefinition):
            services.publish_workflow(self.job, bad)
        self.assertEqual(self.job.versions.count(), 1)
        self.assertTrue(WorkflowVersion.objects.get(pk=self.v1.pk).is_active)

    def test_version_immutable(self):
        self.v1.definition = {"workflow": {}}
        with self.assertRaises((ValueError, engine.InvalidDefinition)):
            self.v1.save()

    def test_inactive_job_or_missing_workflow(self):
        draft = Job.objects.create(title="x", status=Job.Status.ACTIVE)
        with self.assertRaises(services.NoActiveWorkflow):
            services.create_application(job=draft, applicant_name="a", phone="1", source="manual")
        self.job.status = Job.Status.CLOSED; self.job.save()
        with self.assertRaises(services.JobNotActive):
            self.new_app()


class Audit(Base):
    def test_append_only(self):
        ev = self.new_app().events.first()
        with self.assertRaises(ValueError):
            ev.reason = "x"; ev.save()
        with self.assertRaises(ValueError):
            ev.delete()
