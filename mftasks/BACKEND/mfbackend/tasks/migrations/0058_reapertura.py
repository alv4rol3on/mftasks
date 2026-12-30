from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("tasks", "0057_tarea_horas_limite_aprobacion_snapshot"),
    ]

    operations = [
        migrations.AlterField(
            model_name="tarealog",
            name="tipo_evento",
            field=models.CharField(
                choices=[
                    ("CREACION", "Creación"),
                    ("INICIO", "Inicio"),
                    ("CAMBIO_ESTADO", "Cambio de estado"),
                    ("STANDBY_INICIO", "Inicio de standby"),
                    ("STANDBY_FIN", "Fin de standby"),
                    ("FIN", "Fin"),
                    ("CAMBIO_ASIGNADO", "Cambio de asignado"),
                    ("CAMBIO_PROGRESO", "Cambio de progreso"),
                    ("CANCELACION", "Cancelación"),
                    ("INFORMACION_ADICIONAL", "Información adicional"),
                    ("CONFIRMACION_CLIENTE", "Confirmación del cliente"),
                    ("CONFIRMACION_AUTOMATICA", "Confirmación automática"),
                    ("REAPERTURA", "Reapertura"),
                    ("SOLICITUD_REAPERTURA", "Solicitud de reapertura"),
                    ("REAPERTURA_RECHAZADA", "Reapertura rechazada"),
                    ("CAMBIO_PRIORIDAD", "Cambio de prioridad"),
                    ("CAMBIO_NOMBRE_SUBTAREA", "Cambio de nombre de subtarea"),
                    ("CIERRE", "Cierre de la solicitud"),
                    ("CREACION_REAPERTURA", "Creación de reapertura"),
                ],
                max_length=30,
            ),
        ),
        migrations.CreateModel(
            name="Reapertura",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("motivo_reapertura", models.TextField()),
                (
                    "imagen_adjunto",
                    models.FileField(blank=True, null=True, upload_to="reaperturas/"),
                ),
                ("fecha_creacion", models.DateTimeField(auto_now_add=True)),
                (
                    "creado_por",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="reaperturas_solicitadas",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "tarea",
                    models.OneToOneField(
                        help_text="Nueva solicitud de trabajo creada por la reapertura.",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="datos_reapertura",
                        to="tasks.tarea",
                    ),
                ),
                (
                    "tarea_original",
                    models.ForeignKey(
                        help_text="Solicitud solucionada que originó la reapertura.",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="reaperturas_creadas",
                        to="tasks.tarea",
                    ),
                ),
            ],
            options={
                "ordering": ["fecha_creacion", "id"],
            },
        ),
        migrations.AddIndex(
            model_name="reapertura",
            index=models.Index(
                fields=["tarea_original", "fecha_creacion"],
                name="idx_reapertura_original_fecha",
            ),
        ),
        migrations.AddConstraint(
            model_name="reapertura",
            constraint=models.CheckConstraint(
                check=models.Q(("tarea", models.F("tarea_original")), _negated=True),
                name="chk_reapertura_no_auto",
            ),
        ),
    ]
