from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from ..models import ConfiguracionAprobacion, Subtarea, Tarea, TareaLog
from .logs import registrar_log
from .notificaciones import notificar_tarea
from .otorgamientos import cancelar_otorgamientos_pendientes
from .tiempo_laboral import (
    calcular_tiempo_laboral,
    sumar_dias_habiles,
    sumar_tiempo_laboral,
)


class ConfirmacionInvalida(Exception):
    pass


def _ahora():
    return timezone.localtime(timezone.now())


def horas_confirmacion_de(tarea: Tarea) -> int:
    """Horas de confirmación congeladas al crear la solicitud.

    Si la solicitud no tiene snapshot (datos previos a la migración), se usa
    la configuración global como respaldo.
    """
    valor = getattr(tarea, "horas_confirmacion_snapshot", None)
    if valor is None:
        return ConfiguracionAprobacion.obtener().horas_confirmacion
    return valor


def max_reaperturas_cliente(tarea: Tarea | None = None) -> int:
    """Límite de reaperturas congelado en la solicitud.

    Sin snapshot se usa la configuración global como respaldo.
    """
    valor = (
        getattr(tarea, "reaperturas_permitidas_snapshot", None)
        if tarea is not None
        else None
    )
    if valor is None:
        return ConfiguracionAprobacion.obtener().reaperturas_permitidas
    return valor


def programar_confirmacion(tarea: Tarea) -> Tarea:
    """
    Marca el trabajo como terminado y decide el estado final.

    - Si el plazo configurado es 0, la solicitud pasa directo a Solucionado.
    - Si es mayor a 0, pasa a En revisión final y espera la confirmación del
      cliente durante ese plazo en horas laborales.
    """
    ahora = _ahora()
    horas = horas_confirmacion_de(tarea)

    if not tarea.fecha_solucion:
        tarea.fecha_solucion = ahora

    if horas == 0:
        tarea.estado = Tarea.Estado.SOLUCIONADO
        tarea.confirmacion_cliente = Tarea.ConfirmacionCliente.CONFIRMADA
        tarea.fecha_confirmacion_cliente = ahora
        tarea.fecha_limite_confirmacion = None
    else:
        tarea.estado = Tarea.Estado.EN_REVISION_FINAL
        tarea.confirmacion_cliente = Tarea.ConfirmacionCliente.PENDIENTE
        tarea.fecha_limite_confirmacion = sumar_tiempo_laboral(
            tarea.fecha_solucion,
            timedelta(hours=horas),
        )
        tarea.fecha_confirmacion_cliente = None

    tarea.save(
        update_fields=[
            "estado",
            "fecha_solucion",
            "confirmacion_cliente",
            "fecha_limite_confirmacion",
            "fecha_confirmacion_cliente",
        ]
    )
    cancelar_otorgamientos_pendientes(
        tarea=tarea,
        motivo="La solicitud pasó a revisión final.",
    )

    transaction.on_commit(lambda: notificar_tarea(tarea))

    return tarea

def puede_confirmar_solucion(tarea: Tarea, usuario) -> bool:
    if tarea is None or usuario is None or not getattr(usuario, "is_authenticated", False):
        return False
    if tarea.solicitante_id != usuario.id:
        return False
    if tarea.estado != Tarea.Estado.EN_REVISION_FINAL:
        return False
    if tarea.confirmacion_cliente != Tarea.ConfirmacionCliente.PENDIENTE:
        return False
    return bool(
        tarea.fecha_limite_confirmacion
        and timezone.now() <= tarea.fecha_limite_confirmacion
    )


def puede_reabrir_solucion(tarea: Tarea, usuario) -> bool:
    if not puede_confirmar_solucion(tarea, usuario):
        return False
    return tarea.reaperturas_cliente < max_reaperturas_cliente(tarea)


def confirmar_solucion(tarea: Tarea, usuario) -> Tarea:
    with transaction.atomic():
        actual = Tarea.objects.select_for_update().get(pk=tarea.pk)
        if not puede_confirmar_solucion(actual, usuario):
            raise ConfirmacionInvalida(
                "La solicitud no está pendiente de confirmación o el plazo venció."
            )

        estado_anterior = actual.estado
        actual.confirmacion_cliente = Tarea.ConfirmacionCliente.CONFIRMADA
        actual.fecha_confirmacion_cliente = _ahora()
        actual.estado = Tarea.Estado.SOLUCIONADO
        actual.save(
            update_fields=[
                "estado",
                "confirmacion_cliente",
                "fecha_confirmacion_cliente",
            ]
        )

        registrar_log(
            tarea=actual,
            usuario=usuario,
            tipo_evento=TareaLog.TipoEvento.CONFIRMACION_CLIENTE,
            estado_anterior=estado_anterior,
            estado_nuevo=actual.estado,
            detalle="El cliente confirmó que la solución fue satisfactoria.",
        )

    transaction.on_commit(lambda: notificar_tarea(actual))
    return actual


