from django.urls import path

from . import views

app_name = "cvs"

urlpatterns = [
    path("", views.cv_list, name="list"),
    path("new/", views.cv_create, name="create"),
    path("build/", views.builder_new, name="builder_new"),
    path("<int:pk>/", views.cv_editor, name="editor"),
    path("<int:pk>/build/", views.cv_builder, name="builder"),
    path("<int:pk>/ai-mode/", views.set_ai_mode, name="ai_mode"),
    path("<int:pk>/ai-assist/", views.ai_assist, name="ai_assist"),
    path("<int:pk>/build/status/", views.builder_status, name="builder_status"),
    path("<int:pk>/autosave/", views.autosave, name="autosave"),
    path("<int:pk>/preview/", views.cv_preview, name="preview"),
    path("<int:pk>/print/", views.cv_print, name="print"),
    path("<int:pk>/pdf/", views.cv_pdf, name="pdf"),
    path("<int:pk>/personal/", views.personal_details, name="personal"),
    path("<int:pk>/sections/<slug:section>/", views.section_view, name="section"),
    path("<int:pk>/sections/<slug:section>/add/", views.section_form, name="section_add"),
    path(
        "<int:pk>/sections/<slug:section>/<int:item_id>/edit/",
        views.section_form,
        name="section_edit",
    ),
    path(
        "<int:pk>/sections/<slug:section>/<int:item_id>/delete/",
        views.section_delete,
        name="section_delete",
    ),
    path("<int:pk>/delete/", views.cv_delete, name="delete"),
    path("<int:pk>/duplicate/", views.cv_duplicate, name="duplicate"),
]
