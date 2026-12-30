from django.contrib import admin
from .models import (
    AprobacionTarea,
    Tarea,
    ArchivoTarea,
    ArchivoCierre,
    CierreTarea,
    Reapertura,
    Subtarea,
    TareaLog,
    CalendarioDia,
    Feriado,
    TipoDia,
    TramoDia,
    ConfiguracionAprobacion,
    Prioridad,
    TipoSolicitud,
)


@admin.register(TipoSolicitud)
class TipoSolicitudAdmin(admin.ModelAdmin):

    list_display = (
        "codigo",
        "nombre",
        "orden",
        "requiere_detalle",
        "activo",
    )

    list_editable = (
        "orden",
        "requiere_detalle",
        "activo",
    )

    list_filter = (
        "activo",
        "requiere_detalle",
    )

    search_fields = (
        "codigo",
        "nombre",
    )

    ordering = ("orden", "nombre")


@admin.register(Prioridad)
class PrioridadAdmin(admin.ModelAdmin):

    list_display = (
        "codigo",
        "nombre",
        "orden",
        "color",
        "activo",
    )

    list_editable = (
        "orden",
        "color",
        "activo",
    )

    list_filter = (
        "activo",
    )

    search_fields = (
        "codigo",
        "nombre",
    )

    ordering = ("orden",)


@admin.register(Tarea)
class TareaAdmin(admin.ModelAdmin):

    list_display = (
        "ticket",
        "asunto",
        "tipo_solicitud",
        "prioridad",
        "estado",
        "paso_aprobacion",
        "equipo",
        "solicitante",
        "aprobador",
        "fecha_creacion",
    )

    list_filter = (
        "tipo_solicitud",
        "prioridad",
        "estado",
        "paso_aprobacion",
        "equipo",
    )

    search_fields = (
        "ticket",
        "asunto",
        "descripcion",
    )

    autocomplete_fields = (
        "tipo_solicitud",
        "prioridad",
        "equipo",
        "solicitante",
        "aprobador",
    )

    list_select_related = (
        "tipo_solicitud",
        "prioridad",
        "equipo",
        "solicitante",
        "aprobador",
    )


@admin.register(AprobacionTarea)
class AprobacionTareaAdmin(admin.ModelAdmin):

    list_display = (
        "tarea",
        "nivel",
        "accion",
        "usuario",
        "fecha",
    )

    list_filter = (
        "nivel",
        "accion",
    )

    search_fields = (
        "tarea__ticket",
        "tarea__asunto",
        "usuario__nombres",
        "usuario__apellidos",
        "usuario__email",
    )

    autocomplete_fields = (
        "tarea",
        "usuario",
    )

    list_select_related = (
        "tarea",
        "usuario",
    )


class TramoDiaInline(admin.TabularInline):
    model = TramoDia
    extra = 1
    fields = ("hora_inicio", "hora_fin", "orden")


@admin.register(TipoDia)
class TipoDiaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "color", "orden", "activo")
    list_editable = ("color", "orden", "activo")
    search_fields = ("nombre",)
    inlines = [TramoDiaInline]


@admin.register(CalendarioDia)
class CalendarioDiaAdmin(admin.ModelAdmin):
    list_display = ("fecha", "tipo_dia", "nota")
    list_filter = ("tipo_dia",)
    search_fields = ("fecha", "nota")
    date_hierarchy = "fecha"
    list_select_related = ("tipo_dia",)


@admin.register(Feriado)
class FeriadoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "fecha")
    search_fields = ("nombre",)
    date_hierarchy = "fecha"

@admin.register(ConfiguracionAprobacion)
class ConfiguracionAprobacionAdmin(admin.ModelAdmin):
    list_display = (
        "horas_limite",
        "horas_confirmacion",
        "reaperturas_permitidas",
        "hora_alerta_diaria",
    )
    fields = (
        "horas_limite",
        "horas_confirmacion",
        "reaperturas_permitidas",
        "hora_alerta_diaria",
    )

    def save_model(self, request, obj, form, change):
        from datetime import timedelta

        from .services.tiempo_laboral import sumar_tiempo_laboral

        horas_anteriores = None
        if change:
            previa = ConfiguracionAprobacion.objects.filter(pk=obj.pk).first()
            if previa is not None:
                horas_anteriores = previa.horas_limite

        # Reaperturas: 0 si la confirmación está desactivada; 1..10 si está
        # activa. El mínimo de 1 no lo impone el validador del modelo.
        if obj.horas_confirmacion == 0:
            obj.reaperturas_permitidas = 0
        elif obj.reaperturas_permitidas < 1:
            obj.reaperturas_permitidas = 2

        super().save_model(request, obj, form, change)

        if horas_anteriores is None or horas_anteriores == obj.horas_limite:
            return

        # Las solicitudes creadas antes del cambio conservan su plazo.
        # Solo se completan las antiguas que no tengan fecha registrada.
        pendientes = Tarea.objects.filter(
            estado__in=Tarea.ESTADOS_EN_ESPERA,
            activo=True,
            fecha_limite_aprobacion__isnull=True,
        )

        tareas_actualizadas = []
        for tarea in pendientes.iterator():
            tarea.fecha_limite_aprobacion = sumar_tiempo_laboral(
                tarea.fecha_creacion,
                timedelta(hours=horas_anteriores),
            )
            tarea.horas_limite_aprobacion_snapshot = horas_anteriores
            tareas_actualizadas.append(tarea)

        if tareas_actualizadas:
            Tarea.objects.bulk_update(
                tareas_actualizadas,
                ["fecha_limite_aprobacion", "horas_limite_aprobacion_snapshot"],
                batch_size=200,
            )

    def has_add_permission(self, request):
        return not ConfiguracionAprobacion.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

admin.site.register(ArchivoTarea)
admin.site.register(Subtarea)
admin.site.register(TareaLog)
admin.site.register(CierreTarea)
admin.site.register(ArchivoCierre)
admin.site.register(Reapertura)

