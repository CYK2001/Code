from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('projects', '0003_environment_cookies'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='environment',
            name='cookies',
        ),
    ]