def reabrir_tarea(tarea: Tarea, usuario, motivo: str) -> Tarea:
    """Registra la solicitud de reapertura del cliente (pendiente de aprobación)."""
    motivo = (motivo or "").strip()

    if not motivo:
        raise ConfirmacionInvalida("El motivo de reapertura es obligatorio.")

    with transaction.atomic():
        actual = Tarea.objects.select_for_update().get(pk=tarea.pk)

        if not puede_reabrir_solucion(actual, usuario):
            if actual.reaperturas_cliente >= max_reaperturas_cliente(actual):
                raise ConfirmacionInvalida(
                    "La solicitud alcanzó el máximo de reaperturas permitidas."
                )
            raise ConfirmacionInvalida(
                "La solicitud no está pendiente de confirmación o el plazo venció."
            )

        estado_anterior = actual.estado
        ahora = _ahora()

        actual.estado = Tarea.Estado.REAPERTURA_PENDIENTE
        actual.motivo_reapertura = motivo
        actual.motivo_rechazo_reapertura = ""
        actual.fecha_solicitud_reapertura = ahora
        actual.save(
            update_fields=[
                "estado",
                "motivo_reapertura",
                "motivo_rechazo_reapertura",
                "fecha_solicitud_reapertura",
            ]
        )

        registrar_log(
            tarea=actual,
            usuario=usuario,
            tipo_evento=TareaLog.TipoEvento.SOLICITUD_REAPERTURA,
            estado_anterior=estado_anterior,
            estado_nuevo=actual.estado,
            detalle=(
                f"El cliente solicitó reabrir la solicitud. Motivo: {motivo}. "
                "Queda pendiente de aprobación del equipo."
            ),
        )

    transaction.on_commit(lambda: notificar_tarea(actual))
    return actual


def _miembros_asignables(equipo):
    from usuarios.models import EquipoMiembro

    ids = set(
        equipo.miembros.filter(
            estado=EquipoMiembro.EstadoMiembro.ACTIVO,
            usuario__is_active=True,
        ).values_list("usuario_id", flat=True)
    )
    if equipo.lider_id:
        ids.add(equipo.lider_id)
    return ids


