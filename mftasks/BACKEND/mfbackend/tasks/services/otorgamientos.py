from django.db import IntegrityError, transaction
from django.utils import timezone

from usuarios.disponibilidad import esta_disponible, excluir_no_disponibles
from usuarios.models import EquipoMiembro, User

from ..models import SolicitudOtorgamiento, Subtarea, Tarea
from ..permissions import es_asignador_del_equipo, es_parte_del_equipo
from .notificaciones import notificar_subtarea, notificar_tarea


class OtorgamientoInvalido(Exception):
    pass


def _miembros_elegibles_ids(equipo):
    miembros_qs = excluir_no_disponibles(
        equipo.miembros.filter(
            estado=EquipoMiembro.EstadoMiembro.ACTIVO,
            usuario__is_active=True,
        ),
        prefix="usuario",
    )
    ids = set(miembros_qs.values_list("usuario_id", flat=True))
    if equipo.lider_id and esta_disponible(equipo.lider):
        ids.add(equipo.lider_id)
    return ids


def puede_resolver_otorgamiento(user, solicitud):
    if not user or not getattr(user, "is_authenticated", False) or solicitud is None:
        return False
    if solicitud.estado != SolicitudOtorgamiento.Estado.PENDIENTE:
        return False
    tarea = solicitud.tarea
    equipo = tarea.equipo
    if es_asignador_del_equipo(user, equipo):
        return True
    if solicitud.destinatario_id and solicitud.destinatario_id == user.id:
        return bool(getattr(user, "is_active", True) and es_parte_del_equipo(user, equipo))
    return False


def puede_solicitar_otorgamiento(user, tarea, subtarea):
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if tarea is None or subtarea is None or not tarea.activo or not subtarea.activo:
        return False
    if tarea.estado not in (Tarea.Estado.EN_DESARROLLO, Tarea.Estado.STAND_BY):
        return False
    if subtarea.estado == Subtarea.Estado.SOLUCIONADO:
        return False
    if not getattr(user, "is_active", True):
        return False
    if not es_parte_del_equipo(user, tarea.equipo):
        return False
    return not SolicitudOtorgamiento.objects.filter(
        subtarea=subtarea,
        estado=SolicitudOtorgamiento.Estado.PENDIENTE,
    ).exists()


def _validar_contexto_otorgamiento(tarea, subtarea):
    if not tarea.activo:
        raise OtorgamientoInvalido("La solicitud está inactiva.")
    if tarea.estado not in (Tarea.Estado.EN_DESARROLLO, Tarea.Estado.STAND_BY):
        raise OtorgamientoInvalido(
            "Solo se pueden otorgar subtareas de solicitudes en desarrollo o en pausa."
        )
    if not subtarea.activo:
        raise OtorgamientoInvalido("La subtarea está inactivada.")
    if subtarea.estado == Subtarea.Estado.SOLUCIONADO:
        raise OtorgamientoInvalido("No se puede otorgar una subtarea solucionada.")


def crear_solicitud_otorgamiento(
    tarea,
    subtarea,
    usuario,
    motivo,
    destinatario_id=None,
):
    motivo = (motivo or "").strip()
    if not motivo:
        raise OtorgamientoInvalido("El motivo del otorgamiento es obligatorio.")
    if not usuario or not getattr(usuario, "is_active", True):
        raise OtorgamientoInvalido("El usuario no está activo.")
    if subtarea.tarea_id != tarea.id:
        raise OtorgamientoInvalido("La subtarea no pertenece a la solicitud.")
    if not es_parte_del_equipo(usuario, tarea.equipo):
        raise OtorgamientoInvalido(
            "Solo un miembro activo del equipo puede solicitar el otorgamiento."
        )

    destinatario = None
    if destinatario_id not in (None, "", "cualquiera", "CUALQUIERA"):
        try:
            destinatario_id = int(destinatario_id)
        except (TypeError, ValueError):
            raise OtorgamientoInvalido("El destinatario indicado no es válido.")
        elegibles = _miembros_elegibles_ids(tarea.equipo)
        if destinatario_id not in elegibles:
            raise OtorgamientoInvalido(
                "El destinatario debe ser un miembro activo y disponible del equipo."
            )
        destinatario = User.objects.filter(
            id=destinatario_id,
            is_active=True,
        ).first()
        if destinatario is None:
            raise OtorgamientoInvalido("El destinatario indicado no es válido.")
        asignados_actuales = set(subtarea.asignados.values_list("id", flat=True))
        if asignados_actuales == {destinatario.id}:
            raise OtorgamientoInvalido(
                "El destinatario ya es el único asignado de la subtarea."
            )

    with transaction.atomic():
        actual_tarea = Tarea.objects.select_for_update().get(pk=tarea.pk)
        actual_subtarea = Subtarea.objects.select_for_update().get(pk=subtarea.pk)
        _validar_contexto_otorgamiento(actual_tarea, actual_subtarea)

        if SolicitudOtorgamiento.objects.filter(
            subtarea=actual_subtarea,
            estado=SolicitudOtorgamiento.Estado.PENDIENTE,
        ).exists():
            raise OtorgamientoInvalido(
                "La subtarea ya tiene una solicitud de otorgamiento pendiente."
            )

        try:
            solicitud = SolicitudOtorgamiento.objects.create(
                tarea=actual_tarea,
                subtarea=actual_subtarea,
                solicitante=usuario,
                destinatario=destinatario,
                motivo=motivo,
            )
        except IntegrityError:
            raise OtorgamientoInvalido(
                "La subtarea ya tiene una solicitud de otorgamiento pendiente."
            )

    transaction.on_commit(lambda: notificar_tarea(actual_tarea))
    transaction.on_commit(
        lambda: notificar_subtarea(actual_tarea, actual_subtarea)
    )
    return solicitud


