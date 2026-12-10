from django.db import transaction
from django.utils import timezone

from .models import Campana, PermisoCampana, SubCampana


def _niveles_superiores_aprobadores(nivel):
    """Niveles ancestros del nivel dado que pueden aprobar como superior."""
    from usuarios.jerarquia import cadena_aprobacion

    return [
        n
        for n in cadena_aprobacion(nivel)
        if n.activo and n.puede_aprobar_superior
    ]


def usuarios_aprobadores_superiores(usuario):
    """Usuarios activos que pueden aprobar solicitudes del usuario dado.

    Deben tener un nivel efectivo que sea ancestro de la cadena de superiores
    del nivel del usuario y con `puede_aprobar_superior` activo.
    """
    from usuarios.jerarquia import nivel_efectivo
    from usuarios.models import User

    if usuario is None:
        return []

    nivel = nivel_efectivo(usuario)
    if nivel is None:
        return []

    ids_niveles = {n.pk for n in _niveles_superiores_aprobadores(nivel)}
    if not ids_niveles:
        return []

    candidatos = (
        User.objects
        .filter(is_active=True, niveles__nivel_id__in=ids_niveles)
        .distinct()
    )

    resultado = []
    for candidato in candidatos:
        nivel_candidato = nivel_efectivo(candidato)
        if nivel_candidato is not None and nivel_candidato.pk in ids_niveles:
            resultado.append(candidato)

    return resultado


def subcampanas_otorgables(usuario):
    """Subcampañas que se le pueden otorgar al usuario según su jerarquía.

    - Administrador, sin nivel, nivel de sistema o con autoaprobación: sin
      restricción (`permitidas = None`).
    - Resto: solo subcampañas para las que exista un aprobador superior con
      `puede_aprobar_superior` y permiso exacto a esa subcampaña.
    """
    from usuarios.jerarquia import nivel_efectivo
    from usuarios.permissions import es_administrador

    nivel = nivel_efectivo(usuario) if usuario is not None else None

    base = {
        "auto_aprobar": bool(nivel.auto_aprobar) if nivel else False,
        "nivel": nivel.pk if nivel else None,
        "nivel_nombre": nivel.nombre if nivel else None,
    }

    sin_restriccion = (
        usuario is None
        or es_administrador(usuario)
        or nivel is None
        or nivel.es_sistema
        or nivel.auto_aprobar
    )
    if sin_restriccion:
        return {**base, "restringido": False, "permitidas": None}

    ids_aprobadores = {
        u.pk for u in usuarios_aprobadores_superiores(usuario)
    }
    if not ids_aprobadores:
        permitidas = []
    else:
        permitidas = list(
            PermisoCampana.objects
            .filter(
                usuario_id__in=ids_aprobadores,
                subcampana__isnull=False,
            )
            .values_list("subcampana_id", flat=True)
            .distinct()
        )

    return {**base, "restringido": True, "permitidas": permitidas}


def puede_otorgar_permiso_subcampana(usuario, subcampana):
    """True si se puede otorgar a `usuario` el permiso de `subcampana`."""
    if subcampana is None:
        return True

    info = subcampanas_otorgables(usuario)
    if not info["restringido"]:
        return True

    return subcampana.pk in set(info["permitidas"] or [])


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


