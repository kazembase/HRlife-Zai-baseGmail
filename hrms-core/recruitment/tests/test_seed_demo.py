from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from recruitment.models import Application


class SeedDemo(TestCase):
    def test_seeds_cases_in_every_stage_and_is_guarded(self):
        out = StringIO()
        call_command("seed_demo", stdout=out)
        self.assertEqual(Application.objects.count(), 6)
        self.assertEqual(sorted(Application.objects.values_list("status", flat=True)),
                         ["completed", "open", "open", "open", "open", "rejected"])
        self.assertIn("demo_recruiter", out.getvalue())
        with self.assertRaises(CommandError):
            call_command("seed_demo", stdout=StringIO())
        call_command("seed_demo", "--reset", stdout=StringIO())
        self.assertEqual(Application.objects.count(), 6)
