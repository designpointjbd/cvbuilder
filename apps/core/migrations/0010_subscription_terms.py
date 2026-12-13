from django.db import migrations


NOTICE_HEADING = "Premium subscription billing"
NOTICE_BODY = (
    "Premium subscription pricing and billing intervals are shown before "
    "checkout. Paid plans renew at the displayed interval until canceled. "
    "You can manage or cancel a subscription through the Stripe billing "
    "portal; cancellation and access timing follow the status shown by Stripe. "
    "Free CV layouts, editing and PDF downloads remain available without a "
    "paid subscription."
)


def add_notice(apps, schema_editor):
    database = schema_editor.connection.alias
    SitePage = apps.get_model("core", "SitePage")
    SitePageBlock = apps.get_model("core", "SitePageBlock")
    page = SitePage.objects.using(database).filter(slug="terms").first()
    if page is None:
        return

    next_order = (
        SitePageBlock.objects.using(database)
        .filter(page_id=page.pk)
        .order_by("-sort_order")
        .values_list("sort_order", flat=True)
        .first()
        or 0
    ) + 1
    SitePageBlock.objects.using(database).get_or_create(
        page_id=page.pk,
        heading=NOTICE_HEADING,
        defaults={
            "block_type": "content",
            "body": NOTICE_BODY,
            "sort_order": next_order,
            "is_published": True,
        },
    )


def remove_notice(apps, schema_editor):
    database = schema_editor.connection.alias
    apps.get_model("core", "SitePageBlock").objects.using(database).filter(
        heading=NOTICE_HEADING,
        body=NOTICE_BODY,
        page__slug="terms",
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0009_stripe_privacy_notice"),
    ]

    operations = [
        migrations.RunPython(add_notice, remove_notice),
    ]
