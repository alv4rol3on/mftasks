from django.db import transaction

from usuarios.jerarquia import lider_tiene_autoaprobacion

from ..models import ConfiguracionAprobacion, Reapertura, Tarea, TareaLog
from ..permissions import (
    hay_aprobadores_con_permiso,
    puede_observar_tarea,
    tiene_permiso_subcampana,
    usuarios_aprobadores_de_tarea,
)
from .archivos import validar_imagen_reapertura
from .logs import registrar_log
from .notificaciones import notificar_tarea
from .notificaciones_email import (
    obtener_correo_usuario,
    programar_correo_equipo,
    programar_correo_tarea,
    usuario_quiere_recibir,
)
from .rich_text import sanitizar_html


class ReaperturaInvalida(Exception):
    """Error de negocio al crear una reapertura."""


def max_reaperturas_nuevas() -> int:
    try:
        return int(ConfiguracionAprobacion.obtener().reaperturas_permitidas or 0)
    except Exception:
        return 0


def reaperturas_creadas_count(tarea) -> int:
    return tarea.reaperturas_creadas.count()


def reaperturas_restantes(tarea) -> int:
    return max(0, max_reaperturas_nuevas() - reaperturas_creadas_count(tarea))


def _puede_por_permisos(usuario, tarea) -> bool:
    if usuario is None or not getattr(usuario, "is_authenticated", False):
        return False
    if not getattr(usuario, "is_active", False):
        return False
    if tarea is None:
        return False
    if tarea.estado != Tarea.Estado.SOLUCIONADO:
        return False
    if tarea.solicitante_id != usuario.id:
        return False
    return puede_observar_tarea(usuario, tarea)


def puede_crear_reapertura(usuario, tarea) -> bool:
    if not _puede_por_permisos(usuario, tarea):
        return False
    return reaperturas_restantes(tarea) > 0


def _validar_contexto_heredado(tarea_original):
    equipo = tarea_original.equipo
    subcampana = tarea_original.subcampana

    if equipo is None or not equipo.activo:
        raise ReaperturaInvalida(
            "El equipo de la solicitud original no está activo."
        )
    if subcampana is None:
        raise ReaperturaInvalida(
            "La solicitud original no tiene una subcampaña válida."
        )

    campana = subcampana.campana
    entidad = campana.entidad
    if (
        not subcampana.activo
        or subcampana.eliminado
        or not campana.activo
        or campana.eliminado
        or not entidad.activo
        or entidad.eliminado
    ):
        raise ReaperturaInvalida(
            "La subcampaña de la solicitud original no está disponible."
        )

    lider = equipo.lider
    if lider is None or not tiene_permiso_subcampana(lider, subcampana):
        raise ReaperturaInvalida(
            "El equipo de la solicitud original no está habilitado "
            "para la subcampaña elegida."
        )

    tarea_validacion = Tarea(equipo=equipo, subcampana=subcampana)
    tiene_aprobadores = hay_aprobadores_con_permiso(tarea_validacion)
    lider_autoaprueba = lider_tiene_autoaprobacion(equipo)
    if not tiene_aprobadores and not lider_autoaprueba:
        raise ReaperturaInvalida(
            "No es posible crear la reapertura: no existen aprobadores "
            "habilitados para la subcampaña de la solicitud original."
        )


def _correos_aprobadores(tarea, evento):
    correos = []
    for usuario in usuarios_aprobadores_de_tarea(tarea):
        if not usuario_quiere_recibir(usuario, evento):
            continue
        correo = obtener_correo_usuario(usuario)
        if correo:
            correos.append(correo)
    return list(dict.fromkeys(correos))


def _correos_lider(equipo, evento):
    lider = getattr(equipo, "lider", None)
    if lider is None or not usuario_quiere_recibir(lider, evento):
        return []
    correo = obtener_correo_usuario(lider)
    return [correo] if correo else []


def _notificar_fase(tarea, fase):
    if fase == Tarea.PasoAprobacion.APROBADORES:
        correos = _correos_aprobadores(tarea, "SOLICITUD_PENDIENTE_APROBADORES")
        if not correos:
            return False
        return programar_correo_tarea(
            evento="SOLICITUD_PENDIENTE_APROBADORES",
            tarea=tarea,
            destinatarios=correos,
            mensaje=(
                f"La solicitud {tarea.ticket or tarea.id} está pendiente de "
                "aprobación. Cualquiera de los aprobadores del equipo puede resolverla."
            ),
            contexto_adicional={
                "nivel_nombre": "Aprobadores",
                "nivel": fase,
            },
        )

    if fase == Tarea.PasoAprobacion.LIDER:
        correos = _correos_lider(tarea.equipo, "EQUIPO_PENDIENTE_REVISION")
        if not correos:
            return False
        return programar_correo_tarea(
            evento="SOLICITUD_PENDIENTE_LIDER",
            tarea=tarea,
            destinatarios=correos,
            mensaje=(
                f"La solicitud {tarea.ticket or tarea.id} fue aprobada por "
                "los aprobadores y espera tu revisión como líder del equipo."
            ),
            contexto_adicional={
                "nivel_nombre": "Líder",
                "nivel": fase,
            },
        )

    return False


