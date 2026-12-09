from django.db import IntegrityError, transaction

from ..models import CierreTarea, Subtarea, Tarea, TareaLog
from .archivos import guardar_archivos_cierre, validar_archivos
from .confirmacion import programar_confirmacion
from .logs import registrar_log
from .rich_text import html_a_texto, sanitizar_html


class CierreInvalido(Exception):
    pass


def subtareas_completadas(tarea: Tarea) -> bool:
    """True si hay al menos una subtarea activa y todas están solucionadas."""
    activas = list(Subtarea.objects.filter(tarea=tarea, activo=True))
    if not activas:
        return False
    return all(s.estado == Subtarea.Estado.SOLUCIONADO for s in activas)


def cierre_del_ciclo(tarea: Tarea):
    """Cierre correspondiente al ciclo actual de reaperturas (o None)."""
    return CierreTarea.objects.filter(
        tarea=tarea,
        reapertura_numero=tarea.reaperturas_cliente,
    ).first()


def cierre_disponible(tarea: Tarea) -> bool:
    """El equipo terminó el trabajo y aún no registró el cierre del ciclo."""
    if not tarea.activo or tarea.estado != Tarea.Estado.EN_DESARROLLO:
        return False
    if not subtareas_completadas(tarea):
        return False
    return cierre_del_ciclo(tarea) is None


def puede_cerrar(tarea: Tarea, usuario) -> bool:
    from ..permissions import es_parte_del_equipo

    if not usuario or not getattr(usuario, "is_authenticated", False):
        return False
    if not es_parte_del_equipo(usuario, tarea.equipo):
        return False
    return cierre_disponible(tarea)


def registrar_cierre(tarea: Tarea, usuario, contenido, archivos):
    contenido = sanitizar_html((contenido or "").strip())
    archivos = list(archivos or [])

    if not html_a_texto(contenido) and not archivos:
        raise CierreInvalido(
            "Agrega el texto del cierre o al menos un archivo."
        )

    if not puede_cerrar(tarea, usuario):
        raise CierreInvalido(
            "No puedes registrar el cierre en el estado actual de la solicitud."
        )

    validar_archivos(archivos)

    try:
        with transaction.atomic():
            cierre = CierreTarea.objects.create(
                tarea=tarea,
                contenido=contenido,
                autor=usuario,
                reapertura_numero=tarea.reaperturas_cliente,
            )
            guardar_archivos_cierre(cierre, archivos, usuario)

            detalle = "El equipo registró el cierre de la solicitud."
            if archivos:
                detalle += f" Archivos adjuntos: {len(archivos)}."

            registrar_log(
                tarea=tarea,
                usuario=usuario,
                tipo_evento=TareaLog.TipoEvento.CIERRE,
                detalle=detalle,
            )

            programar_confirmacion(tarea)
    except IntegrityError:
        raise CierreInvalido(
            "Esta solicitud ya tiene un cierre registrado para el ciclo actual."
        )

    return cierre
