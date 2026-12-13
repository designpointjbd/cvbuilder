from django.db import migrations


NOTICE_HEADING = "AI-assisted features"
NOTICE_BODY = (
    "AI assistance is optional and is used only when you enable AI mode, "
    "agree to the data-sharing notice, and request a summary or suggestions. "
    "The request includes your current summary, target role, work and education "
    "history, skills, languages, projects and certifications. It excludes your "
    "name, contact fields, profile photo, references and additional notes. "
    "The selected details are sent to the AI provider configured by the site "
    "administrator; that provider's own processing and retention terms apply. "
    "Avoid including sensitive personal details in the text you submit. AI "
    "output may be inaccurate, so review it before use. You can continue in "
    "manual mode at any time."
)


def add_ai_privacy_notice(apps, schema_editor):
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


def remove_ai_privacy_notice(apps, schema_editor):
    database = schema_editor.connection.alias
    apps.get_model("core", "SitePageBlock").objects.using(database).filter(
        heading=NOTICE_HEADING,
        body=NOTICE_BODY,
        page__slug="privacy",
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0004_aisettings"),
    ]

    operations = [
        migrations.RunPython(add_ai_privacy_notice, remove_ai_privacy_notice),
    ]
