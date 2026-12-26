import json, os
from django.contrib.auth import get_user_model
from recruitment import services
from recruitment.models import Job, JobAssignment, UserRole
u = get_user_model().objects.create_user("demo_recruiter", password=os.environ["E2E_PASS"])
UserRole.objects.create(user=u, role="recruiter")
job = Job.objects.create(title="مهندس فرایند تولید", status="active")
services.publish_workflow(job, json.load(open("recruitment/fixtures/workflow.recruitment.json")))
JobAssignment.objects.create(job=job, user=u, role="recruiter")  # §11.6 step 2: recruiters are job-scoped
m = get_user_model().objects.create_user("demo_manager", password=os.environ["E2E_PASS"])
UserRole.objects.create(user=m, role="recruitment_manager")  # §11.6 step 4: org-wide workflow designer
for n in ["نوید طمبوشی", "پارسا رادمنش", "سارا احمدی"]:
    services.create_application(job=job, applicant_name=n, phone="09121234567", source="portal",
                                linkedin_url="https://linkedin.com/in/x", motivation="علاقه‌مند به همکاری")
