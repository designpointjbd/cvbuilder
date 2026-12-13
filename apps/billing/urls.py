from django.urls import path

from . import views

app_name = "billing"

urlpatterns = [
    path("", views.plans, name="plans"),
    path("checkout/<slug:plan_slug>/", views.checkout, name="checkout"),
    path("portal/", views.portal, name="portal"),
    path("success/", views.success, name="success"),
    path("stripe/webhook/", views.stripe_webhook, name="stripe_webhook"),
]
