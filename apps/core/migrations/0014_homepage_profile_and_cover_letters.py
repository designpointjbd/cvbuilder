from django.db import migrations
from django.db.models import Max


PAGE_COPY = {
    "eyebrow": (
        "Free · Europass standard · PDF export",
        "CVs · reusable profile · cover letters · PDF export",
    ),
    "intro": (
        "Start from the Europass structure, fill in your story and download a clean, recruiter-friendly PDF — no design skills required.",
        "Build a reusable Europass-style profile, tailor a CV for each role, and create matching cover letters. Export print-ready PDFs and keep your drafts together.",
    ),
    "feature_heading": (
        "Everything you need, nothing you don't",
        "Your complete job-application toolkit",
    ),
    "feature_intro": (
        "A focused CV builder built around the European hiring process.",
        "Start with one reusable profile, tailor a CV for each role, and keep matching cover letters together.",
    ),
    "steps_intro": (
        "No templates to wrestle with. Fill in your details once, reuse them for every application and keep improving as you grow.",
        "Create a reusable profile, choose the right details for each job, and prepare a matching cover letter.",
    ),
    "cta_intro": (
        "Create your free account and build a CV you're proud to send.",
        "Create a reusable profile, build tailored CVs, and prepare a matching cover letter for each application.",
    ),
    "seo_description": (
        "Create a Europass CV online and export it as a polished PDF.",
        "Build a reusable Europass-style profile, tailor CVs and cover letters, and export polished PDFs.",
    ),
}

STEP_COPY = (
    (
        "Create your account",
        "Sign up with your email in under a minute.",
        "Build your profile",
        "Save your contact details, work history, education and skills in one reusable profile.",
    ),
    (
        "Add your experience",
        "Work, education, languages and skills with helpful prompts.",
        "Tailor each CV",
        "Choose relevant sections, reorder entries and select a design for the role.",
    ),
    (
        "Export and apply",
        "Download your PDF and send it with confidence.",
        "Write your cover letter",
        "Organise a matching letter, keep drafts and versions, then print or export it as PDF.",
    ),
)

FEATURES = (
    (
        "👤",
        "Reusable career profile",
        "Keep personal details, work history, education, skills and achievements together, then reuse them when preparing another application.",
    ),
    (
        "🎯",
        "CVs tailored to each role",
        "Select the sections and entries to include, adjust their order, and choose from professional CV layouts.",
    ),
    (
        "✉️",
        "A separate cover-letter library",
        "Write structured letters for each application, save drafts, and create multiple versions without changing your CV.",
    ),
    (
        "🔎",
        "Vacancy-aware writing",
        "Paste vacancy details to extract keyword candidates. Eligible users can request an optional AI draft based on a linked CV and review it before use.",
    ),
)


def update_homepage(apps, schema_editor):
    database = schema_editor.connection.alias
    SitePage = apps.get_model("core", "SitePage")
    SitePageBlock = apps.get_model("core", "SitePageBlock")
    page = SitePage.objects.using(database).filter(slug="home").first()
    if page is None:
        return

    changed_fields = []
    for field, (previous, current) in PAGE_COPY.items():
        if getattr(page, field) == previous:
            setattr(page, field, current)
            changed_fields.append(field)
    if changed_fields:
        page.save(using=database, update_fields=(*changed_fields, "updated_at"))

    for previous_heading, previous_body, heading, body in STEP_COPY:
        SitePageBlock.objects.using(database).filter(
            page_id=page.pk,
            block_type="step",
            heading=previous_heading,
            body=previous_body,
        ).update(heading=heading, body=body)

    next_order = (
        SitePageBlock.objects.using(database)
        .filter(page_id=page.pk)
        .aggregate(max_order=Max("sort_order"))["max_order"]
        or 0
    ) + 1
    for icon, heading, body in FEATURES:
        _, created = SitePageBlock.objects.using(database).get_or_create(
            page_id=page.pk,
            block_type="feature",
            heading=heading,
            defaults={
                "icon": icon,
                "body": body,
                "sort_order": next_order,
                "is_published": True,
            },
        )
        if created:
            next_order += 1


def restore_homepage(apps, schema_editor):
    database = schema_editor.connection.alias
    SitePage = apps.get_model("core", "SitePage")
    SitePageBlock = apps.get_model("core", "SitePageBlock")
    page = SitePage.objects.using(database).filter(slug="home").first()
    if page is None:
        return

    changed_fields = []
    for field, (previous, current) in PAGE_COPY.items():
        if getattr(page, field) == current:
            setattr(page, field, previous)
            changed_fields.append(field)
    if changed_fields:
        page.save(using=database, update_fields=(*changed_fields, "updated_at"))

    for previous_heading, previous_body, heading, body in STEP_COPY:
        SitePageBlock.objects.using(database).filter(
            page_id=page.pk,
            block_type="step",
            heading=heading,
            body=body,
        ).update(heading=previous_heading, body=previous_body)

    for icon, heading, body in FEATURES:
        SitePageBlock.objects.using(database).filter(
            page_id=page.pk,
            block_type="feature",
            heading=heading,
            icon=icon,
            body=body,
        ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0013_aisettings_deepseek_api_key_and_more"),
    ]

    operations = [
        migrations.RunPython(update_homepage, restore_homepage),
    ]
