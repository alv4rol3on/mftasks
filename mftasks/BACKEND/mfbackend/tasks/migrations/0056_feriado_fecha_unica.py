from datetime import timedelta

from django.db import migrations, models


def convertir_rangos_a_fechas(apps, schema_editor):
    Feriado = apps.get_model("tasks", "Feriado")

    registros = list(Feriado.objects.all().order_by("id"))
    por_fecha = {}
    for feriado in registros:
        cursor = feriado.fecha_inicio
        fin = feriado.fecha_fin or feriado.fecha_inicio
        while cursor <= fin:
            if cursor not in por_fecha:
                por_fecha[cursor] = feriado.nombre
            cursor += timedelta(days=1)

    Feriado.objects.all().delete()
    if por_fecha:
        Feriado.objects.bulk_create([
            Feriado(nombre=nombre, fecha=fecha)
            for fecha, nombre in sorted(por_fecha.items())
        ])


class Migration(migrations.Migration):

    dependencies = [
        ("tasks", "0055_eliminar_tipos_dia_iniciales"),
    ]

    operations = [
        migrations.AddField(
            model_name="feriado",
            name="fecha",
            field=models.DateField(null=True, verbose_name="Fecha"),
        ),
        migrations.RunPython(
            convertir_rangos_a_fechas,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="feriado",
            name="fecha",
            field=models.DateField(unique=True, verbose_name="Fecha"),
        ),
        migrations.RemoveField(
            model_name="feriado",
            name="fecha_inicio",
        ),
        migrations.RemoveField(
            model_name="feriado",
            name="fecha_fin",
        ),
        migrations.AlterModelOptions(
            name="feriado",
            options={
                "ordering": ["fecha", "nombre"],
                "verbose_name": "Feriado",
                "verbose_name_plural": "Feriados",
            },
        ),
    ]
