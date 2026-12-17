from rest_framework.permissions import BasePermission, IsAuthenticated

from .jerarquia import puede_ser_lider as _puede_ser_lider
from usuarios.models import Equipo, EquipoMiembro


class IsAuthenticatedActivo(IsAuthenticated):

    def has_permission(self, request, view):

        if not super().has_permission(request, view):
            return False

        return request.user.is_active


class EsAdministrador(BasePermission):

    def has_permission(self, request, view):
        return es_administrador(request.user)


def es_administrador(user):
    """True si el usuario es ADMINISTRADOR (tipo_usuario).

    Se acepta también el nivel de sistema heredado "Administrador".
    """
    if not user or not user.is_authenticated:
        return False
    from .models import TipoUsuario

    if getattr(user, "tipo_usuario", None) == TipoUsuario.ADMINISTRADOR:
        return True
    return user.niveles.filter(nivel__es_sistema=True).exists()


def puede_crear_solicitudes(user):
    """True si el nivel efectivo permite crear solicitudes y ver 'Mis solicitudes'.

    Los administradores no crean solicitudes: gestionan las existentes.
    """
    if not user or not user.is_authenticated:
        return False

    if not user.is_active:
        return False

    if es_administrador(user):
        return False

    from .jerarquia import nivel_efectivo

    nivel = nivel_efectivo(user)

    return bool(
        nivel
        and not nivel.es_sistema
        and nivel.activo
        and nivel.puede_crear_solicitudes
    )

def es_equipo_propio(user, equipo):
    """True si el usuario lidera o pertenece activamente al equipo."""
    if not user or not user.is_authenticated or equipo is None:
        return False
    if equipo.lider_id == user.id:
        return True
    return EquipoMiembro.objects.filter(
        equipo=equipo,
        usuario=user,
        estado=EquipoMiembro.EstadoMiembro.ACTIVO,
    ).exists()


def es_lider_del_equipo(user, equipo):
    """True si el usuario es líder de ESE equipo (FK o miembro LIDER activo)."""
    if not user or not user.is_authenticated or equipo is None:
        return False
    if equipo.lider_id == user.id:
        return True
    return EquipoMiembro.objects.filter(
        equipo=equipo,
        usuario=user,
        rol_en_equipo=EquipoMiembro.RolEnEquipo.LIDER,
        estado=EquipoMiembro.EstadoMiembro.ACTIVO,
    ).exists()


def es_lider_miembro(user, equipo):
    if not user or not user.is_authenticated or equipo is None:
        return False

    if equipo.lider_id == user.id:
        return True

    return EquipoMiembro.objects.filter(
        equipo=equipo,
        usuario=user,
        rol_en_equipo=EquipoMiembro.RolEnEquipo.LIDER,
        estado=EquipoMiembro.EstadoMiembro.ACTIVO,
    ).exists()


def puede_gestionar_miembros(user, equipo):
    """Solo líder (FK) y administrador pueden administrar roles/estados."""
    if es_administrador(user):
        return True
    if es_lider_miembro(user, equipo):
        return True
    return False


def puede_ser_lider(user):
    """True si el usuario puede liderar un equipo (nivel elegible)."""
    return _puede_ser_lider(user)


def ids_equipos_visibles(user):
    """IDs de equipos visibles para el usuario.

    - Admin: todos los equipos.
    - Resto: solo los equipos donde es líder o miembro activo.
    """
    if not user or not user.is_authenticated:
        return set()
    if es_administrador(user):
        return set(Equipo.objects.values_list("id", flat=True))

    propios = set(
        Equipo.objects.filter(lider=user).values_list("id", flat=True)
    )
    propios |= set(
        EquipoMiembro.objects.filter(
            usuario=user,
            estado=EquipoMiembro.EstadoMiembro.ACTIVO,
        ).values_list("equipo_id", flat=True)
    )
    return propios


