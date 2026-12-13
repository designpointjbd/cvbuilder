from django.db import migrations


TEMPLATES = (
    (
        "executive",
        "Executive",
        "A refined executive style with a confident serif heading and clean hierarchy.",
    ),
    (
        "creative",
        "Creative",
        "A color-forward layout for creative roles, with distinctive editorial accents.",
    ),
    (
        "portfolio",
        "Portfolio",
        "A project-led layout that highlights selected work and portfolio entries.",
    ),
)


def add_premium_templates(apps, schema_editor):
    database = schema_editor.connection.alias
    Template = apps.get_model("cvs", "CVTemplate")
    for slug, name, description in TEMPLATES:
        template, created = Template.objects.using(database).get_or_create(
            slug=slug,
            defaults={
                "name": name,
                "description": description,
                "is_premium": True,
                "is_active": True,
            },
        )
        if not created and not template.is_premium:
            template.is_premium = True
            template.save(using=database, update_fields=("is_premium",))


def remove_premium_templates(apps, schema_editor):
    database = schema_editor.connection.alias
    apps.get_model("cvs", "CVTemplate").objects.using(database).filter(
        slug__in=[template[0] for template in TEMPLATES]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0007_add_cv_layouts"),
        ("cvs", "0007_cvtemplate_is_premium_alter_cv_template"),
    ]

    operations = [
        migrations.RunPython(add_premium_templates, remove_premium_templates),
    ]
