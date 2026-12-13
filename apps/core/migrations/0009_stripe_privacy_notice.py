from django.db import migrations


NOTICE_HEADING = "Premium subscriptions and Stripe"
NOTICE_BODY = (
    "Premium subscriptions are processed by Stripe. When you choose to "
    "subscribe, your email address and plan details are sent to Stripe to "
    "create the Checkout session. Card details are entered directly with Stripe "
    "and are not stored by this service. We store Stripe customer and "
    "subscription identifiers, plan, subscription status and billing period "
    "dates so we can provide Premium access and subscription management. "
    "Stripe's privacy policy and processing terms apply to payment data."
)


def add_notice(apps, schema_editor):
    database = schema_editor.connection.alias
    SitePage = apps.get_model("core", "SitePage")
    SitePageBlock = apps.get_model("core", "SitePageBlock")
    page = SitePage.objects.using(database).filter(slug="privacy").first()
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
        page__slug="privacy",
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0008_seed_premium_templates"),
    ]

    operations = [
        migrations.RunPython(add_notice, remove_notice),
    ]
