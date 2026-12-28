from django.db import migrations, models


def completar_horas_limite_aprobacion(apps, schema_editor):
    Tarea = apps.get_model("tasks", "Tarea")
    ConfiguracionAprobacion = apps.get_model("tasks", "ConfiguracionAprobacion")

    configuracion = ConfiguracionAprobacion.objects.first()
    horas = configuracion.horas_limite if configuracion else 72
    Tarea.objects.filter(
        horas_limite_aprobacion_snapshot__isnull=True
    ).update(horas_limite_aprobacion_snapshot=horas)


class Migration(migrations.Migration):

    dependencies = [
        ("tasks", "0056_feriado_fecha_unica"),
    ]

    operations = [
        migrations.AddField(
            model_name="tarea",
            name="horas_limite_aprobacion_snapshot",
            field=models.PositiveSmallIntegerField(
                blank=True,
                help_text=(
                    "Horas límite de aprobación vigentes al crear la solicitud. "
                    "Se usa para recalcular el plazo sin alterar su configuración original."
                ),
                null=True,
            ),
        ),
        migrations.RunPython(
            completar_horas_limite_aprobacion,
            migrations.RunPython.noop,
        ),
    ]
