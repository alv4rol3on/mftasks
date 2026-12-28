from datetime import timedelta

from django.db import transaction
from django.utils import timezone


def obtener_fecha_limite_aprobacion(tarea):
    # Si ya tiene fecha límite, respetar la fecha existente.
    if tarea.fecha_limite_aprobacion:
        return tarea.fecha_limite_aprobacion

    # Solicitudes antiguas sin fecha límite:
    # calcular el vencimiento usando horas laborales.
    from tasks.models import ConfiguracionAprobacion
    from tasks.services.tiempo_laboral import sumar_tiempo_laboral

    horas = (
        tarea.horas_limite_aprobacion_snapshot
        or ConfiguracionAprobacion.obtener().horas_limite
    )

    return sumar_tiempo_laboral(
        tarea.fecha_creacion,
        timedelta(hours=horas),
    )


def aprobacion_vencida(tarea):
    return obtener_fecha_limite_aprobacion(tarea) <= timezone.now()


def rechazar_solicitud_vencida(tarea_id):
    from tasks.models import Tarea, AprobacionTarea, TareaLog
    from tasks.services.logs import registrar_log
    from tasks.services.notificaciones import notificar_tarea
    from tasks.services.notificaciones_email import programar_correo_tarea

    motivo = (
        "La solicitud fue rechazada automáticamente debido a que "
        "se ha cumplido el plazo máximo para una respuesta."
    )

    with transaction.atomic():
        try:
            tarea = (
                Tarea.objects
                .select_for_update()
                .select_related("solicitante")
                .get(pk=tarea_id)
            )
        except Tarea.DoesNotExist:
            return False

        if tarea.estado not in Tarea.ESTADOS_EN_ESPERA:
            return False

        if not aprobacion_vencida(tarea):
            return False

        estado_anterior = tarea.estado

        AprobacionTarea.objects.create(
            tarea=tarea,
            nivel=tarea.paso_aprobacion,
            usuario=None,
            accion=AprobacionTarea.Accion.RECHAZADO,
            motivo=motivo,
        )

        tarea.estado = Tarea.Estado.RECHAZADO
        tarea.paso_aprobacion = Tarea.PasoAprobacion.COMPLETADO
        tarea.motivo_rechazo = motivo
        tarea.fecha_respuesta = timezone.localtime(timezone.now())

        tarea.save(update_fields=[
            "estado",
            "paso_aprobacion",
            "motivo_rechazo",
            "fecha_respuesta",
        ])

    registrar_log(
        tarea=tarea,
        usuario=None,
        tipo_evento=TareaLog.TipoEvento.CAMBIO_ESTADO,
        estado_anterior=estado_anterior,
        estado_nuevo=tarea.estado,
        detalle=motivo,
    )

    notificar_tarea(tarea)

    programar_correo_tarea(
        evento="SOLICITUD_RECHAZADA",
        tarea=tarea,
        usuario_destinatario=tarea.solicitante,
        mensaje=motivo,
    )

    return True