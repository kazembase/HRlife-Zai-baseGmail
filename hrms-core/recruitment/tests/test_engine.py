import copy
import json
from pathlib import Path

from django.test import SimpleTestCase

from recruitment import engine

FIXTURE = json.loads((Path(__file__).parent.parent / "fixtures" / "workflow.recruitment.json").read_text())


def wf():
    return copy.deepcopy(FIXTURE)


class DefinitionValidation(SimpleTestCase):
    def test_reference_workflow_is_valid(self):
        d = engine.load(wf())
        self.assertEqual(len(d.steps), 12)
        self.assertEqual(d.initial, "identified")

    def assertInvalid(self, data, fragment):
        with self.assertRaises(engine.InvalidDefinition) as cm:
            engine.load(data)
        self.assertTrue(any(fragment in e for e in cm.exception.errors), cm.exception.errors)

    def test_unknown_target(self):
        d = wf(); d["workflow"]["steps"][0]["branches"][0]["to"] = "nowhere"
        self.assertInvalid(d, "unknown step 'nowhere'")

    def test_duplicate_key(self):
        d = wf(); d["workflow"]["steps"].append(copy.deepcopy(d["workflow"]["steps"][0]))
        self.assertInvalid(d, "duplicate key")

    def test_unreachable_step(self):
        d = wf()
        d["workflow"]["steps"].append({"key": "orphan", "kind": "terminal", "outcome": "rejected"})
        self.assertInvalid(d, "unreachable")

    def test_dead_end_cycle(self):
        d = wf()
        for s in d["workflow"]["steps"]:
            if s["key"] == "handover_pending":
                s["branches"] = [{"label": "again", "to": "handover_pending"}]
        self.assertInvalid(d, "cannot reach any terminal")

    def test_terminal_with_branches_and_missing_outcome(self):
        d = wf()
        for s in d["workflow"]["steps"]:
            if s["key"] == "completed":
                s["branches"] = [{"label": "x", "to": "identified"}]
                del s["outcome"]
        with self.assertRaises(engine.InvalidDefinition) as cm:
            engine.load(d)
        self.assertEqual(len(cm.exception.errors), 2)  # all problems reported at once

    def test_non_terminal_needs_role_and_branch(self):
        d = wf(); s = d["workflow"]["steps"][0]; del s["role"]; s["branches"] = []
        with self.assertRaises(engine.InvalidDefinition) as cm:
            engine.load(d)
        self.assertEqual(len(cm.exception.errors), 2)

    def test_bad_initial_and_garbage(self):
        d = wf(); d["workflow"]["initial_step"] = "x"
        self.assertInvalid(d, "initial_step")
        with self.assertRaises(engine.InvalidDefinition):
            engine.load({"workflow": {"steps": []}})
        with self.assertRaises(engine.InvalidDefinition):
            engine.load("nope")

    def test_duplicate_branch_label(self):
        d = wf(); s = d["workflow"]["steps"][0]; s["branches"].append(dict(s["branches"][0]))
        self.assertInvalid(d, "duplicate branch label")


class Transitions(SimpleTestCase):
    def setUp(self):
        self.d = engine.load(wf())

    def test_happy_move(self):
        t = engine.next_step(self.d, "identified", "تکمیل و بازبینی مدارک", {"recruiter"})
        self.assertEqual(t.to_key, "document_ready")

    def test_self_loop_allowed(self):
        t = engine.next_step(self.d, "interview_pending", "بازبینی دوباره", {"recruiter"})
        self.assertEqual(t.to_key, "interview_pending")

    def test_wrong_role_denied(self):
        with self.assertRaises(engine.TransitionDenied):
            engine.next_step(self.d, "hr_pending", "تأیید با دلیل", {"recruiter"}, "ok")

    def test_reason_required_and_blank_rejected(self):
        for r in ("", "   ", None):
            with self.assertRaises(engine.ReasonRequired):
                engine.next_step(self.d, "hr_pending", "رد با دلیل", {"hr_deputy"}, r)
        t = engine.next_step(self.d, "hr_pending", "رد با دلیل", {"hr_deputy"}, " فاقد شرایط ")
        self.assertEqual((t.to_key, t.reason), ("rejected", "فاقد شرایط"))

    def test_unknown_branch_terminal_unknown_step(self):
        with self.assertRaises(engine.UnknownBranch):
            engine.next_step(self.d, "identified", "پرش", {"recruiter"})
        with self.assertRaises(engine.TerminalStep):
            engine.next_step(self.d, "completed", "x", {"recruiter"})
        with self.assertRaises(engine.UnknownStep):
            engine.next_step(self.d, "ghost", "x", {"recruiter"})
