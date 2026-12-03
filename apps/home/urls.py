from django.urls import path

from . import views

app_name = "home"

urlpatterns = [
    path("", views.home, name="index"),
    path("about/", views.about, name="about"),  # moved: 301 to the author's page
    path("stack/", views.stack, name="stack"),
    # Last on purpose: one slug, the author's name (`gabriel-accioly`); any other slug is a 404.
    path("<slug:person>/", views.person, name="person"),
]
