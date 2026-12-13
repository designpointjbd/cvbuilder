from django.db import migrations


TEMPLATES = (
    (
        "corporate",
        "Corporate",
        "A structured business layout with a confident executive-style header.",
    ),
    (
        "two_column",
        "Two column",
        "A compact two-column layout for concise skills and career highlights.",
    ),
)


def add_cv_layouts(apps, schema_editor):
    database = schema_editor.connection.alias
    Template = apps.get_model("cvs", "CVTemplate")
    for slug, name, description in TEMPLATES:
        Template.objects.using(database).get_or_create(
            slug=slug,
            defaults={"name": name, "description": description, "is_active": True},
        )


def remove_cv_layouts(apps, schema_editor):
    database = schema_editor.connection.alias
    apps.get_model("cvs", "CVTemplate").objects.using(database).filter(
        slug__in=[template[0] for template in TEMPLATES]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0006_ai_job_description_notice"),
        ("cvs", "0006_alter_cv_template"),
    ]

    operations = [
        migrations.RunPython(add_cv_layouts, remove_cv_layouts),
    ]