def aprobar_reapertura(
    tarea: Tarea,
    usuario,
    plazo_dias,
    subtareas_nuevas=None,
    subtareas_reactivar=None,
    fecha_entrega_aproximada=None,
) -> Tarea:
    try:
        plazo_dias = int(plazo_dias)
    except (TypeError, ValueError):
        raise ConfirmacionInvalida("El plazo en días es obligatorio.")

    if plazo_dias < 1:
        raise ConfirmacionInvalida("El plazo debe ser de al menos 1 día.")

    if fecha_entrega_aproximada is not None and timezone.is_naive(
        fecha_entrega_aproximada
    ):
        fecha_entrega_aproximada = timezone.make_aware(
            fecha_entrega_aproximada,
            timezone.get_current_timezone(),
        )

    subtareas_nuevas = subtareas_nuevas or []
    ids_reactivar = []
    for valor in subtareas_reactivar or []:
        try:
            ids_reactivar.append(int(valor))
        except (TypeError, ValueError):
            raise ConfirmacionInvalida("Subtarea a reactivar inválida.")

    with transaction.atomic():
        actual = Tarea.objects.select_for_update().get(pk=tarea.pk)

        if actual.estado != Tarea.Estado.REAPERTURA_PENDIENTE:
            raise ConfirmacionInvalida(
                "La solicitud no tiene una reapertura pendiente."
            )

        if actual.reaperturas_cliente >= max_reaperturas_cliente(actual):
            raise ConfirmacionInvalida(
                "La solicitud alcanzó el máximo de reaperturas permitidas."
            )

        equipo = actual.equipo
        miembros_ids = _miembros_asignables(equipo)
        creadas = []

        for item in subtareas_nuevas:
            descripcion = (item.get("descripcion") or "").strip()
            asignados_raw = item.get("asignados")
            if asignados_raw is None:
                asignado_unico = item.get("asignado")
                asignados_raw = [asignado_unico] if asignado_unico else []
            if not isinstance(asignados_raw, (list, tuple)):
                asignados_raw = [asignados_raw]
            peso = item.get("peso") or 1

            asignados_ids = []
            for valor in asignados_raw:
                if valor in (None, ""):
                    continue
                try:
                    uid = int(valor)
                except (TypeError, ValueError):
                    raise ConfirmacionInvalida("Datos de subtarea inválidos.")
                if uid not in asignados_ids:
                    asignados_ids.append(uid)

            if not descripcion or not asignados_ids:
                continue

            try:
                peso = max(1, int(peso))
            except (TypeError, ValueError):
                raise ConfirmacionInvalida("Datos de subtarea inválidos.")

            for asignado_id in asignados_ids:
                if asignado_id not in miembros_ids:
                    raise ConfirmacionInvalida(
                        "El usuario asignado no pertenece al equipo."
                    )

            subtarea = Subtarea.objects.create(
                tarea=actual,
                descripcion=descripcion,
                peso=peso,
            )
            subtarea.asignados.set(asignados_ids)
            creadas.append(subtarea)

        reactivadas = []
        if ids_reactivar:
            anteriores = Subtarea.objects.select_for_update().filter(
                tarea=actual,
                id__in=ids_reactivar,
            )
            ahora_reactivacion = _ahora()
            for subtarea in anteriores:
                estado_anterior_sub = subtarea.estado
                subtarea.activo = True
                subtarea.fecha_inactivacion = None
                subtarea.inactivada_por = None
                subtarea.estado = Subtarea.Estado.EN_DESARROLLO
                subtarea.fecha_inicio = ahora_reactivacion
                subtarea.fecha_fin = None
                subtarea.motivo_standby = ""
                subtarea.fecha_standby = None
                subtarea.fecha_fin_standby = None
                subtarea.standby_por = None
                subtarea.save(
                    update_fields=[
                        "activo",
                        "fecha_inactivacion",
                        "inactivada_por",
                        "estado",
                        "fecha_inicio",
                        "fecha_fin",
                        "motivo_standby",
                        "fecha_standby",
                        "fecha_fin_standby",
                        "standby_por",
                    ]
                )
                registrar_log(
                    tarea=actual,
                    subtarea=subtarea,
                    usuario=usuario,
                    tipo_evento=TareaLog.TipoEvento.INICIO,
                    estado_anterior=estado_anterior_sub,
                    estado_nuevo=subtarea.estado,
                    detalle="Subtarea reactivada por reapertura de la solicitud.",
                )
                reactivadas.append(subtarea)

        if not creadas and not reactivadas:
            raise ConfirmacionInvalida(
                "Debes agregar una subtarea nueva o reactivar una anterior."
            )

        estado_anterior = actual.estado
        ahora = _ahora()

        entrega_anterior = actual.fecha_entrega_aproximada
        nueva_entrega = (
            fecha_entrega_aproximada
            if fecha_entrega_aproximada is not None
            else sumar_dias_habiles(ahora, plazo_dias)
        )

        if actual.fecha_entrega_base is None:
            actual.fecha_entrega_base = entrega_anterior or nueva_entrega

        extension = timedelta(0)
        if entrega_anterior is not None and nueva_entrega is not None:
            referencia = max(entrega_anterior, ahora)
            if nueva_entrega > referencia:
                extension = calcular_tiempo_laboral(referencia, nueva_entrega)
        actual.extension_reapertura_segundos = int(
            getattr(actual, "extension_reapertura_segundos", 0) or 0
        ) + int(extension.total_seconds())

        actual.estado = Tarea.Estado.EN_DESARROLLO
        actual.fecha_solucion = None
        actual.activo = True
        actual.confirmacion_cliente = Tarea.ConfirmacionCliente.REABIERTA
        actual.fecha_confirmacion_cliente = None
        actual.fecha_limite_confirmacion = None
        actual.reaperturas_cliente += 1
        actual.fecha_ultima_reapertura = ahora
        actual.plazo_reapertura_dias = plazo_dias
        actual.motivo_rechazo_reapertura = ""
        actual.fecha_entrega_aproximada = nueva_entrega
        actual.save(
            update_fields=[
                "estado",
                "fecha_solucion",
                "activo",
                "confirmacion_cliente",
                "fecha_confirmacion_cliente",
                "fecha_limite_confirmacion",
                "reaperturas_cliente",
                "fecha_ultima_reapertura",
                "plazo_reapertura_dias",
                "motivo_rechazo_reapertura",
                "fecha_entrega_aproximada",
                "fecha_entrega_base",
                "extension_reapertura_segundos",
            ]
        )

        _recalcular_progreso(actual)

        registrar_log(
            tarea=actual,
            usuario=usuario,
            tipo_evento=TareaLog.TipoEvento.REAPERTURA,
            estado_anterior=estado_anterior,
            estado_nuevo=actual.estado,
            detalle=(
                "El equipo aprobó la reapertura. "
                f"Plazo: {plazo_dias} día(s) hábil(es). "
                f"Nuevas subtareas: {len(creadas)}; "
                f"reactivadas: {len(reactivadas)}. "
                f"Reapertura {actual.reaperturas_cliente} de "
                f"{max_reaperturas_cliente(actual)}."
            ),
        )

    transaction.on_commit(lambda: notificar_tarea(actual))
    return actual