def resolver_otorgamiento(
    solicitud,
    usuario,
    aceptar,
    usuario_asignado_id=None,
    motivo_aceptacion="",
    motivo_rechazo="",
):
    motivo_aceptacion = (motivo_aceptacion or "").strip()
    motivo_rechazo = (motivo_rechazo or "").strip()
    if aceptar and not motivo_aceptacion:
        raise OtorgamientoInvalido(
            "El motivo de aceptación del otorgamiento es obligatorio."
        )
    if not aceptar and not motivo_rechazo:
        raise OtorgamientoInvalido(
            "El motivo de rechazo del otorgamiento es obligatorio."
        )

    with transaction.atomic():
        actual = (
            SolicitudOtorgamiento.objects.select_for_update()
            .select_related("tarea", "subtarea", "destinatario")
            .get(pk=solicitud.pk)
        )
        if actual.estado != SolicitudOtorgamiento.Estado.PENDIENTE:
            raise OtorgamientoInvalido("La solicitud de otorgamiento ya fue resuelta.")
        if not puede_resolver_otorgamiento(usuario, actual):
            raise OtorgamientoInvalido(
                "No puedes resolver esta solicitud de otorgamiento."
            )

        tarea = Tarea.objects.select_for_update().get(pk=actual.tarea_id)
        subtarea = Subtarea.objects.select_for_update().get(pk=actual.subtarea_id)
        _validar_contexto_otorgamiento(tarea, subtarea)

        ahora = timezone.localtime(timezone.now())
        actual.fecha_resolucion = ahora
        actual.resuelto_por = usuario

        if not aceptar:
            actual.estado = SolicitudOtorgamiento.Estado.RECHAZADA
            actual.motivo_rechazo = motivo_rechazo
            actual.save(
                update_fields=[
                    "estado",
                    "fecha_resolucion",
                    "resuelto_por",
                    "motivo_rechazo",
                ]
            )
        else:
            usuario_final = actual.destinatario
            if usuario_final is None:
                if usuario_asignado_id in (None, ""):
                    raise OtorgamientoInvalido(
                        "Debe seleccionar el miembro que recibirá la subtarea."
                    )
                try:
                    usuario_asignado_id = int(usuario_asignado_id)
                except (TypeError, ValueError):
                    raise OtorgamientoInvalido(
                        "El miembro seleccionado no es válido."
                    )
                if usuario_asignado_id not in _miembros_elegibles_ids(tarea.equipo):
                    raise OtorgamientoInvalido(
                        "El miembro seleccionado debe estar activo y disponible en el equipo."
                    )
                usuario_final = User.objects.filter(
                    id=usuario_asignado_id,
                    is_active=True,
                ).first()
                if usuario_final is None:
                    raise OtorgamientoInvalido(
                        "El miembro seleccionado no es válido."
                    )
            else:
                if usuario_final.id not in _miembros_elegibles_ids(tarea.equipo):
                    raise OtorgamientoInvalido(
                        "El destinatario ya no está activo o disponible en el equipo."
                    )

            anteriores = list(subtarea.asignados.all().order_by("id"))
            if {u.id for u in anteriores} == {usuario_final.id}:
                raise OtorgamientoInvalido(
                    "El destinatario ya es el único asignado de la subtarea."
                )

            subtarea.asignados.set([usuario_final.id])
            actual.estado = SolicitudOtorgamiento.Estado.ACEPTADA
            actual.asignado_final = usuario_final
            actual.motivo_aceptacion = motivo_aceptacion
            actual.motivo_rechazo = ""
            actual.save(
                update_fields=[
                    "estado",
                    "fecha_resolucion",
                    "resuelto_por",
                    "asignado_final",
                    "motivo_aceptacion",
                    "motivo_rechazo",
                ]
            )

    transaction.on_commit(lambda: notificar_tarea(tarea))
    transaction.on_commit(lambda: notificar_subtarea(tarea, subtarea))
    return actual


def cancelar_otorgamientos_pendientes(tarea=None, subtarea=None, motivo=""):
    qs = SolicitudOtorgamiento.objects.filter(
        estado=SolicitudOtorgamiento.Estado.PENDIENTE
    )
    if subtarea is not None:
        qs = qs.filter(subtarea=subtarea)
    elif tarea is not None:
        qs = qs.filter(tarea=tarea)
    else:
        return 0
    actualizadas = qs.update(
        estado=SolicitudOtorgamiento.Estado.CANCELADA,
        fecha_resolucion=timezone.localtime(timezone.now()),
        motivo_rechazo=(motivo or "").strip(),
    )
    if actualizadas:
        if subtarea is not None:
            tarea = subtarea.tarea
        if tarea is not None:
            transaction.on_commit(lambda: notificar_tarea(tarea))
            if subtarea is not None:
                transaction.on_commit(
                    lambda: notificar_subtarea(tarea, subtarea)
                )
    return actualizadas
