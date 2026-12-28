import logging
from django.utils import timezone
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

logger = logging.getLogger(__name__)

ESTADOS_ABIERTOS = ["APROBADO", "EN_DESARROLLO", "STAND_BY"]


def _detalle_tareas(tareas):
    return [
        {
            "codigo": t.ticket or str(t.id),
            "titulo": t.asunto,
            "estado": t.get_estado_display(),
        }
        for t in tareas
    ]


def check_inicios_programados():
    """Worker APScheduler: APROBADO con fecha_inicio pasada y en jornada -> EN_DESARROLLO."""
    from .models import Tarea, TareaLog
    from .services.tiempo_laboral import esta_en_jornada
    from .services.logs import registrar_log
    from .services.notificaciones import notificar_tarea

    ahora = timezone.localtime(timezone.now())
    candidatas = Tarea.objects.filter(
        estado=Tarea.Estado.APROBADO,
        fecha_inicio__isnull=False,
        fecha_inicio__lte=ahora,
    ).select_related("equipo")

    count = 0
    for tarea in candidatas:
        # respetar horario laboral: solo inicia si ahora está en jornada
        if not esta_en_jornada(ahora):
            continue
        # dependencias
        from .views import _tiene_dependencias_pendientes_tarea
        pendientes = _tiene_dependencias_pendientes_tarea(tarea)
        if pendientes:
            continue
        try:
            with transaction.atomic():
                # re-check dentro de transacción con lock
                t = Tarea.objects.select_for_update().get(pk=tarea.pk)
                if t.estado != Tarea.Estado.APROBADO:
                    continue
                if t.fecha_inicio is None or t.fecha_inicio > timezone.localtime(timezone.now()):
                    continue
                if not esta_en_jornada(timezone.localtime(timezone.now())):
                    continue
                estado_ant = t.estado
                t.estado = Tarea.Estado.EN_DESARROLLO
                t.save(update_fields=["estado"])
                notificar_tarea(t)
                registrar_log(
                    tarea=t,
                    usuario=None,
                    tipo_evento=TareaLog.TipoEvento.INICIO,
                    estado_anterior=estado_ant,
                    estado_nuevo=t.estado,
                    detalle=f"Inicio programado ejecutado automáticamente a las {ahora.isoformat()} (horario laboral).",
                )
                count += 1
        except Exception as e:
            logger.exception(f"Error auto-inicio tarea {tarea.pk}: {e}")
    if count:
        logger.info(f"APScheduler: {count} tareas iniciadas automáticamente.")


def check_confirmaciones_vencidas():
    """Confirma automáticamente las soluciones cuyo plazo del cliente venció."""
    from .models import Tarea
    from .services.confirmacion import confirmar_automaticamente

    ahora = timezone.now()
    candidatas = Tarea.objects.filter(
        estado=Tarea.Estado.EN_REVISION_FINAL,
        confirmacion_cliente=Tarea.ConfirmacionCliente.PENDIENTE,
        fecha_limite_confirmacion__lte=ahora,
    )

    count = 0
    for tarea in candidatas:
        try:
            confirmar_automaticamente(tarea)
            count += 1
        except Exception as e:
            logger.exception(
                f"Error al auto-confirmar la solicitud {tarea.pk}: {e}"
            )

    if count:
        logger.info(
            "APScheduler: %s soluciones confirmadas automáticamente.",
            count,
        )

def check_aprobaciones_vencidas():
    from .models import Tarea
    from .services.aprobaciones import rechazar_solicitud_vencida

    ahora = timezone.now()

    candidatas = Tarea.objects.filter(
        estado__in=Tarea.ESTADOS_EN_ESPERA,
    ).filter(
        Q(fecha_limite_aprobacion__lte=ahora)
        |
        Q(fecha_limite_aprobacion__isnull=True)
    ).values_list("id", flat=True)

    count = 0

    for tarea_id in candidatas:
        try:
            if rechazar_solicitud_vencida(tarea_id):
                count += 1
        except Exception:
            logger.exception(
                "Error al vencer automáticamente la solicitud %s",
                tarea_id,
            )

    if count:
        logger.info(
            "APScheduler: %s solicitudes rechazadas por vencimiento.",
            count,
        )

