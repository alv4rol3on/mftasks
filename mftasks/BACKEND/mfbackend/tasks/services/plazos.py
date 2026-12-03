from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from ..models import ConfiguracionAprobacion, Tarea
from .tiempo_laboral import sumar_tiempo_laboral


def recalcular_confirmaciones_pendientes() -> None:
    """Recalcula el vencimiento de las soluciones pendientes de confirmar.

    Solo afecta al plazo de confirmación del cliente. El plazo de aprobación
    de las solicitudes existentes nunca se recalcula: se fija al crear la
    solicitud y se conserva aunque cambie la configuración.
    """
    config = ConfiguracionAprobacion.obtener()
    ahora = timezone.now()

    with transaction.atomic():
        confirmaciones = []
        for tarea in (
            Tarea.objects
            .filter(
                estado=Tarea.Estado.EN_REVISION_FINAL,
                confirmacion_cliente=Tarea.ConfirmacionCliente.PENDIENTE,
                activo=True,
            )
            .only(
                "id",
                "fecha_solucion",
                "fecha_limite_confirmacion",
                "confirmacion_cliente",
                "fecha_confirmacion_cliente",
            )
            .iterator()
        ):
            if config.horas_confirmacion == 0:
                tarea.estado = Tarea.Estado.SOLUCIONADO
                tarea.confirmacion_cliente = Tarea.ConfirmacionCliente.CONFIRMADA
                tarea.fecha_confirmacion_cliente = ahora
                tarea.fecha_limite_confirmacion = None
                confirmaciones.append(tarea)
                continue

            tarea.fecha_confirmacion_cliente = None
            tarea.fecha_limite_confirmacion = sumar_tiempo_laboral(
                tarea.fecha_solucion or ahora,
                timedelta(hours=config.horas_confirmacion),
            )
            confirmaciones.append(tarea)

        if confirmaciones:
            Tarea.objects.bulk_update(
                confirmaciones,
                [
                    "estado",
                    "fecha_limite_confirmacion",
                    "confirmacion_cliente",
                    "fecha_confirmacion_cliente",
                ],
                batch_size=200,
            )
