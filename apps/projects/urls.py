from django.urls import path

from . import views

app_name = "projects"

urlpatterns = [
    path("projects/", views.projects_index, name="index"),
    path("projects/<slug:slug>/", views.project_detail, name="detail"),
]
