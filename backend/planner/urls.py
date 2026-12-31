from django.urls import path

from . import views

urlpatterns = [
    path("config/", views.config),
    path("places/", views.places),
    path("plan/", views.plan),
    path("plans/<uuid:plan_id>/heatmap/", views.heatmap),
]
