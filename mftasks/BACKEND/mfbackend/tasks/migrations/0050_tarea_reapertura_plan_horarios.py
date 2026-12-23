from datetime import time

from django.db import migrations, models


HORARIOS_INICIALES = {
    0: (True, time(9, 0), time(18, 0)),
    1: (True, time(9, 0), time(18, 0)),
    2: (True, time(9, 0), time(18, 0)),
    3: (True, time(9, 0), time(18, 0)),
    4: (True, time(9, 0), time(18, 0)),
    5: (True, time(9, 0), time(13, 0)),
    6: (False, time(9, 0), time(13, 0)),
}


def sembrar_horarios_laborales(apps, schema_editor):
    HorarioLaboral = apps.get_model("tasks", "HorarioLaboral")
    existentes = set(HorarioLaboral.objects.values_list("dia", flat=True))
    for dia, (activo, hora_inicio, hora_fin) in HORARIOS_INICIALES.items():
        if dia in existentes:
            continue
        HorarioLaboral.objects.create(
            dia=dia,
            activo=activo,
            hora_inicio=hora_inicio,
            hora_fin=hora_fin,
        )


def congelar_entrega_base_reaperturas(apps, schema_editor):
    Tarea = apps.get_model("tasks", "Tarea")
    Tarea.objects.filter(
        reaperturas_cliente__gt=0,
        fecha_entrega_base__isnull=True,
        fecha_entrega_aproximada__isnull=False,
    ).update(fecha_entrega_base=models.F("fecha_entrega_aproximada"))


class Migration(migrations.Migration):

    dependencies = [
        ("tasks", "0049_configuracioncorreo_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="tarea",
            name="fecha_entrega_base",
            field=models.DateTimeField(
                blank=True,
                help_text=(
                    "Fecha de entrega original congelada al primer reapertura. "
                    "El plan efectivo suma las extensiones de reaperturas."
                ),
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="tarea",
            name="extension_reapertura_segundos",
            field=models.BigIntegerField(
                default=0,
                help_text=(
                    "Tiempo laboral adicional acumulado por reaperturas aprobadas."
                ),
            ),
        ),
        migrations.RunPython(
            sembrar_horarios_laborales,
            migrations.RunPython.noop,
        ),
        migrations.RunPython(
            congelar_entrega_base_reaperturas,
            migrations.RunPython.noop,
        ),
    ]
