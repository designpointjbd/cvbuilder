from django.db import migrations


def seed_admin_content(apps, schema_editor):
    database = schema_editor.connection.alias
    Template = apps.get_model("cvs", "CVTemplate")
    for slug, name, description in (
        ("europass", "Europass classic", "A familiar Europass-inspired layout."),
        ("modern", "Modern sidebar", "A contemporary layout with a highlighted header."),
        ("minimal", "Minimal / ATS", "A restrained layout designed for easy scanning."),
    ):
        Template.objects.using(database).get_or_create(
            slug=slug,
            defaults={"name": name, "description": description, "is_active": True},
        )

    SitePage = apps.get_model("core", "SitePage")
    SitePageBlock = apps.get_model("core", "SitePageBlock")
    pages = (
        {
            "slug": "home",
            "title": "Home",
            "eyebrow": "Free · Europass standard · PDF export",
            "heading": "Build a CV that\nopens doors.",
            "intro": "Start from the Europass structure, fill in your story and download a clean, recruiter-friendly PDF — no design skills required.",
            "feature_heading": "Everything you need, nothing you don't",
            "feature_intro": "A focused CV builder built around the European hiring process.",
            "steps_heading": "From blank page to interview in three steps",
            "steps_intro": "No templates to wrestle with. Fill in your details once, reuse them for every application and keep improving as you grow.",
            "cta_heading": "Ready when you are.",
            "cta_intro": "Create your free account and build a CV you're proud to send.",
            "seo_description": "Create a Europass CV online and export it as a polished PDF.",
        },
        {
            "slug": "about",
            "title": "About",
            "eyebrow": "About",
            "heading": "A simpler way to build a European CV",
            "intro": "This service exists to remove the friction between “I need a CV” and “I sent a great application”.",
            "seo_description": "Learn about our European CV builder.",
        },
        {
            "slug": "terms",
            "title": "Terms of Service",
            "eyebrow": "Legal",
            "heading": "Terms of Service",
            "seo_description": "Terms of Service for this CV builder.",
        },
        {
            "slug": "privacy",
            "title": "Privacy Policy",
            "eyebrow": "Legal",
            "heading": "Privacy Policy",
            "seo_description": "Privacy Policy for this CV builder.",
        },
    )
    saved_pages = {}
    for page_data in pages:
        page, _ = SitePage.objects.using(database).get_or_create(
            slug=page_data["slug"], defaults=page_data
        )
        saved_pages[page.slug] = page

    blocks = {
        "home": (
            ("feature", "🇪🇺", "Europass structure", "Personal info, experience, education, languages and skills — organised the way European employers expect."),
            ("feature", "⚡", "Fast, focused editor", "Autosaving forms help you focus on the content instead of the interface."),
            ("feature", "📄", "Print-perfect PDF", "Export a clean A4 PDF that looks consistent and is easy to scan."),
            ("feature", "🔒", "Your data, your call", "Private by default, editable at any time and never sold. Export or delete whenever you want."),
            ("step", "", "Create your account", "Sign up with your email in under a minute."),
            ("step", "", "Add your experience", "Work, education, languages and skills with helpful prompts."),
            ("step", "", "Export and apply", "Download your PDF and send it with confidence."),
        ),
        "about": (
            ("content", "", "A recognised structure", "We follow the Europass structure because recruiters and employers across Europe recognise it. Answer focused questions and get a clean, consistent document highlighting your experience, education, languages and skills."),
            ("content", "", "Designed to stay out of your way", "The builder combines focused forms, automatic saving, a live preview and print-ready PDF export."),
            ("content", "", "Privacy first", "Your CV data belongs to you. Nothing is shared or sold."),
            ("content", "", "Standards that matter", "Europass layout, A4 output and readable typography."),
            ("content", "", "Always improving", "New modules and export options are on the roadmap."),
        ),
        "terms": (
            ("content", "", "1. The service", "The site provides an online CV builder. By creating an account you agree to these terms."),
            ("content", "", "2. Your account", "You are responsible for keeping your login details secure and for the accuracy of the information you enter. One account per person."),
            ("content", "", "3. Acceptable use", "Do not use the service to create misleading CVs, impersonate someone else or abuse the platform, its infrastructure or other users."),
            ("content", "", "4. Your content", "You keep all rights to the content you add. You grant us only the technical permission needed to store and render it so the service can work."),
            ("content", "", "5. Availability and changes", "The service is provided as-is. Features may change, and access may be suspended for maintenance or abuse prevention."),
            ("content", "", "6. Contact", ""),
        ),
        "privacy": (
            ("content", "", "What we collect", "Account details (name, email, password hash), the profile information you choose to add and the CV content you create."),
            ("content", "", "Why we collect it", "To authenticate you, let you create and export your CV, and send transactional emails such as password resets."),
            ("content", "", "Where it is stored", "Account data is stored in a managed PostgreSQL database. Images are stored with our media provider. Sessions and short-lived caches use Redis. Access is restricted to the systems that need it."),
            ("content", "", "Your rights", "You can update your profile at any time, request an export of your data or ask for your account to be deleted."),
            ("content", "", "Cookies", "We use only essential cookies: a session cookie for login and a CSRF token for form security. No advertising cookies."),
            ("content", "", "Contact", ""),
        ),
    }

    for slug, page_blocks in blocks.items():
        page = saved_pages[slug]
        for order, (block_type, icon, heading, body) in enumerate(page_blocks):
            SitePageBlock.objects.using(database).create(
                page_id=page.pk,
                block_type=block_type,
                icon=icon,
                heading=heading,
                body=body,
                sort_order=order,
            )


def remove_seeded_content(apps, schema_editor):
    database = schema_editor.connection.alias
    apps.get_model("core", "SitePage").objects.using(database).filter(
        slug__in=("home", "about", "terms", "privacy")
    ).delete()
    apps.get_model("cvs", "CVTemplate").objects.using(database).filter(
        slug__in=("europass", "modern", "minimal")
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0002_sitepage_sitepageblock_useractivity"),
        ("cvs", "0003_cvtemplate"),
    ]

    operations = [
        migrations.RunPython(seed_admin_content, remove_seeded_content),
    ]
