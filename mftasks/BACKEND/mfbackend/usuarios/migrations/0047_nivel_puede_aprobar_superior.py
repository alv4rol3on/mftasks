from django.db import migrations, models


def marcar_minimos_sin_aprobar(apps, schema_editor):
    """Deja desactivado el permiso en los niveles hoja (sin subordinados).

    El permiso nace activado para conservar el comportamiento actual en los
    niveles que aprueban; los niveles más bajos no pueden aprobar a nadie, así
    que quedan desactivados.
    """
    Nivel = apps.get_model("usuarios", "Nivel")
    con_subordinados = set(
        Nivel.objects.exclude(superior_id=None).values_list("superior_id", flat=True)
    )
    Nivel.objects.exclude(pk__in=con_subordinados).update(
        puede_aprobar_superior=False
    )


def sin_operacion(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("usuarios", "0046_remove_equipo_alcance_integrantes_and_more"),
    ]

    operations = [
        # Se añade con default=True para conservar el comportamiento actual en
        # los niveles que ya aprobaban. La administración (NivelModal) crea los
        # niveles nuevos con el permiso desactivado (opt-in).
        migrations.AddField(
            model_name="nivel",
            name="puede_aprobar_superior",
            field=models.BooleanField(
                default=True,
                help_text=(
                    "Si está activo, los usuarios de este nivel pueden aprobar "
                    "solicitudes de equipos cuyo líder tenga un nivel inferior. "
                    "No aplica al nivel más bajo (sin niveles inferiores)."
                ),
            ),
        ),
        migrations.RunPython(
            marcar_minimos_sin_aprobar,
            sin_operacion,
        ),
    ]
