from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0001_initial")]
    operations = [
        migrations.AddField(
            model_name="analysis",
            name="quick_summary",
            field=models.CharField(max_length=50, blank=True, default=""),
        ),
    ]
