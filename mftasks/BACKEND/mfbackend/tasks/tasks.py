import logging
import os

import resend

from django.conf import settings
from django.template.loader import render_to_string

logger = logging.getLogger(__name__)


EVENTOS_EMAIL = {
    "SOLICITUD_CREADA": {
        "asunto": "Solicitud {codigo} registrada correctamente",
        "template": "emails/solicitud_creada.html",
    },
    "SOLICITUD_APROBADA": {
        "asunto": "Solicitud {codigo} aprobada",
        "template": "emails/solicitud_aprobada.html",
    },
    "SOLICITUD_RECHAZADA": {
        "asunto": "Solicitud {codigo} rechazada",
        "template": "emails/solicitud_rechazada.html",
    },
    "SOLICITUD_STANDBY": {
        "asunto": "Solicitud {codigo} en pausa",
        "template": "emails/solicitud_standby.html",
    },
    "SOLICITUD_REANUDADA": {
        "asunto": "Solicitud {codigo} reanudada",
        "template": "emails/solicitud_reanudada.html",
    },
    "SOLICITUD_FINALIZADA": {
        "asunto": "Solicitud {codigo} solucionada",
        "template": "emails/solicitud_finalizada.html",
    },
    "SOLICITUD_REABIERTA": {
        "asunto": "Solicitud {codigo} reabierta por el cliente",
        "template": "emails/solicitud_reabierta.html",
    },
    "SOLICITUD_CONFIRMADA": {
        "asunto": "Solicitud {codigo} confirmada por el cliente",
        "template": "emails/solicitud_confirmada.html",
    },
    "EQUIPO_NUEVA_SOLICITUD": {
        "asunto": "Nueva solicitud en tu equipo: {codigo}",
        "template": "emails/equipo_nueva_solicitud.html",
    },
    "EQUIPO_ALERTA_DIARIA": {
        "asunto": "Alerta diaria - {equipo_nombre}",
        "template": "emails/equipo_alerta_diaria.html",
        "texto": "emails/equipo_alerta_diaria.txt",
    },
    "SOLICITUD_PENDIENTE_APROBADORES": {
        "asunto": "Solicitud {codigo} pendiente de aprobación",
        "template": "emails/solicitud_pendiente_nivel.html",
    },
    "SOLICITUD_PENDIENTE_LIDER": {
        "asunto": "Solicitud {codigo} pendiente de tu revisión",
        "template": "emails/equipo_pendiente_revision.html",
    },
}


def obtener_configuracion_correo():
    """Credenciales de Resend: primero DB (admin), luego entorno."""
    from .models import ConfiguracionCorreo

    try:
        config = ConfiguracionCorreo.objects.filter(pk=1).first()
    except Exception:
        config = None

    api_key = (
        getattr(config, "resend_api_key", "")
        or os.environ.get("RESEND_API_KEY")
        or (settings.ANYMAIL or {}).get("RESEND_API_KEY")
        or ""
    ).strip()
    from_email = (
        getattr(config, "from_email", "")
        or os.environ.get("DEFAULT_FROM_EMAIL")
        or getattr(settings, "DEFAULT_FROM_EMAIL", "")
        or ""
    ).strip()
    return {"api_key": api_key, "from_email": from_email}


def enviar_correo_prueba(destinatario):
    config = obtener_configuracion_correo()
    if not config["api_key"]:
        raise ValueError("La API Key de Resend no está configurada.")
    if not config["from_email"]:
        raise ValueError("El correo remitente no está configurado.")
    destinatario = (destinatario or "").strip()
    if not destinatario:
        raise ValueError("Debe indicar un destinatario de prueba.")

    resend.api_key = config["api_key"]
    try:
        resend.Emails.send({
            "from": config["from_email"],
            "to": [destinatario],
            "subject": "Prueba de configuración de correo - MF Tasks",
            "html": (
                "<p>Este es un correo de prueba enviado desde la configuración "
                "de correo de MF Tasks.</p>"
            ),
            "text": (
                "Este es un correo de prueba enviado desde la configuración "
                "de correo de MF Tasks."
            ),
        })
    except Exception as exc:
        logger.exception("Error al enviar correo de prueba")
        raise RuntimeError(f"Resend rechazó el envío: {exc}") from exc

    return {"enviado": True, "destinatario": destinatario}


def enviar_notificacion_email(evento, destinatarios, contexto):
    """
    Envía una notificación por correo de forma síncrona.

    evento:
        Clave de EVENTOS_EMAIL.

    destinatarios:
        Lista de direcciones de correo.

    contexto:
        Diccionario con la información usada por la plantilla.
    """

    configuracion = EVENTOS_EMAIL.get(evento)

    if configuracion is None:
        raise ValueError(
            f"Evento de correo no reconocido: {evento}"
        )

    destinatarios_validos = [
        correo.strip()
        for correo in destinatarios
        if correo and correo.strip()
    ]

    if not destinatarios_validos:
        logger.warning(
            "La notificación %s no tiene destinatarios.",
            evento,
        )

        return {
            "enviado": False,
            "motivo": "SIN_DESTINATARIOS",
            "evento": evento,
        }

    asunto = configuracion["asunto"].format(**contexto)

    contenido_html = render_to_string(
        configuracion["template"],
        contexto,
    )

    contenido_texto = render_to_string(
        configuracion.get("texto", "emails/notificacion_base.txt"),
        contexto,
    )

    config_correo = obtener_configuracion_correo()
    api_key = config_correo["api_key"]
    from_email = config_correo["from_email"]

    if not api_key:
        logger.warning(
            "RESEND_API_KEY no configurada; notificación %s omitida.",
            evento,
        )

        return {
            "enviado": False,
            "motivo": "SIN_CONFIGURACION",
            "evento": evento,
        }

    resend.api_key = api_key

    try:
        resend.Emails.send({
            "from": from_email,
            "to": destinatarios_validos,
            "subject": asunto,
            "html": contenido_html,
            "text": contenido_texto,
        })

    except Exception:
        logger.exception("Error al enviar la notificación %s", evento)

        return {
            "enviado": False,
            "motivo": "ERROR_ENVIO",
            "evento": evento,
        }

    logger.info(
        "Notificación enviada. evento=%s destinatarios=%s",
        evento,
        len(destinatarios_validos),
    )

    return {
        "enviado": True,
        "procesados": 1,
        "evento": evento,
        "destinatarios": destinatarios_validos,
    }
