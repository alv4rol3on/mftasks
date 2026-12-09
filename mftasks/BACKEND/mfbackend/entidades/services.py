from django.db import transaction
from django.utils import timezone

from .models import Campana, SubCampana


def _campos_eliminacion():
    return ["eliminado", "activo", "fecha_eliminacion", "eliminado_por"]


def eliminar_subcampana(subcampana, usuario=None):
    ahora = timezone.now()
    subcampana.eliminado = True
    subcampana.activo = False
    subcampana.fecha_eliminacion = ahora
    subcampana.eliminado_por = usuario
    subcampana.save(update_fields=_campos_eliminacion())
    return {"eliminados": 1, "detalle": "Subcampaña eliminada."}


def eliminar_campana(campana, usuario=None):
    ahora = timezone.now()
    with transaction.atomic():
        subcampanas = SubCampana.objects.filter(
            campana=campana,
            eliminado=False,
        ).update(
            eliminado=True,
            activo=False,
            fecha_eliminacion=ahora,
            eliminado_por=usuario,
        )
        campana.eliminado = True
        campana.activo = False
        campana.fecha_eliminacion = ahora
        campana.eliminado_por = usuario
        campana.save(update_fields=_campos_eliminacion())
    return {
        "eliminados": 1 + subcampanas,
        "subcampanas": subcampanas,
        "detalle": "Campaña y sus subcampañas fueron eliminadas.",
    }


def eliminar_entidad(entidad, usuario=None):
    ahora = timezone.now()
    with transaction.atomic():
        subcampanas = SubCampana.objects.filter(
            campana__entidad=entidad,
            eliminado=False,
        ).update(
            eliminado=True,
            activo=False,
            fecha_eliminacion=ahora,
            eliminado_por=usuario,
        )
        campanas = Campana.objects.filter(
            entidad=entidad,
            eliminado=False,
        ).update(
            eliminado=True,
            activo=False,
            fecha_eliminacion=ahora,
            eliminado_por=usuario,
        )
        entidad.eliminado = True
        entidad.activo = False
        entidad.fecha_eliminacion = ahora
        entidad.eliminado_por = usuario
        entidad.save(update_fields=_campos_eliminacion())
    return {
        "eliminados": 1 + campanas + subcampanas,
        "campanas": campanas,
        "subcampanas": subcampanas,
        "detalle": "Entidad, campañas y subcampañas fueron eliminadas.",
    }


