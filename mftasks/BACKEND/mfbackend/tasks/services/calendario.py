from datetime import date, datetime, time, timedelta

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from django_bizcal import WorkingCalendar
from django_bizcal.exceptions import CalendarRangeError

from ..models import CalendarioDia, Feriado, TipoDia

CACHE_KEY = "calendario_laboral_overrides"


def invalidar_cache_calendario():
    cache.delete(CACHE_KEY)


def _serializar_tramos(tramos):
    return [[t.hora_inicio.strftime("%H:%M"), t.hora_fin.strftime("%H:%M")] for t in tramos]


def _cargar_overrides():
    feriados = set(Feriado.objects.values_list("fecha", flat=True))

    dias = (
        CalendarioDia.objects
        .select_related("tipo_dia")
        .prefetch_related("tipo_dia__tramos")
        .all()
    )
    overrides = {}
    for dia in dias:
        if dia.fecha in feriados:
            continue
        tramos = list(dia.tipo_dia.tramos.all())
        if not tramos:
            continue
        tramos.sort(key=lambda t: (t.orden, t.hora_inicio))
        overrides[dia.fecha.isoformat()] = _serializar_tramos(tramos)
    return overrides


def obtener_overrides_en_rango(desde, hasta):
    desde_iso = _normalizar_fecha(desde).isoformat()
    hasta_iso = _normalizar_fecha(hasta).isoformat()
    return {
        fecha: tramos
        for fecha, tramos in obtener_overrides().items()
        if desde_iso <= fecha <= hasta_iso
    }


def _cargar_configuracion_calendario():
    overrides = _cargar_overrides()
    calendario = WorkingCalendar(
        tz=settings.TIME_ZONE,
        weekly_schedule={},
        day_overrides=overrides,
    )
    return {"overrides": overrides, "calendario": calendario}


def _obtener_configuracion_calendario():
    configuracion = cache.get(CACHE_KEY)
    if configuracion is None:
        configuracion = _cargar_configuracion_calendario()
        cache.set(CACHE_KEY, configuracion, timeout=300)
    return configuracion


def obtener_overrides():
    return _obtener_configuracion_calendario()["overrides"]


def obtener_calendario_bizcal():
    return _obtener_configuracion_calendario()["calendario"]


def _normalizar_fecha(valor):
    if valor is None:
        return None
    if isinstance(valor, datetime):
        if valor.tzinfo is not None:
            valor = timezone.localtime(valor)
        return valor.date()
    if isinstance(valor, date):
        return valor
    if isinstance(valor, str):
        return date.fromisoformat(valor[:10])
    return valor


def tramos_para_fecha(valor):
    fecha = _normalizar_fecha(valor)
    if fecha is None:
        return []
    datos = obtener_overrides().get(fecha.isoformat())
    if not datos:
        return []
    return [
        (time.fromisoformat(inicio), time.fromisoformat(fin))
        for inicio, fin in datos
    ]


def es_dia_laborable(valor):
    return bool(tramos_para_fecha(valor))


def formato_tramos(tramos):
    return ", ".join(
        f"{inicio.strftime('%H:%M')}-{fin.strftime('%H:%M')}"
        for inicio, fin in tramos
    )


def fecha_hora_en_tramos(fecha_hora, incluir_fin=False):
    if fecha_hora.tzinfo is None:
        fecha_hora = timezone.make_aware(
            fecha_hora,
            timezone.get_current_timezone(),
        )
    fecha_hora = timezone.localtime(fecha_hora)
    tramos = tramos_para_fecha(fecha_hora.date())
    if not tramos:
        return False
    hora_actual = fecha_hora.time().replace(tzinfo=None)
    for inicio, fin in tramos:
        if incluir_fin:
            if inicio <= hora_actual <= fin:
                return True
        elif inicio <= hora_actual < fin:
            return True
    return False


def validar_fecha_laboral(fecha, incluir_fin=False):
    if not fecha:
        return "La fecha es obligatoria."
    if fecha.tzinfo is None:
        fecha = timezone.make_aware(fecha, timezone.get_current_timezone())
    fecha = timezone.localtime(fecha)
    tramos = tramos_para_fecha(fecha.date())
    if not tramos:
        return "El día seleccionado no es laborable."
    if not fecha_hora_en_tramos(fecha, incluir_fin=incluir_fin):
        return (
            "La hora debe estar dentro del horario laboral "
            f"({formato_tramos(tramos)})."
        )
    return None