def es_aprobador_del_equipo(user, equipo):
    """True si el nivel efectivo del usuario es un superior del nivel del equipo."""
    if not user or not user.is_authenticated or equipo is None:
        return False
    if es_administrador(user):
        return True

    from .jerarquia import cadena_aprobacion, nivel_efectivo

    nivel_usuario = nivel_efectivo(user)
    if nivel_usuario is None:
        return False

    nivel_equipo = getattr(equipo, "nivel", None)
    if nivel_equipo is None:
        return False

    return nivel_usuario.pk in {
        nivel.pk for nivel in cadena_aprobacion(nivel_equipo) if nivel.activo
    }


def ids_equipos_aprobables(user):
    """IDs de equipos cuyas solicitudes el usuario puede aprobar por jerarquía."""
    if not user or not user.is_authenticated:
        return set()
    if es_administrador(user):
        return set(Equipo.objects.values_list("id", flat=True))

    from .jerarquia import nivel_efectivo, niveles_subordinados

    nivel = nivel_efectivo(user)
    if nivel is None:
        return set()

    ids_niveles = {n.pk for n in niveles_subordinados(nivel) if n.activo}
    if not ids_niveles:
        return set()

    return set(
        Equipo.objects
        .filter(nivel_id__in=ids_niveles)
        .values_list("id", flat=True)
    )


def es_aprobador_organizacional(user):
    """True si el usuario puede aprobar solicitudes según la jerarquía."""
    if not user or not user.is_authenticated:
        return False
    if es_administrador(user):
        return False

    from .jerarquia import cadena_aprobacion, nivel_efectivo

    nivel = nivel_efectivo(user)
    if nivel is None:
        return False

    if not user.permisos_campana.exists():
        return False

    for equipo in Equipo.objects.filter(activo=True).select_related("nivel"):
        if equipo.nivel is None:
            continue
        if nivel.pk in {n.pk for n in cadena_aprobacion(equipo.nivel)}:
            return True

    return False

def ids_usuarios_niveles_subordinados(user):
    from django.contrib.auth import get_user_model
    from .jerarquia import nivel_efectivo, niveles_subordinados

    nivel = nivel_efectivo(user)

    if nivel is None:
        return set()

    ids_niveles = {
        n.pk
        for n in niveles_subordinados(nivel)
        if n.activo and not n.es_sistema
    }

    if not ids_niveles:
        return set()

    User = get_user_model()

    candidatos = (
        User.objects
        .filter(niveles__nivel_id__in=ids_niveles)
        .distinct()
        .prefetch_related("niveles__nivel")
    )

    return {
        candidato.pk
        for candidato in candidatos
        if (
            (nivel_candidato := nivel_efectivo(candidato)) is not None
            and nivel_candidato.pk in ids_niveles
        )
    }

def ids_subcampanas_permitidas(user):
    """IDs de subcampañas activas a las que el usuario tiene permiso.

    Considera permisos otorgados a nivel de subcampaña puntual o de campaña
    completa. Los catálogos eliminados o inactivos no se incluyen.
    """
    if not user or not user.is_authenticated or not user.is_active:
        return set()

    from entidades.models import PermisoCampana, SubCampana

    permisos = PermisoCampana.objects.filter(usuario=user)
    ids_subcampanas = set(
        permisos.filter(subcampana__isnull=False).values_list(
            "subcampana_id", flat=True
        )
    )
    ids_campanas = set(
        permisos.filter(campana__isnull=False).values_list(
            "campana_id", flat=True
        )
    )
    if ids_campanas:
        ids_subcampanas |= set(
            SubCampana.objects.filter(
                campana_id__in=ids_campanas,
            ).values_list("id", flat=True)
        )

    if not ids_subcampanas:
        return set()

    return set(
        SubCampana.objects.filter(
            id__in=ids_subcampanas,
            activo=True,
            eliminado=False,
            campana__activo=True,
            campana__eliminado=False,
            campana__entidad__activo=True,
            campana__entidad__eliminado=False,
        ).values_list("id", flat=True)
    )


def puede_ver_solicitudes_como_superior(user):
    """True si el nivel efectivo permite consultar solicitudes inferiores."""
    if not user or not user.is_authenticated or not user.is_active:
        return False

    if es_administrador(user):
        return False

    from .jerarquia import nivel_efectivo

    nivel = nivel_efectivo(user)

    return bool(
        nivel
        and nivel.activo
        and not nivel.es_sistema
        and nivel.ver_solicitudes_como_superior
    )