def rechazar_reapertura(tarea: Tarea, usuario, motivo: str) -> Tarea:
    motivo = (motivo or "").strip()

    if not motivo:
        raise ConfirmacionInvalida("El motivo de rechazo es obligatorio.")

    with transaction.atomic():
        actual = Tarea.objects.select_for_update().get(pk=tarea.pk)

        if actual.estado != Tarea.Estado.REAPERTURA_PENDIENTE:
            raise ConfirmacionInvalida(
                "La solicitud no tiene una reapertura pendiente."
            )

        estado_anterior = actual.estado
        ahora = _ahora()

        # Si el cliente aún tiene plazo para confirmar, vuelve a revisión
        # final; de lo contrario la solicitud queda solucionada.
        if (
            actual.confirmacion_cliente == Tarea.ConfirmacionCliente.PENDIENTE
            and actual.fecha_limite_confirmacion
            and actual.fecha_limite_confirmacion > ahora
        ):
            actual.estado = Tarea.Estado.EN_REVISION_FINAL
        else:
            actual.estado = Tarea.Estado.SOLUCIONADO
            if actual.confirmacion_cliente == Tarea.ConfirmacionCliente.PENDIENTE:
                actual.confirmacion_cliente = Tarea.ConfirmacionCliente.CONFIRMADA
                actual.fecha_confirmacion_cliente = ahora

        actual.motivo_rechazo_reapertura = motivo
        actual.plazo_reapertura_dias = None
        actual.save(
            update_fields=[
                "estado",
                "confirmacion_cliente",
                "fecha_confirmacion_cliente",
                "motivo_rechazo_reapertura",
                "plazo_reapertura_dias",
            ]
        )

        registrar_log(
            tarea=actual,
            usuario=usuario,
            tipo_evento=TareaLog.TipoEvento.REAPERTURA_RECHAZADA,
            estado_anterior=estado_anterior,
            estado_nuevo=actual.estado,
            detalle=f"El equipo rechazó la reapertura. Motivo: {motivo}",
        )

    transaction.on_commit(lambda: notificar_tarea(actual))
    return actual


def confirmar_automaticamente(tarea: Tarea) -> Tarea:
    with transaction.atomic():
        actual = Tarea.objects.select_for_update().get(pk=tarea.pk)

        if actual.estado != Tarea.Estado.EN_REVISION_FINAL:
            return actual
        if actual.confirmacion_cliente != Tarea.ConfirmacionCliente.PENDIENTE:
            return actual
        if not actual.fecha_limite_confirmacion:
            return actual
        if timezone.now() <= actual.fecha_limite_confirmacion:
            return actual

        estado_anterior = actual.estado
        actual.confirmacion_cliente = Tarea.ConfirmacionCliente.CONFIRMADA
        actual.fecha_confirmacion_cliente = _ahora()
        actual.estado = Tarea.Estado.SOLUCIONADO
        actual.save(
            update_fields=[
                "estado",
                "confirmacion_cliente",
                "fecha_confirmacion_cliente",
            ]
        )

        registrar_log(
            tarea=actual,
            usuario=None,
            tipo_evento=TareaLog.TipoEvento.CONFIRMACION_AUTOMATICA,
            estado_anterior=estado_anterior,
            estado_nuevo=actual.estado,
            detalle=(
                "La solución se confirmó automáticamente al vencer el plazo "
                "de confirmación del cliente."
            ),
        )

    transaction.on_commit(lambda: notificar_tarea(actual))
    return actual


def _recalcular_progreso(tarea: Tarea) -> None:
    subtareas = list(Subtarea.objects.filter(tarea=tarea, activo=True))
    total_peso = sum(s.peso for s in subtareas)
    peso_solucionado = sum(
        s.peso for s in subtareas if s.estado == Subtarea.Estado.SOLUCIONADO
    )
    tarea.progreso = (
        round((peso_solucionado / total_peso) * 100, 2)
        if total_peso > 0
        else 0
    )
    tarea.save(update_fields=["progreso"])
