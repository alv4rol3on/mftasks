from datetime import date, time, timedelta

from django.db import migrations, models
import django.db.models.deletion
from django.utils import timezone


def _fecha_local(valor):
    if valor is None:
        return None
    if timezone.is_aware(valor):
        return timezone.localtime(valor).date()
    return valor.date() if hasattr(valor, "date") else valor


def migrar_horarios_a_calendario(apps, schema_editor):
    HorarioLaboral = apps.get_model("tasks", "HorarioLaboral")
    TipoDia = apps.get_model("tasks", "TipoDia")
    TramoDia = apps.get_model("tasks", "TramoDia")
    CalendarioDia = apps.get_model("tasks", "CalendarioDia")
    Tarea = apps.get_model("tasks", "Tarea")
    TareaLog = apps.get_model("tasks", "TareaLog")

    horarios = list(HorarioLaboral.objects.all().order_by("dia"))
    if not horarios:
        return

    tipos_por_clave = {}
    tipo_por_dia = {}
    orden_tipo = 0

    def obtener_tipo(clave):
        nonlocal orden_tipo
        if clave in tipos_por_clave:
            return tipos_por_clave[clave]

        if clave is None:
            nombre_base = "No laborable"
        else:
            inicio, fin = clave
            nombre_base = f"Jornada {inicio.strftime('%H:%M')}-{fin.strftime('%H:%M')}"

        nombre = nombre_base
        sufijo = 2
        while TipoDia.objects.filter(nombre=nombre).exists():
            nombre = f"{nombre_base} ({sufijo})"
            sufijo += 1

        tipo = TipoDia.objects.create(
            nombre=nombre,
            color="#64748b" if clave is None else "#2563eb",
            orden=orden_tipo,
            activo=True,
        )
        orden_tipo += 1
        if clave is not None:
            inicio, fin = clave
            TramoDia.objects.create(
                tipo_dia=tipo,
                hora_inicio=inicio,
                hora_fin=fin,
                orden=0,
            )
        tipos_por_clave[clave] = tipo
        return tipo

    for horario in horarios:
        clave = (
            (horario.hora_inicio, horario.hora_fin)
            if horario.activo
            else None
        )
        tipo_por_dia[horario.dia] = obtener_tipo(clave)

    candidatas = []
    primera_tarea = (
        Tarea.objects.order_by("fecha_creacion")
        .values_list("fecha_creacion", flat=True)
        .first()
    )
    candidatas.append(_fecha_local(primera_tarea))
    primer_log = (
        TareaLog.objects.order_by("fecha")
        .values_list("fecha", flat=True)
        .first()
    )
    candidatas.append(_fecha_local(primer_log))
    candidatas = [f for f in candidatas if f is not None]

    hoy = timezone.localdate()
    inicio_anio = date(hoy.year, 1, 1)
    inicio = min([inicio_anio, *candidatas])
    fin = hoy + timedelta(days=400)

    existentes = set(
        CalendarioDia.objects.filter(fecha__gte=inicio, fecha__lte=fin)
        .values_list("fecha", flat=True)
    )

    a_crear = []
    cursor = inicio
    while cursor <= fin:
        if cursor not in existentes:
            tipo = tipo_por_dia.get(cursor.weekday())
            if tipo is not None:
                a_crear.append(
                    CalendarioDia(fecha=cursor, tipo_dia=tipo, nota="")
                )
        cursor += timedelta(days=1)

    for i in range(0, len(a_crear), 500):
        CalendarioDia.objects.bulk_create(a_crear[i:i + 500])


class Migration(migrations.Migration):

    dependencies = [
        ("tasks", "0052_otorgamiento_motivo_aceptacion"),
    ]

    operations = [
        migrations.CreateModel(
            name="TipoDia",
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
                (
                    "nombre",
                    models.CharField(
                        max_length=100,
                        unique=True,
                        verbose_name="Nombre del tipo de día",
                    ),
                ),
                (
                    "color",
                    models.CharField(
                        default="#64748b",
                        help_text=(
                            "Color hexadecimal (#RRGGBB) para identificar el tipo "
                            "en el calendario."
                        ),
                        max_length=7,
                        verbose_name="Color",
                    ),
                ),
                ("orden", models.PositiveSmallIntegerField(default=0)),
                ("activo", models.BooleanField(default=True)),
            ],
            options={
                "verbose_name": "Tipo de día",
                "verbose_name_plural": "Tipos de día",
                "ordering": ["orden", "nombre"],
            },
        ),
        migrations.CreateModel(
            name="TramoDia",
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
                ("hora_inicio", models.TimeField(verbose_name="Hora de inicio")),
                ("hora_fin", models.TimeField(verbose_name="Hora de fin")),
                ("orden", models.PositiveSmallIntegerField(default=0)),
                (
                    "tipo_dia",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="tramos",
                        to="tasks.tipodia",
                    ),
                ),
            ],
            options={
                "verbose_name": "Tramo horario",
                "verbose_name_plural": "Tramos horarios",
                "ordering": ["orden", "hora_inicio"],
            },
        ),
        migrations.CreateModel(
            name="CalendarioDia",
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
                (
                    "fecha",
                    models.DateField(unique=True, verbose_name="Fecha"),
                ),
                (
                    "nota",
                    models.CharField(blank=True, default="", max_length=255),
                ),
                ("actualizado", models.DateTimeField(auto_now=True)),
                (
                    "tipo_dia",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="dias",
                        to="tasks.tipodia",
                        verbose_name="Tipo de día",
                    ),
                ),
            ],
            options={
                "verbose_name": "Día del calendario",
                "verbose_name_plural": "Días del calendario",
                "ordering": ["fecha"],
            },
        ),
        migrations.RunPython(
            migrar_horarios_a_calendario,
            migrations.RunPython.noop,
        ),
        migrations.DeleteModel(
            name="HorarioLaboral",
        ),
    ]