def sumar_dias_habiles_calendario(base, dias):
    if not base:
        return base
    if base.tzinfo is None:
        base = timezone.make_aware(base, timezone.get_current_timezone())
    base = timezone.localtime(base)
    restantes = max(0, int(dias or 0))
    if restantes == 0:
        return base

    calendario = obtener_calendario_bizcal()
    cursor = base
    guard = 0
    while restantes > 0 and guard < 4000:
        guard += 1
        cursor = cursor + timedelta(days=1)
        if calendario.is_business_day(cursor.date()):
            restantes -= 1
    return cursor


def contar_dias_habiles_calendario(desde, hasta):
    if not desde or not hasta:
        return 0
    if desde.tzinfo is None:
        desde = timezone.make_aware(desde, timezone.get_current_timezone())
    if hasta.tzinfo is None:
        hasta = timezone.make_aware(hasta, timezone.get_current_timezone())
    desde_dia = timezone.localtime(desde).date()
    hasta_dia = timezone.localtime(hasta).date()
    if desde_dia >= hasta_dia:
        return 0
    calendario = obtener_calendario_bizcal()
    return calendario.count_business_days(
        desde_dia + timedelta(days=1),
        hasta_dia,
        inclusive=True,
    )


def sumar_tiempo_laboral_bizcal(base, delta):
    if not base or delta is None or delta <= timedelta(0):
        return base
    if base.tzinfo is None:
        base = timezone.make_aware(base, timezone.get_current_timezone())
    base = timezone.localtime(base)
    calendario = obtener_calendario_bizcal()
    try:
        return calendario.add_business_time(base, delta)
    except CalendarRangeError:
        return _sumar_tiempo_laboral_fallback(base, delta)


def _sumar_tiempo_laboral_fallback(base, delta):
    tzinfo = base.tzinfo
    restante = delta
    cursor = base
    guard = 0
    while restante > timedelta(0) and guard < 4000:
        guard += 1
        tramos = tramos_para_fecha(cursor.date())
        if tramos:
            for inicio, fin in tramos:
                j_ini = datetime.combine(cursor.date(), inicio, tzinfo=tzinfo)
                j_fin = datetime.combine(cursor.date(), fin, tzinfo=tzinfo)
                if cursor < j_ini:
                    cursor = j_ini
                if cursor < j_fin:
                    disponible = j_fin - cursor
                    if disponible >= restante:
                        return cursor + restante
                    restante -= disponible
                    cursor = j_fin
        cursor = datetime.combine(
            cursor.date() + timedelta(days=1),
            time(0, 0),
            tzinfo=tzinfo,
        )
    return cursor


def recalcular_plazos_solicitudes_abiertas():
    from datetime import timedelta

    from ..models import ConfiguracionAprobacion, Tarea
    from .tiempo_laboral import sumar_tiempo_laboral

    configuracion = ConfiguracionAprobacion.obtener()

    aprobacion_recalculadas = 0
    tareas_aprobacion = []
    pendientes_aprobacion = Tarea.objects.filter(
        estado__in=Tarea.ESTADOS_EN_ESPERA,
        activo=True,
    )
    for tarea in pendientes_aprobacion.iterator():
        horas = (
            tarea.horas_limite_aprobacion_snapshot
            or configuracion.horas_limite
        )
        tarea.fecha_limite_aprobacion = sumar_tiempo_laboral(
            tarea.fecha_creacion,
            timedelta(hours=horas),
        )
        tareas_aprobacion.append(tarea)
        aprobacion_recalculadas += 1

    if tareas_aprobacion:
        Tarea.objects.bulk_update(
            tareas_aprobacion,
            ["fecha_limite_aprobacion"],
            batch_size=200,
        )

    confirmacion_recalculadas = 0
    tareas_confirmacion = []
    pendientes_confirmacion = Tarea.objects.filter(
        estado=Tarea.Estado.EN_REVISION_FINAL,
        confirmacion_cliente=Tarea.ConfirmacionCliente.PENDIENTE,
        fecha_solucion__isnull=False,
    )
    for tarea in pendientes_confirmacion.iterator():
        horas = tarea.horas_confirmacion_snapshot
        if horas is None:
            horas = configuracion.horas_confirmacion
        if horas <= 0:
            continue
        tarea.fecha_limite_confirmacion = sumar_tiempo_laboral(
            tarea.fecha_solucion,
            timedelta(hours=horas),
        )
        tareas_confirmacion.append(tarea)
        confirmacion_recalculadas += 1

    if tareas_confirmacion:
        Tarea.objects.bulk_update(
            tareas_confirmacion,
            ["fecha_limite_confirmacion"],
            batch_size=200,
        )

    return {
        "plazos_aprobacion_recalculados": aprobacion_recalculadas,
        "plazos_confirmacion_recalculados": confirmacion_recalculadas,
        "tareas_recalculadas": (
            aprobacion_recalculadas + confirmacion_recalculadas
        ),
    }
