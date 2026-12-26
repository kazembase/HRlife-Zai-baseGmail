from django.urls import path

from . import api

urlpatterns = [
    path("portal/jobs/", api.PortalJobList.as_view()),
    path("portal/jobs/<uuid:job_id>/apply/", api.PortalApply.as_view()),
    path("auth/me/", api.Me.as_view()),
    path("auth/login/", api.Login.as_view()),
    path("auth/logout/", api.Logout.as_view()),
    path("jobs/", api.JobList.as_view()),
    path("jobs/<uuid:job_id>/workflow/", api.WorkflowDetail.as_view()),
    path("funnel/", api.Funnel.as_view()),
    path("applications/", api.ApplicationList.as_view()),
    path("applications/<uuid:pk>/", api.ApplicationDetail.as_view()),
    path("applications/<uuid:pk>/resume/", api.ApplicationResume.as_view()),
    path("applications/<uuid:pk>/advance/", api.ApplicationAdvance.as_view()),
    path("tasks/", api.MyTasks.as_view()),
]
