from django.db import migrations, models


def copiar_asignados(apps, schema_editor):
    Subtarea = apps.get_model("tasks", "Subtarea")
    Asignacion = Subtarea.asignados.through

    existentes = []
    for subtarea in Subtarea.objects.all().only("id", "asignado_id"):
        if subtarea.asignado_id:
            existentes.append(
                Asignacion(subtarea_id=subtarea.id, user_id=subtarea.asignado_id)
            )
    if existentes:
        Asignacion.objects.bulk_create(existentes, ignore_conflicts=True)


def revertir_asignados(apps, schema_editor):
    Subtarea = apps.get_model("tasks", "Subtarea")
    for subtarea in Subtarea.objects.all():
        primero = subtarea.asignados.order_by("id").first()
        if primero:
            Subtarea.objects.filter(pk=subtarea.pk).update(asignado_id=primero.id)


class Migration(migrations.Migration):

    dependencies = [
        ("tasks", "0047_configuracionaprobacion_reaperturas_permitidas_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="subtarea",
            name="asignados",
            field=models.ManyToManyField(
                related_name="subtareas_asignadas", to="usuarios.user"
            ),
        ),
        migrations.AlterField(
            model_name="subtarea",
            name="asignado",
            field=models.ForeignKey(
                null=True,
                on_delete=models.deletion.PROTECT,
                related_name="subtareas_legacy",
                to="usuarios.user",
            ),
        ),
        migrations.RunPython(copiar_asignados, revertir_asignados),
        migrations.RemoveIndex(
            model_name="subtarea",
            name="tasks_subta_asignad_5092fc_idx",
        ),
        migrations.RemoveField(
            model_name="subtarea",
            name="asignado",
        ),
    ]
