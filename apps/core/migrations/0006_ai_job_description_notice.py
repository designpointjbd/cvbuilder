from django.db import migrations


NOTICE_HEADING = "Cover letters and ATS reviews"
NOTICE_BODY = (
    "When you request a cover letter or an ATS review, the job description you "
    "paste is sent with selected CV details to the AI provider configured by the "
    "site administrator. The request excludes your name, contact fields, profile "
    "photo, references and additional notes. The provider's processing and "
    "retention terms apply; avoid pasting sensitive information. Generated "
    "letters and reviews are not saved as CV content by this service. ATS "
    "feedback is advisory, checks structured CV content rather than parsing the "
    "exported PDF, and cannot guarantee how a particular employer's system will "
    "parse or rank a CV."
)


def add_ai_job_description_notice(apps, schema_editor):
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


def remove_ai_job_description_notice(apps, schema_editor):
    database = schema_editor.connection.alias
    apps.get_model("core", "SitePageBlock").objects.using(database).filter(
        heading=NOTICE_HEADING,
        body=NOTICE_BODY,
        page__slug="privacy",
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0005_ai_privacy_notice"),
    ]

    operations = [
        migrations.RunPython(
            add_ai_job_description_notice,
            remove_ai_job_description_notice,
        ),
    ]
