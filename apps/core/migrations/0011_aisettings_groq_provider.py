from django.db import migrations, models


GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"


def set_existing_configs_to_openai_compatible(apps, schema_editor):
    database = schema_editor.connection.alias
    AISettings = apps.get_model("core", "AISettings")
    AISettings.objects.using(database).filter(provider="openai-compatible").update(
        groq_model="llama-3.3-70b-versatile"
    )


def reverse_noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0010_subscription_terms"),
    ]

    operations = [
        migrations.AddField(
            model_name="aisettings",
            name="provider",
            field=models.CharField(
                choices=[
                    ("openai-compatible", "OpenAI-compatible"),
                    ("groq", "Groq"),
                ],
                default="openai-compatible",
                help_text="Groq uses its OpenAI-compatible endpoint for summaries and CV tools.",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="aisettings",
            name="groq_api_key",
            field=models.CharField(
                blank=True,
                help_text="Groq API key used only when the Groq provider is selected.",
                max_length=500,
            ),
        ),
        migrations.AddField(
            model_name="aisettings",
            name="groq_model",
            field=models.CharField(
                default="llama-3.3-70b-versatile",
                help_text="Groq model used for summaries, suggestions, cover letters and ATS checks.",
                max_length=120,
            ),
        ),
        migrations.RunPython(
            set_existing_configs_to_openai_compatible,
            reverse_noop,
        ),
    ]
