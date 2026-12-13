from django.db import migrations


PLANS = (
    ("premium-monthly", "Premium Monthly", "Monthly access to premium CV templates and AI tools.", "month"),
    ("premium-annual", "Premium Annual", "Annual access to premium CV templates and AI tools.", "year"),
)


def add_plans(apps, schema_editor):
    database = schema_editor.connection.alias
    Plan = apps.get_model("billing", "SubscriptionPlan")
    for slug, name, description, interval in PLANS:
        Plan.objects.using(database).get_or_create(
            slug=slug,
            defaults={
                "name": name,
                "description": description,
                "interval": interval,
                "currency": "eur",
                "amount_minor": 0,
                "is_active": False,
            },
        )


def remove_plans(apps, schema_editor):
    database = schema_editor.connection.alias
    apps.get_model("billing", "SubscriptionPlan").objects.using(database).filter(
        slug__in=[plan[0] for plan in PLANS]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("billing", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(add_plans, remove_plans),
    ]
