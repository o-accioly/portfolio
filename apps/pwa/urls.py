from django.urls import path

from . import views

app_name = "pwa"

urlpatterns = [
    path("manifest.webmanifest", views.manifest, name="manifest"),
    path("sw.js", views.service_worker, name="sw"),
    path("offline/<str:language>/", views.offline, name="offline"),
    path("favicon.ico", views.favicon_ico, name="favicon"),
    path("apple-touch-icon.png", views.apple_touch_icon, name="apple-touch-icon"),
    path("apple-touch-icon-precomposed.png", views.apple_touch_icon),
]
