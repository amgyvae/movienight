from django.db import migrations, models
from django.utils import timezone


def prepare_existing_data(apps, schema_editor):
    alias = schema_editor.connection.alias
    apps.get_model("preferences", "ImportJob").objects.using(alias).filter(
        status="falied"
    ).update(status="failed")
    apps.get_model("preferences", "UserRating").objects.using(alias).filter(
        review__isnull=True
    ).update(review="")
    # Old person IDs referenced Genre, not Person. Derived profiles must be rebuilt.
    apps.get_model("preferences", "TasteProfile").objects.using(alias).all().delete()


def restore_legacy_status(apps, schema_editor):
    apps.get_model("preferences", "ImportJob").objects.using(
        schema_editor.connection.alias
    ).filter(status="failed").update(status="falied")


def timestamp(model_name, name, **kwargs):
    return migrations.AddField(
        model_name=model_name,
        name=name,
        field=models.DateTimeField(
            default=timezone.now,
            verbose_name="Created at" if name == "created_at" else "Updated at",
            **kwargs,
        ),
        preserve_default=False,
    )


class Migration(migrations.Migration):
    dependencies = [("preferences", "0001_initial")]
    operations = [
        migrations.RunPython(prepare_existing_data, restore_legacy_status),
        migrations.RenameField("watchlistitem", "added_at", "created_at"),
        timestamp("userrating", "created_at", auto_now_add=True),
        timestamp("userrating", "updated_at", auto_now=True),
        timestamp("importjob", "updated_at", auto_now=True),
        timestamp("unmatchedentry", "created_at", auto_now_add=True),
        timestamp("unmatchedentry", "updated_at", auto_now=True),
        timestamp("tasteprofile", "created_at", auto_now_add=True),
        timestamp("watchlistitem", "updated_at", auto_now=True),
    ]