def _crear_tarea_reapertura(tarea_original, usuario, motivo):
    equipo = tarea_original.equipo
    subcampana = tarea_original.subcampana

    tarea_validacion = Tarea(equipo=equipo, subcampana=subcampana)
    tiene_aprobadores = hay_aprobadores_con_permiso(tarea_validacion)
    lider_autoaprueba = lider_tiene_autoaprobacion(equipo)

    if not tiene_aprobadores and not lider_autoaprueba:
        raise ReaperturaInvalida(
            "No es posible crear la reapertura: no existen aprobadores "
            "habilitados para la subcampaña de la solicitud original."
        )

    if tiene_aprobadores:
        estado_inicial = Tarea.Estado.EN_ESPERA_SUPERIORES
        paso_inicial = Tarea.PasoAprobacion.APROBADORES
    else:
        estado_inicial = Tarea.Estado.EN_ESPERA_EQUIPO
        paso_inicial = Tarea.PasoAprobacion.LIDER

    ticket_original = tarea_original.ticket or f"#{tarea_original.id}"
    asunto = f"REAPERTURA {ticket_original} - {tarea_original.asunto}"[:200]

    return Tarea.objects.create(
        asunto=asunto,
        tipo_solicitud=tarea_original.tipo_solicitud,
        detalle_tipo_solicitud=tarea_original.detalle_tipo_solicitud,
        descripcion=sanitizar_html(motivo),
        prioridad=tarea_original.prioridad,
        equipo=equipo,
        subcampana=subcampana,
        solicitante=usuario,
        estado=estado_inicial,
        paso_aprobacion=paso_inicial,
        progreso=0,
        activo=True,
    )


def crear_reapertura(tarea_original, usuario, motivo, imagen=None):
    motivo_limpio = (motivo or "").strip()
    if not motivo_limpio:
        raise ReaperturaInvalida("El motivo de reapertura es obligatorio.")

    if not _puede_por_permisos(usuario, tarea_original):
        raise ReaperturaInvalida(
            "Solo el solicitante original puede crear una reapertura de esta solicitud."
        )
    if reaperturas_restantes(tarea_original) <= 0:
        raise ReaperturaInvalida(
            "Se alcanzó el límite de reaperturas permitidas para esta solicitud."
        )

    validar_imagen_reapertura(imagen)

    with transaction.atomic():
        original = (
            Tarea.objects.select_for_update()
            .select_related("equipo", "subcampana__campana__entidad", "prioridad")
            .get(pk=tarea_original.pk)
        )

        if original.estado != Tarea.Estado.SOLUCIONADO:
            raise ReaperturaInvalida(
                "Solo se puede crear una reapertura de una solicitud solucionada."
            )
        if not _puede_por_permisos(usuario, original):
            raise ReaperturaInvalida(
                "Solo el solicitante original puede crear una reapertura de esta solicitud."
            )
        if reaperturas_restantes(original) <= 0:
            raise ReaperturaInvalida(
                "Se alcanzó el límite de reaperturas permitidas para esta solicitud."
            )

        _validar_contexto_heredado(original)

        nueva_tarea = _crear_tarea_reapertura(original, usuario, motivo_limpio)

        reapertura = Reapertura.objects.create(
            tarea=nueva_tarea,
            tarea_original=original,
            motivo_reapertura=motivo_limpio,
            imagen_adjunto=imagen,
            creado_por=usuario,
        )

        registrar_log(
            tarea=nueva_tarea,
            usuario=usuario,
            tipo_evento=TareaLog.TipoEvento.CREACION,
            estado_nuevo=nueva_tarea.estado,
            detalle=(
                f"Solicitud creada por reapertura de la solicitud "
                f"{original.ticket or original.pk}"
            ),
        )
        registrar_log(
            tarea=original,
            usuario=usuario,
            tipo_evento=TareaLog.TipoEvento.CREACION_REAPERTURA,
            detalle=(
                f"Se creó la solicitud de reapertura "
                f"{nueva_tarea.ticket or nueva_tarea.pk}."
            ),
        )

        programar_correo_tarea(
            evento="SOLICITUD_CREADA",
            tarea=nueva_tarea,
            usuario_destinatario=usuario,
            mensaje="Tu solicitud de reapertura fue registrada correctamente.",
        )
        programar_correo_equipo(
            evento="EQUIPO_NUEVA_SOLICITUD",
            tarea=nueva_tarea,
            mensaje="Se registró una nueva solicitud de reapertura en tu equipo.",
        )
        _notificar_fase(nueva_tarea, nueva_tarea.paso_aprobacion)

        transaction.on_commit(lambda: notificar_tarea(nueva_tarea))

    return reapertura


def listar_reaperturas(tarea_original):
    return (
        tarea_original.reaperturas_creadas
        .select_related("tarea", "creado_por")
        .order_by("fecha_creacion", "id")
    )
