from django.db import migrations


def eliminar_datos_iniciales_calendario(apps, schema_editor):
    CalendarioDia = apps.get_model("tasks", "CalendarioDia")
    TramoDia = apps.get_model("tasks", "TramoDia")
    TipoDia = apps.get_model("tasks", "TipoDia")

    CalendarioDia.objects.all().delete()
    TramoDia.objects.all().delete()
    TipoDia.objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ("tasks", "0054_feriado"),
    ]

    operations = [
        migrations.RunPython(
            eliminar_datos_iniciales_calendario,
            migrations.RunPython.noop,
        ),
    ]