def enviar_digest_miembros():
    """09:00 -> a miembros activos (no líderes): solicitudes sin solucionar."""
    from .models import Tarea
    from usuarios.models import Equipo, EquipoMiembro
    from .services.notificaciones_email import (
        obtener_correo_usuario,
        programar_correo_tarea,
        usuario_quiere_recibir,
    )

    enviados = 0

    for equipo in Equipo.objects.filter(activo=True):
        tareas = Tarea.objects.filter(
            equipo=equipo,
            estado__in=ESTADOS_ABIERTOS,
        ).order_by("estado", "fecha_creacion")

        if not tareas.exists():
            continue

        miembros = equipo.miembros.select_related("usuario").filter(
            estado=EquipoMiembro.EstadoMiembro.ACTIVO,
            rol_en_equipo__in=[
                EquipoMiembro.RolEnEquipo.MIEMBRO,
                EquipoMiembro.RolEnEquipo.SUB_LIDER,
            ],
        )

        correos = []
        for miembro in miembros:
            usuario = miembro.usuario
            if usuario is None or usuario.id == equipo.lider_id:
                continue
            if not usuario_quiere_recibir(usuario, "EQUIPO_ALERTA_DIARIA"):
                continue
            correo = obtener_correo_usuario(usuario)
            if correo:
                correos.append(correo)

        correos = list(dict.fromkeys(correos))
        if not correos:
            continue

        detalle = _detalle_tareas(tareas)
        programado = programar_correo_tarea(
            evento="EQUIPO_ALERTA_DIARIA",
            tarea=tareas.first(),
            destinatarios=correos,
            mensaje=(
                f"Tienes {len(detalle)} solicitud(es) sin solucionar "
                f"en el equipo {equipo.nombre}."
            ),
            contexto_adicional={
                "tareas": detalle,
                "equipo_nombre": equipo.nombre,
            },
        )
        if programado:
            enviados += 1

    if enviados:
        logger.info(
            "APScheduler: alertas diarias enviadas a %s equipo(s).",
            enviados,
        )


def ejecutar_digest_diario_si_corresponde():
    """Ejecuta el digest diario cuando la hora actual coincide con la configurada."""
    from .models import ConfiguracionAprobacion

    ahora = timezone.localtime(timezone.now())

    try:
        hora_configurada = ConfiguracionAprobacion.obtener().hora_alerta_diaria
    except Exception:
        logger.exception("No se pudo leer la hora de la alerta diaria; se omite.")
        return

    if (ahora.hour, ahora.minute) != (
        hora_configurada.hour,
        hora_configurada.minute,
    ):
        return

    from .services.calendario import es_dia_laborable

    if not es_dia_laborable(ahora.date()):
        return

    clave = f"digest_diario_enviado_{ahora.date().isoformat()}"
    if cache.get(clave):
        return

    # Marcar antes de enviar para evitar duplicados entre ejecuciones.
    cache.set(clave, True, timeout=60 * 60 * 20)
    enviar_digest_miembros()


_scheduler = None


def start_scheduler():
    global _scheduler
    if _scheduler is not None:
        return
    try:
        _scheduler = BackgroundScheduler(timezone=str(timezone.get_current_timezone()))
        _scheduler.add_job(
            check_inicios_programados,
            trigger=IntervalTrigger(seconds=60),
            id="check_inicios_programados",
            max_instances=1,
            coalesce=True,
            replace_existing=True,
        )
        _scheduler.add_job(
            check_confirmaciones_vencidas,
            trigger=IntervalTrigger(minutes=15),
            id="check_confirmaciones_vencidas",
            max_instances=1,
            coalesce=True,
            replace_existing=True,
        )
        # Digest diario a la hora configurada (se comprueba cada minuto)
        _scheduler.add_job(
            ejecutar_digest_diario_si_corresponde,
            trigger=IntervalTrigger(minutes=1),
            id="digest_miembros_diario",
            max_instances=1,
            coalesce=True,
            replace_existing=True,
        )

        _scheduler.add_job(
            check_aprobaciones_vencidas,
            trigger=IntervalTrigger(seconds=60),
            id="check_aprobaciones_vencidas",
            max_instances=1,
            coalesce=True,
            replace_existing=True,
        )
        _scheduler.start()
        logger.info(
            "APScheduler iniciado (auto-inicio cada 60s; digest diario a la hora configurada)."
        )
    except Exception as e:
        logger.exception(f"No se pudo iniciar APScheduler: {e}")
