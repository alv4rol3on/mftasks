from datetime import datetime, time, timedelta

from django.utils import timezone
from ..models import Subtarea, Tarea, TareaLog, HorarioLaboral
from typing import Optional
from django.core.cache import cache


# ============================================================
# CONFIGURACIÓN DINÁMICA DEL HORARIO LABORAL
# ============================================================

def asegurar_horarios_laborales():
    """Garantiza que existan los siete días configurados en la base de datos."""
    existentes = set(HorarioLaboral.objects.values_list("dia", flat=True))
    for dia in range(7):
        if dia not in existentes:
            HorarioLaboral.objects.get_or_create(dia=dia)


def obtener_horarios_laborales():
    def cargar():
        asegurar_horarios_laborales()
        horarios = {}

        registros = HorarioLaboral.objects.all().order_by("dia")

        for registro in registros:
            horarios[registro.dia] = (
                registro.activo,
                registro.hora_inicio,
                registro.hora_fin,
            )

        return horarios

    return cache.get_or_set(
        "horarios_laborales",
        cargar,
        timeout=300,
    )

# ============================================================
# FUNCIONES AUXILIARES
# ============================================================

def _jornada(fecha, incluye_sabado: bool, tzinfo):

    horarios = obtener_horarios_laborales()

    activo, hora_inicio, hora_fin = horarios[fecha.weekday()]

    if not activo:
        return None

    return (
        datetime.combine(fecha, hora_inicio, tzinfo=tzinfo),
        datetime.combine(fecha, hora_fin, tzinfo=tzinfo),
    )


def obtener_inicio_efectivo_tarea(tarea: Tarea) -> Optional[datetime]:
    """Inicio efectivo = min(fecha_inicio programada, primer INICIO de subtarea). Si no hay anticipado, es programada."""
    if not tarea or not getattr(tarea, "fecha_inicio", None):
        return None
    try:
        min_sub = TareaLog.objects.filter(
            tarea=tarea, subtarea__isnull=False, tipo_evento=TareaLog.TipoEvento.INICIO
        ).order_by("fecha", "id").values_list("fecha", flat=True).first()
        if min_sub and min_sub < tarea.fecha_inicio:
            return min_sub
    except Exception:
        pass
    return tarea.fecha_inicio


def _get_incluye_sabado(obj) -> bool:
    """Extrae incluye_sabado de Tarea o de Subtarea.tarea; fallback False."""
    if obj is None:
        return False
    # Tarea directa
    if hasattr(obj, "incluye_sabado"):
        return bool(getattr(obj, "incluye_sabado"))
    # Subtarea -> tarea padre
    tarea = getattr(obj, "tarea", None)
    if tarea is not None and hasattr(tarea, "incluye_sabado"):
        return bool(getattr(tarea, "incluye_sabado"))
    # Si es Subtarea y tiene tarea_id pero no cargada, intentar lazy
    try:
        from ..models import Subtarea
        if isinstance(obj, Subtarea):
            # intentar usar cached tarea si existe
            if hasattr(obj, "tarea_id") and obj.tarea_id:
                # si no está cargada, fallback a query ligera
                if not hasattr(obj, "_tarea_cache") or obj._tarea_cache is None:
                    try:
                        # evita import circular pesado; usa filter
                        t = Tarea.objects.filter(id=obj.tarea_id).values_list("incluye_sabado", flat=True).first()
                        if t is not None:
                            return bool(t)
                    except Exception:
                        pass
    except Exception:
        pass
    return False


# ============================================================
# CALCULAR TIEMPO LABORAL
# ============================================================

def calcular_tiempo_laboral(
    inicio: datetime,
    fin: datetime,
    incluye_sabado: bool = False,
) -> timedelta:
    """
    Calcula únicamente el tiempo laboral entre dos fechas según el horario
    configurado en Administración General. Solo cuentan las jornadas activas.
    """

    if not inicio or not fin:
        return timedelta(0)

    # Normalizar datetimes naive a aware (zona actual) antes de operar.
    if inicio.tzinfo is None:
        inicio = timezone.make_aware(inicio, timezone.get_current_timezone())
    if fin.tzinfo is None:
        fin = timezone.make_aware(fin, timezone.get_current_timezone())

    if inicio >= fin:
        return timedelta(0)

    # Convertir a la zona local (America/Lima) para que la jornada 9-18
    # se evalúe en hora local y no en UTC (Django almacena en UTC).
    inicio = timezone.localtime(inicio)
    fin = timezone.localtime(fin)

    tzinfo = inicio.tzinfo

    # 'incluye_sabado' se mantiene por compatibilidad; ya no altera el cálculo.

    total = timedelta(0)

    fecha_actual = inicio.date()
    fecha_final = fin.date()

    while fecha_actual <= fecha_final:
        jornada = _jornada(fecha_actual, bool(incluye_sabado), tzinfo)
        if jornada is not None:
            jornada_inicio, jornada_fin = jornada
            inicio_real = max(inicio, jornada_inicio)
            fin_real = min(fin, jornada_fin)
            if inicio_real < fin_real:
                total += fin_real - inicio_real
        fecha_actual += timedelta(days=1)

    return total


def sumar_tiempo_laboral(
    base: datetime,
    delta: timedelta,
    incluye_sabado: bool = False,
) -> datetime:
    """
    Avanza 'base' por 'delta' de tiempo laboral, saltando fuera de jornada.
    Si delta <= 0 retorna base sin cambios.
    """
    if not base or delta is None or delta <= timedelta(0):
        return base

    if base.tzinfo is None:
        base = timezone.make_aware(base, timezone.get_current_timezone())
    base = timezone.localtime(base)
    tzinfo = base.tzinfo

    restante = delta
    cursor = base
    guard = 0
    while restante > timedelta(0) and guard < 4000:
        guard += 1
        jornada = _jornada(cursor.date(), bool(incluye_sabado), tzinfo)
        if jornada is not None:
            j_ini, j_fin = jornada
            if cursor < j_ini:
                cursor = j_ini
            if cursor < j_fin:
                disponible = j_fin - cursor
                if disponible >= restante:
                    return cursor + restante
                restante -= disponible
                cursor = j_fin
                continue
        cursor = datetime.combine(
            cursor.date() + timedelta(days=1), time(0, 0), tzinfo=tzinfo
        )
    return cursor


def sumar_dias_habiles(base: datetime, dias: int) -> datetime:
    """Suma días hábiles (lunes a viernes) conservando la hora de `base`."""
    if not base:
        return base

    if base.tzinfo is None:
        base = timezone.make_aware(base, timezone.get_current_timezone())

    base = timezone.localtime(base)
    cursor = base
    restantes = max(0, int(dias or 0))

    while restantes > 0:
        cursor += timedelta(days=1)
        activo, _, _ = obtener_horarios_laborales()[cursor.weekday()]

        if activo:
            restantes -= 1

    return cursor


def contar_dias_habiles(desde: datetime, hasta: datetime) -> int:
    """Cuenta días laborables en el intervalo (desde, hasta]."""
    if not desde or not hasta:
        return 0

    tz = timezone.get_current_timezone()

    if desde.tzinfo is None:
        desde = timezone.make_aware(desde, tz)
    if hasta.tzinfo is None:
        hasta = timezone.make_aware(hasta, tz)

    desde = timezone.localtime(desde)
    hasta = timezone.localtime(hasta)

    cursor = desde
    dias = 0

    while cursor.date() < hasta.date():
        cursor += timedelta(days=1)
        activo, _, _ = obtener_horarios_laborales()[cursor.weekday()]

        if activo:
            dias += 1

    return dias


def _merge_intervalos(intervalos: list) -> list:
    """Une intervalos solapados/contiguos."""
    if not intervalos:
        return []
    intervalos = sorted(intervalos, key=lambda x: x[0])
    merged = []
    cur_i, cur_f = intervalos[0]
    for i, f in intervalos[1:]:
        if i <= cur_f:
            if f > cur_f:
                cur_f = f
        else:
            merged.append((cur_i, cur_f))
            cur_i, cur_f = i, f
    merged.append((cur_i, cur_f))
    return merged


# ============================================================
# OBTENER PERÍODOS DE STAND_BY DE UNA TAREA
# ============================================================

def obtener_periodos_standby(
    tarea: Tarea,
    hasta: Optional[datetime] = None
):
    """
    Intervalos de standby de la tarea (unión de los de sus subtareas) que SÍ
    deben excluirse del contador. Los períodos ya decididos al reanudar
    (standby_excluido=False) no se excluyen: su efecto va en la fecha de entrega.
    """
    hasta = hasta or timezone.now()

    logs = (
        TareaLog.objects
        .filter(
            tarea=tarea,
            subtarea__isnull=False,
            tipo_evento__in=[
                TareaLog.TipoEvento.STANDBY_INICIO,
                TareaLog.TipoEvento.STANDBY_FIN,
            ],
        )
        .order_by("fecha", "id")
    )

    por_subtarea: dict = {}
    for log in logs:
        por_subtarea.setdefault(log.subtarea_id, []).append(log)

    intervalos = []
    for sub_logs in por_subtarea.values():
        inicio_standby = None
        for log in sub_logs:
            if log.tipo_evento == TareaLog.TipoEvento.STANDBY_INICIO:
                if inicio_standby is None:
                    inicio_standby = log.fecha
            elif log.tipo_evento == TareaLog.TipoEvento.STANDBY_FIN:
                if inicio_standby is not None:
                    fin_standby = log.fecha
                    if fin_standby > inicio_standby and getattr(log, "standby_excluido", True):
                        intervalos.append((inicio_standby, fin_standby))
                    inicio_standby = None
        if inicio_standby is not None and hasta > inicio_standby:
            intervalos.append((inicio_standby, hasta))

    return _merge_intervalos(intervalos)


# ============================================================
# CALCULAR TIEMPO DE STAND_BY
# ============================================================

def calcular_tiempo_standby(
    tarea: Tarea,
    desde: datetime,
    hasta: datetime,
) -> timedelta:
    if not desde or not hasta:
        return timedelta(0)
    if desde >= hasta:
        return timedelta(0)
    total = timedelta(0)
    incluye = _get_incluye_sabado(tarea)
    periodos = obtener_periodos_standby(tarea, hasta=hasta)
    for inicio_standby, fin_standby in periodos:
        inicio_real = max(inicio_standby, desde)
        fin_real = min(fin_standby, hasta)
        if inicio_real < fin_real:
            total += calcular_tiempo_laboral(inicio_real, fin_real, incluye_sabado=incluye)
    return total


# ============================================================
# CALCULAR TIEMPO ÚTIL TRANSCURRIDO - TAREA
# ============================================================

def calcular_tiempo_util_tarea(
    tarea: Tarea,
    fecha_fin: Optional[datetime] = None,
) -> timedelta:
    """Tiempo neto trabajado: suma solo intervalos efectivos de desarrollo.

    Acumula todos los ciclos de reapertura y excluye standby, esperas entre
    ciclos y estados sin desarrollo.
    """
    inicio_ef = obtener_inicio_efectivo_tarea(tarea)
    if not inicio_ef:
        return timedelta(0)
    fecha_fin = fecha_fin or timezone.now()
    if fecha_fin <= inicio_ef:
        return timedelta(0)
    incluye = _get_incluye_sabado(tarea)

    segmentos = obtener_segmentos_desarrollo_tarea(tarea, hasta=fecha_fin)
    if segmentos:
        total = timedelta(0)
        for inicio, fin in segmentos:
            total += calcular_tiempo_laboral(
                inicio,
                fin,
                incluye_sabado=incluye,
            )
        return total if total > timedelta(0) else timedelta(0)

    # Hay historial pero sin intervalos activos (pausas/esperas): neto 0.
    if _tarea_tiene_logs_desarrollo(tarea):
        return timedelta(0)

    # Fallback para tareas antiguas sin subtareas ni logs.
    tiempo_total = calcular_tiempo_laboral(
        inicio_ef, fecha_fin, incluye_sabado=incluye
    )
    tiempo_standby = calcular_tiempo_standby(tarea, inicio_ef, fecha_fin)
    tiempo_util = tiempo_total - tiempo_standby
    if tiempo_util < timedelta(0):
        return timedelta(0)
    return tiempo_util


def calcular_tiempo_bruto_tarea(
    tarea: Tarea,
    fecha_fin: Optional[datetime] = None,
) -> timedelta:
    """Tiempo bruto laboral: del primer inicio efectivo al cierre/ahora.

    Incluye pausas, standby y esperas entre ciclos, pero solo dentro del
    horario laboral configurado.
    """
    inicio_ef = obtener_inicio_efectivo_tarea(tarea)
    if not inicio_ef:
        return timedelta(0)

    if fecha_fin is None:
        if tarea.fecha_solucion and tarea.estado in (
            *Tarea.ESTADOS_FINALIZADOS,
            Tarea.Estado.REAPERTURA_PENDIENTE,
        ):
            fecha_fin = tarea.fecha_solucion
        else:
            fecha_fin = timezone.now()

    if fecha_fin <= inicio_ef:
        return timedelta(0)
    return calcular_tiempo_laboral(
        inicio_ef,
        fecha_fin,
        incluye_sabado=_get_incluye_sabado(tarea),
    )


# ============================================================
# ============================================================
# SEGMENTOS DE DESARROLLO SUBTAREA (solo EN_DESARROLLO, excluye EN_ESPERA)
# ============================================================

def _segmentos_de_logs_subtarea(subtarea, logs, hasta: datetime) -> list:
    segmentos: list = []
    abierto = None
    for log in logs:
        tipo = log.tipo_evento
        if tipo == TareaLog.TipoEvento.INICIO and abierto is None:
            abierto = log.fecha
        elif tipo == TareaLog.TipoEvento.STANDBY_INICIO and abierto is not None:
            if log.fecha > abierto:
                segmentos.append((abierto, log.fecha))
            abierto = None
        elif tipo == TareaLog.TipoEvento.STANDBY_FIN and abierto is None:
            # Reanudar deja EN_ESPERA; no abre hasta el próximo INICIO.
            pass
        elif tipo == TareaLog.TipoEvento.FIN and abierto is not None:
            if log.fecha > abierto:
                segmentos.append((abierto, log.fecha))
            abierto = None
    if abierto is not None:
        fin_abierto = None
        if getattr(subtarea, "estado", None) == "EN_DESARROLLO":
            fin_abierto = hasta
        elif getattr(subtarea, "fecha_fin", None):
            fin_abierto = subtarea.fecha_fin
        if fin_abierto and fin_abierto > abierto:
            segmentos.append((abierto, min(fin_abierto, hasta)))
    return segmentos


def obtener_segmentos_desarrollo_subtarea(subtarea, hasta: Optional[datetime] = None) -> list:
    """
    Retorna lista de (inicio, fin) de periodos en EN_DESARROLLO para la subtarea.
    Usa TareaLog: INICIO abre, STANDBY_INICIO/FIN cierran. EN_ESPERA tras reanudar no cuenta
    hasta próximo INICIO. 100% por logs: sin fallback a fecha_inicio/fecha_fin (evita reinicio al refresh).
    """
    hasta = hasta or timezone.now()
    try:
        logs = list(
            TareaLog.objects.filter(subtarea=subtarea).order_by("fecha", "id")
        )
    except Exception:
        logs = []
    return _segmentos_de_logs_subtarea(subtarea, logs, hasta)


# TIEMPO ÚTIL SUBTAREA
# ============================================================

def calcular_tiempo_util_subtarea(
    subtarea,
    fecha_fin: Optional[datetime] = None,
) -> timedelta:
    # En curso: suma solo EN_DESARROLLO hasta fecha_fin (o ahora) — 100% por logs
    fecha_fin = fecha_fin or timezone.now()
    segmentos = obtener_segmentos_desarrollo_subtarea(subtarea, hasta=fecha_fin)
    if segmentos:
        incluye = _get_incluye_sabado(subtarea)
        total = timedelta(0)
        for a, b in segmentos:
            # clamp a fecha_fin
            if b > fecha_fin:
                b = fecha_fin
            if a >= b:
                continue
            total += calcular_tiempo_laboral(a, b, incluye_sabado=incluye)
        return total
    # Sin segmentos => sin tiempo útil (100% logs, sin fallback)
    return timedelta(0)


def obtener_segmentos_desarrollo_tarea(
    tarea: Tarea,
    hasta: Optional[datetime] = None,
) -> list:
    """Intervalos de trabajo efectivo de la tarea en todos sus ciclos.

    Usa los logs de cada subtarea (INICIO/STANDBY/FIN), por lo que excluye
    automáticamente pausas, esperas entre ciclos y estados sin desarrollo.
    El respaldo con ``fecha_inicio``/``fecha_fin`` solo se aplica a subtareas
    antiguas que no tengan ningún log.
    """
    hasta = hasta or tarea.fecha_solucion or timezone.now()
    logs = list(
        TareaLog.objects
        .filter(tarea=tarea, subtarea__isnull=False)
        .order_by("fecha", "id")
    )
    por_subtarea: dict = {}
    for log in logs:
        por_subtarea.setdefault(log.subtarea_id, []).append(log)

    intervalos = []
    subtareas = list(Subtarea.objects.filter(tarea=tarea))
    for subtarea in subtareas:
        logs_sub = por_subtarea.get(subtarea.id, [])
        if logs_sub:
            intervalos.extend(
                _segmentos_de_logs_subtarea(subtarea, logs_sub, hasta)
            )
            continue

        inicio_sub = getattr(subtarea, "fecha_inicio", None)
        fin_sub = getattr(subtarea, "fecha_fin", None)
        if not fin_sub and getattr(subtarea, "estado", None) == "EN_DESARROLLO":
            fin_sub = hasta
        if inicio_sub and fin_sub and fin_sub > inicio_sub:
            intervalos.append((inicio_sub, min(fin_sub, hasta)))

    recortados = []
    for inicio, fin in intervalos:
        if not inicio or not fin:
            continue
        if hasta and fin > hasta:
            fin = hasta
        if inicio < fin:
            recortados.append((inicio, fin))

    return _merge_intervalos(recortados)


def _tarea_tiene_logs_desarrollo(tarea: Tarea) -> bool:
    try:
        return TareaLog.objects.filter(
            tarea=tarea,
            subtarea__isnull=False,
        ).exists()
    except Exception:
        return False


# ============================================================
# CALCULAR TIEMPO TOMADO POR UNA TAREA SOLUCIONADA
# ============================================================

def calcular_tiempo_tomado_tarea(
    tarea: Tarea,
) -> timedelta:
    if not tarea.fecha_solucion:
        return timedelta(0)
    return calcular_tiempo_util_tarea(tarea, fecha_fin=tarea.fecha_solucion)


def calcular_tiempo_tomado_subtarea(
    subtarea,
) -> timedelta:
    segmentos = obtener_segmentos_desarrollo_subtarea(subtarea, hasta=getattr(subtarea, "fecha_fin", None) or timezone.now())
    if segmentos:
        incluye = _get_incluye_sabado(subtarea)
        total = timedelta(0)
        for a, b in segmentos:
            total += calcular_tiempo_laboral(a, b, incluye_sabado=incluye)
        return total
    # Sin segmentos => 0 (100% logs)
    return timedelta(0)


# ============================================================
# CALCULAR TIEMPO PLANIFICADO
# ============================================================

def calcular_tiempo_planificado_tarea(
    tarea: Tarea,
) -> timedelta:
    if not tarea.fecha_inicio:
        return timedelta(0)
    entrega_base = (
        getattr(tarea, "fecha_entrega_base", None)
        or tarea.fecha_entrega_aproximada
    )
    if not entrega_base:
        return timedelta(0)
    incluye = _get_incluye_sabado(tarea)
    plan_base = timedelta(0)
    if entrega_base > tarea.fecha_inicio:
        plan_base = calcular_tiempo_laboral(
            tarea.fecha_inicio,
            entrega_base,
            incluye_sabado=incluye,
        )
    extension = timedelta(
        seconds=max(
            0,
            int(getattr(tarea, "extension_reapertura_segundos", 0) or 0),
        )
    )
    return plan_base + extension


def calcular_tiempo_extra_tarea(tarea: Tarea) -> timedelta:
    """Tiempo laboral extra por inicio anticipado de subtarea (0 si no hay anticipado)."""
    if not tarea.fecha_inicio:
        return timedelta(0)
    inicio_ef = obtener_inicio_efectivo_tarea(tarea)
    if not inicio_ef or inicio_ef >= tarea.fecha_inicio:
        return timedelta(0)
    incluye = _get_incluye_sabado(tarea)
    return calcular_tiempo_laboral(inicio_ef, tarea.fecha_inicio, incluye_sabado=incluye)


def calcular_tiempo_planificado_efectivo_tarea(tarea: Tarea) -> timedelta:
    """Planificado ampliado = original + extra anticipado."""
    base = calcular_tiempo_planificado_tarea(tarea)
    extra = calcular_tiempo_extra_tarea(tarea)
    return base + extra


# ============================================================
# CALCULAR TIEMPO ÚTIL RESTANTE
# ============================================================

def esta_en_jornada(
    fecha: datetime,
    incluye_sabado: bool = False,
    incluir_fin: bool = False,
) -> bool:
    """Indica si el instante cae dentro de la jornada laboral configurada.

    ``incluir_fin`` permite aceptar exactamente la hora de cierre (útil para
    fechas de entrega, donde 18:00 sigue siendo una hora válida).
    """

    if fecha.tzinfo is None:
        fecha = timezone.make_aware(
            fecha,
            timezone.get_current_timezone()
        )

    fecha = timezone.localtime(fecha)

    horarios = obtener_horarios_laborales()

    activo, hora_inicio, hora_fin = horarios[fecha.weekday()]

    if not activo:
        return False

    hora_actual = fecha.time().replace(tzinfo=None)

    if incluir_fin:
        return hora_inicio <= hora_actual <= hora_fin

    return hora_inicio <= hora_actual < hora_fin


def obtener_jornada_fecha(fecha: datetime):
    """Retorna (hora_inicio, hora_fin) de la jornada para la fecha dada."""
    if fecha.tzinfo is None:
        fecha = timezone.make_aware(
            fecha,
            timezone.get_current_timezone()
        )

    fecha = timezone.localtime(fecha)
    activo, hora_inicio, hora_fin = obtener_horarios_laborales()[fecha.weekday()]

    if not activo:
        return None

    return hora_inicio, hora_fin


def validar_fecha_laboral(
    fecha: datetime,
    incluir_fin: bool = False,
) -> Optional[str]:
    """Valida que la fecha/hora esté dentro de la jornada configurada.

    Retorna None si es válida o un mensaje de error legible.
    """
    jornada = obtener_jornada_fecha(fecha)

    if jornada is None:
        return "El día seleccionado no es laborable."

    hora_inicio, hora_fin = jornada
    hora_actual = timezone.localtime(fecha).time().replace(tzinfo=None)

    if incluir_fin:
        valida = hora_inicio <= hora_actual <= hora_fin
    else:
        valida = hora_inicio <= hora_actual < hora_fin

    if not valida:
        return (
            "La hora debe estar dentro del horario laboral "
            f"({hora_inicio.strftime('%H:%M')} - {hora_fin.strftime('%H:%M')})."
        )

    return None


def calcular_tiempo_restante_tarea(
    tarea: Tarea,
    ahora: Optional[datetime] = None
) -> timedelta:
    if not tarea.fecha_inicio:
        return timedelta(0)
    if not tarea.fecha_entrega_aproximada:
        return timedelta(0)
    ahora = ahora or timezone.now()
    inicio_ef = obtener_inicio_efectivo_tarea(tarea)
    if not inicio_ef:
        return timedelta(0)
    entrega = tarea.fecha_entrega_aproximada
    if ahora <= inicio_ef:
        return calcular_tiempo_planificado_efectivo_tarea(tarea)
    tiempo_planificado_ef = calcular_tiempo_planificado_efectivo_tarea(tarea)
    tiempo_transcurrido = calcular_tiempo_util_tarea(tarea, fecha_fin=ahora)
    restante = tiempo_planificado_ef - tiempo_transcurrido
    if restante < timedelta(0):
        return timedelta(0)
    return restante


def calcular_tiempo_restante_subtarea(
    subtarea,
    ahora: Optional[datetime] = None
) -> timedelta:
    """
    Tiempo restante de subtarea usa deadline de la tarea padre (incluye_sabado de la tarea).
    Si subtarea ya está solucionada, retorna 0.
    """
    if subtarea.estado == "SOLUCIONADO":
        return timedelta(0)
    tarea = getattr(subtarea, "tarea", None)
    if tarea is None:
        return timedelta(0)
    if not tarea.fecha_inicio or not tarea.fecha_entrega_aproximada:
        return timedelta(0)
    ahora = ahora or timezone.now()
    # Si aún no ha empezado la subtarea, el restante es el de la tarea
    # Si ya empezó, el restante es planificado_efectivo - util_subtarea (pero nunca mayor que restante_tarea)
    restante_tarea = calcular_tiempo_restante_tarea(tarea, ahora=ahora)
    if not subtarea.fecha_inicio:
        return restante_tarea
    # Tiempo tomado subtarea hasta ahora
    tiempo_tomado = calcular_tiempo_util_subtarea(subtarea, fecha_fin=ahora)
    tiempo_planificado_ef = calcular_tiempo_planificado_efectivo_tarea(tarea)
    # Restante subtarea = planificado_efectivo - tomado_subtarea (cap a restante_tarea)
    restante_sub = tiempo_planificado_ef - tiempo_tomado
    if restante_sub < timedelta(0):
        return timedelta(0)
    # No puede ser mayor que restante_tarea (si subtarea empezó tarde, le queda menos)
    if restante_sub > restante_tarea:
        return restante_tarea
    return restante_sub


# ============================================================
# CALCULAR RETRASO / FUERA DE TIEMPO
# ============================================================

def calcular_retraso_tarea(
    tarea: Tarea,
    ahora: Optional[datetime] = None,
) -> timedelta:
    """Tiempo laboral excedido = max(0, transcurrido útil - planificado efectivo)."""
    if not tarea or not tarea.fecha_inicio or not tarea.fecha_entrega_aproximada:
        return timedelta(0)
    ahora = ahora or timezone.now()
    plan = calcular_tiempo_planificado_efectivo_tarea(tarea)
    if plan <= timedelta(0):
        return timedelta(0)
    transcurrido = calcular_tiempo_util_tarea(tarea, fecha_fin=ahora)
    retraso = transcurrido - plan
    return retraso if retraso > timedelta(0) else timedelta(0)


def calcular_retraso_subtarea(
    subtarea,
    ahora: Optional[datetime] = None,
) -> timedelta:
    """Tiempo laboral excedido de una subtarea frente al plan efectivo de su tarea."""
    if subtarea is None or getattr(subtarea, "estado", None) == "SOLUCIONADO":
        return timedelta(0)
    tarea = getattr(subtarea, "tarea", None)
    if tarea is None:
        return timedelta(0)
    if not tarea.fecha_inicio or not tarea.fecha_entrega_aproximada:
        return timedelta(0)
    ahora = ahora or timezone.now()
    plan = calcular_tiempo_planificado_efectivo_tarea(tarea)
    if plan <= timedelta(0):
        return timedelta(0)
    tomado = calcular_tiempo_util_subtarea(subtarea, fecha_fin=ahora)
    retraso = tomado - plan
    return retraso if retraso > timedelta(0) else timedelta(0)


def esta_fuera_de_tiempo_tarea(
    tarea: Tarea,
    ahora: Optional[datetime] = None,
) -> bool:
    """True si la tarea sigue en curso y ya superó su tiempo planificado."""
    if not tarea:
        return False
    estados_en_curso = (
        Tarea.Estado.APROBADO,
        Tarea.Estado.EN_DESARROLLO,
        Tarea.Estado.STAND_BY,
    )
    if tarea.estado not in estados_en_curso:
        return False
    return calcular_retraso_tarea(tarea, ahora=ahora) > timedelta(0)


# ============================================================
# ESTADO DEL CONTADOR - TAREA
# ============================================================

def _limite_tiempo_tarea(tarea: Tarea, ahora: Optional[datetime] = None) -> datetime:
    ahora = ahora or timezone.now()
    if tarea.fecha_solucion and tarea.estado in (
        *Tarea.ESTADOS_FINALIZADOS,
        Tarea.Estado.REAPERTURA_PENDIENTE,
    ):
        return tarea.fecha_solucion
    return ahora


def _tiempos_neto_bruto_tarea(
    tarea: Tarea,
    ahora: Optional[datetime] = None,
) -> dict:
    limite = _limite_tiempo_tarea(tarea, ahora)
    neto = calcular_tiempo_util_tarea(tarea, fecha_fin=limite)
    bruto = calcular_tiempo_bruto_tarea(tarea, fecha_fin=limite)
    return {
        "tiempo_neto_segundos": int(neto.total_seconds()),
        "tiempo_bruto_segundos": int(bruto.total_seconds()),
    }


def obtener_contador_tarea(
    tarea: Tarea,
    ahora: Optional[datetime] = None,
):
    ahora = ahora or timezone.now()
    incluye = _get_incluye_sabado(tarea)

    # TAREA SOLUCIONADA
    if tarea.estado in Tarea.ESTADOS_FINALIZADOS:
        tiempo_tomado = calcular_tiempo_tomado_tarea(tarea)
        tiempo_planificado = calcular_tiempo_planificado_tarea(tarea)
        tiempo_planificado_ef = calcular_tiempo_planificado_efectivo_tarea(tarea)
        extra = calcular_tiempo_extra_tarea(tarea)
        inicio_ef = obtener_inicio_efectivo_tarea(tarea)
        return {
            "activo": False,
            "pausado": False,
            "finalizado": True,
            "segundos_restantes": 0,
            "tiempo_tomado_segundos": int(tiempo_tomado.total_seconds()),
            "tiempo_planificado_segundos": int(tiempo_planificado.total_seconds()),
            "tiempo_planificado_efectivo_segundos": int(tiempo_planificado_ef.total_seconds()),
            "segundos_extra": int(extra.total_seconds()),
            "inicio_anticipado": bool(extra.total_seconds() > 0),
            "fecha_inicio_efectiva": inicio_ef.isoformat() if inicio_ef else None,
            "fecha_inicio_programada": tarea.fecha_inicio.isoformat() if tarea.fecha_inicio else None,
            "incluye_sabado": incluye,
            "fecha_entrega_aproximada": tarea.fecha_entrega_aproximada.isoformat() if tarea.fecha_entrega_aproximada else None,
            "fecha_solucion": tarea.fecha_solucion.isoformat() if tarea.fecha_solucion else None,
            "fecha_inicio": tarea.fecha_inicio.isoformat() if tarea.fecha_inicio else None,
            "servidor_ahora": ahora.isoformat(),
            **_tiempos_neto_bruto_tarea(tarea, ahora),
        }

    # Estados cerrados: nunca deben reportar un contador activo.
    if tarea.estado == Tarea.Estado.CANCELADO:
        return {
            "activo": False,
            "pausado": False,
            "finalizado": True,
            "segundos_restantes": 0,
            "tiempo_tomado_segundos": None,
            "incluye_sabado": incluye,
            "fecha_entrega_aproximada": tarea.fecha_entrega_aproximada.isoformat() if tarea.fecha_entrega_aproximada else None,
            "servidor_ahora": ahora.isoformat(),
            **_tiempos_neto_bruto_tarea(tarea, ahora),
        }

    if tarea.estado == Tarea.Estado.RECHAZADO:
        return {
            "activo": False,
            "pausado": False,
            "finalizado": True,
            "segundos_restantes": 0,
            "tiempo_tomado_segundos": None,
            "incluye_sabado": incluye,
            "fecha_entrega_aproximada": tarea.fecha_entrega_aproximada.isoformat() if tarea.fecha_entrega_aproximada else None,
            "servidor_ahora": ahora.isoformat(),
            **_tiempos_neto_bruto_tarea(tarea, ahora),
        }

    if tarea.estado == Tarea.Estado.REAPERTURA_PENDIENTE:
        # Congelado mientras se resuelve la solicitud de reapertura.
        return {
            "activo": False,
            "pausado": True,
            "finalizado": False,
            "segundos_restantes": 0,
            "tiempo_tomado_segundos": None,
            "incluye_sabado": incluye,
            "fecha_entrega_aproximada": tarea.fecha_entrega_aproximada.isoformat() if tarea.fecha_entrega_aproximada else None,
            "servidor_ahora": ahora.isoformat(),
            **_tiempos_neto_bruto_tarea(tarea, ahora),
        }

    # Si alguna subtarea activa está en STAND_BY, toda la tarea se considera
    # en pausa (no se muestra el contador) aunque el estado de la tarea no lo refleje.
    subtarea_en_standby = tarea.subtareas.filter(
        activo=True, estado=Subtarea.Estado.STAND_BY
    ).exists()

    if tarea.estado == Tarea.Estado.STAND_BY or subtarea_en_standby:
        tiempo_restante = calcular_tiempo_restante_tarea(tarea, ahora=ahora)
        extra = calcular_tiempo_extra_tarea(tarea)
        inicio_ef = obtener_inicio_efectivo_tarea(tarea)
        retraso = calcular_retraso_tarea(tarea, ahora=ahora)
        return {
            "activo": False,
            "pausado": True,
            "finalizado": False,
            "segundos_restantes": int(tiempo_restante.total_seconds()),
            "con_retraso": retraso > timedelta(0),
            "segundos_retraso": int(retraso.total_seconds()),
            "tiempo_tomado_segundos": None,
            "tiempo_planificado_segundos": int(calcular_tiempo_planificado_tarea(tarea).total_seconds()) if tarea.fecha_inicio and tarea.fecha_entrega_aproximada else 0,
            "tiempo_planificado_efectivo_segundos": int(calcular_tiempo_planificado_efectivo_tarea(tarea).total_seconds()) if tarea.fecha_inicio and tarea.fecha_entrega_aproximada else 0,
            "segundos_extra": int(extra.total_seconds()),
            "inicio_anticipado": bool(extra.total_seconds() > 0),
            "fecha_inicio_efectiva": inicio_ef.isoformat() if inicio_ef else None,
            "fecha_inicio_programada": tarea.fecha_inicio.isoformat() if tarea.fecha_inicio else None,
            "incluye_sabado": incluye,
            "fecha_entrega_aproximada": tarea.fecha_entrega_aproximada.isoformat() if tarea.fecha_entrega_aproximada else None,
            "fecha_inicio": tarea.fecha_inicio.isoformat() if tarea.fecha_inicio else None,
            "servidor_ahora": ahora.isoformat(),
            **_tiempos_neto_bruto_tarea(tarea, ahora),
        }

    if not tarea.fecha_inicio or not tarea.fecha_entrega_aproximada:
        return {
            "activo": False,
            "pausado": False,
            "finalizado": False,
            "segundos_restantes": 0,
            "tiempo_tomado_segundos": None,
            "incluye_sabado": incluye,
            "fecha_entrega_aproximada": None,
        }

    # Programada pero aún no en desarrollo: no activa hasta APScheduler (o inicio anticipado)
    if tarea.estado in (*Tarea.ESTADOS_EN_ESPERA, Tarea.Estado.APROBADO):
        extra = calcular_tiempo_extra_tarea(tarea)
        inicio_ef = obtener_inicio_efectivo_tarea(tarea)
        # si fecha_inicio futura, mostrar planificado sin descontar (incluye extra si ya hubo anticipado)
        if tarea.fecha_inicio and ahora < tarea.fecha_inicio and extra.total_seconds() == 0:
            plan = calcular_tiempo_planificado_tarea(tarea)
            return {
                "activo": False,
                "pausado": False,
                "finalizado": False,
                "segundos_restantes": int(plan.total_seconds()),
                "tiempo_tomado_segundos": None,
                "tiempo_planificado_segundos": int(plan.total_seconds()),
                "tiempo_planificado_efectivo_segundos": int(plan.total_seconds()),
                "segundos_extra": 0,
                "inicio_anticipado": False,
                "incluye_sabado": incluye,
                "fecha_entrega_aproximada": tarea.fecha_entrega_aproximada.isoformat(),
                "fecha_inicio": tarea.fecha_inicio.isoformat(),
                "servidor_ahora": ahora.isoformat(),
                "programada": True,
            }
        # ya pasó la hora pero aún APROBADO por estar fuera de jornada -> sigue no activo
        plan = calcular_tiempo_planificado_tarea(tarea)
        plan_ef = calcular_tiempo_planificado_efectivo_tarea(tarea)
        return {
            "activo": False,
            "pausado": False,
            "finalizado": False,
            "segundos_restantes": int(plan_ef.total_seconds()),
            "tiempo_tomado_segundos": None,
            "tiempo_planificado_segundos": int(plan.total_seconds()),
            "tiempo_planificado_efectivo_segundos": int(plan_ef.total_seconds()),
            "segundos_extra": int(extra.total_seconds()),
            "inicio_anticipado": bool(extra.total_seconds() > 0),
            "fecha_inicio_efectiva": inicio_ef.isoformat() if inicio_ef else None,
            "fecha_inicio_programada": tarea.fecha_inicio.isoformat() if tarea.fecha_inicio else None,
            "incluye_sabado": incluye,
            "fecha_entrega_aproximada": tarea.fecha_entrega_aproximada.isoformat(),
            "fecha_inicio": tarea.fecha_inicio.isoformat(),
            "servidor_ahora": ahora.isoformat(),
            "programada": True,
        }

    tiempo_restante = calcular_tiempo_restante_tarea(tarea, ahora=ahora)
    extra = calcular_tiempo_extra_tarea(tarea)
    inicio_ef = obtener_inicio_efectivo_tarea(tarea)
    retraso = calcular_retraso_tarea(tarea, ahora=ahora)
    return {
        "activo": True,
        "pausado": False,
        "finalizado": False,
        "segundos_restantes": int(tiempo_restante.total_seconds()),
        "con_retraso": retraso > timedelta(0),
        "segundos_retraso": int(retraso.total_seconds()),
        "tiempo_tomado_segundos": None,
        "tiempo_planificado_segundos": int(calcular_tiempo_planificado_tarea(tarea).total_seconds()),
        "tiempo_planificado_efectivo_segundos": int(calcular_tiempo_planificado_efectivo_tarea(tarea).total_seconds()),
        "segundos_extra": int(extra.total_seconds()),
        "inicio_anticipado": bool(extra.total_seconds() > 0),
        "fecha_inicio_efectiva": inicio_ef.isoformat() if inicio_ef else None,
        "fecha_inicio_programada": tarea.fecha_inicio.isoformat() if tarea.fecha_inicio else None,
        "incluye_sabado": incluye,
        "fecha_entrega_aproximada": tarea.fecha_entrega_aproximada.isoformat(),
        "fecha_inicio": tarea.fecha_inicio.isoformat() if tarea.fecha_inicio else None,
        "servidor_ahora": ahora.isoformat(),
        **_tiempos_neto_bruto_tarea(tarea, ahora),
    }


# ============================================================
# ESTADO DEL CONTADOR - SUBTAREA
# ============================================================

def obtener_contador_subtarea(
    subtarea,
    ahora: Optional[datetime] = None,
):
    ahora = ahora or timezone.now()
    incluye = _get_incluye_sabado(subtarea)

    # SOLUCIONADO: muestra tiempo tomado
    if subtarea.estado == "SOLUCIONADO":
        tiempo_tomado = calcular_tiempo_tomado_subtarea(subtarea)
        return {
            "activo": False,
            "pausado": False,
            "finalizado": True,
            "segundos_restantes": 0,
            "tiempo_tomado_segundos": int(tiempo_tomado.total_seconds()),
            "incluye_sabado": incluye,
            "fecha_inicio": subtarea.fecha_inicio.isoformat() if subtarea.fecha_inicio else None,
            "fecha_fin": subtarea.fecha_fin.isoformat() if subtarea.fecha_fin else None,
            "servidor_ahora": ahora.isoformat(),
        }

    # Si la tarea padre ya está cerrada o en reapertura, la subtarea tampoco
    # debe reportar un contador activo.
    tarea_padre = getattr(subtarea, "tarea", None)
    if tarea_padre is not None and tarea_padre.estado in (
        Tarea.Estado.EN_REVISION_FINAL,
        Tarea.Estado.SOLUCIONADO,
        Tarea.Estado.CANCELADO,
        Tarea.Estado.RECHAZADO,
        Tarea.Estado.REAPERTURA_PENDIENTE,
    ):
        estado_padre = tarea_padre.estado
        return {
            "activo": False,
            "pausado": estado_padre == Tarea.Estado.REAPERTURA_PENDIENTE,
            "finalizado": estado_padre
            in (
                Tarea.Estado.EN_REVISION_FINAL,
                Tarea.Estado.SOLUCIONADO,
                Tarea.Estado.CANCELADO,
                Tarea.Estado.RECHAZADO,
            ),
            "segundos_restantes": 0,
            "tiempo_tomado_segundos": None,
            "incluye_sabado": incluye,
            "fecha_inicio": subtarea.fecha_inicio.isoformat() if subtarea.fecha_inicio else None,
            "fecha_fin": subtarea.fecha_fin.isoformat() if subtarea.fecha_fin else None,
            "servidor_ahora": ahora.isoformat(),
        }

    if subtarea.estado == "STAND_BY":
        # Congelado: restante igual que si estuviera pausada
        tarea = getattr(subtarea, "tarea", None)
        restante = calcular_tiempo_restante_subtarea(subtarea, ahora=ahora) if tarea else timedelta(0)
        retraso = calcular_retraso_subtarea(subtarea, ahora=ahora) if tarea else timedelta(0)
        return {
            "activo": False,
            "pausado": True,
            "finalizado": False,
            "segundos_restantes": int(restante.total_seconds()),
            "con_retraso": retraso > timedelta(0),
            "segundos_retraso": int(retraso.total_seconds()),
            "tiempo_tomado_segundos": None,
            "incluye_sabado": incluye,
            "fecha_inicio": subtarea.fecha_inicio.isoformat() if subtarea.fecha_inicio else None,
            "fecha_fin": None,
            "servidor_ahora": ahora.isoformat(),
        }

    # EN_ESPERA sin fecha_inicio -> restante es el de la tarea
    if not subtarea.fecha_inicio:
        tarea = getattr(subtarea, "tarea", None)
        restante = calcular_tiempo_restante_subtarea(subtarea, ahora=ahora) if tarea else timedelta(0)
        # EN_ESPERA no activo hasta empezar
        return {
            "activo": False,
            "pausado": False,
            "finalizado": False,
            "segundos_restantes": int(restante.total_seconds()),
            "tiempo_tomado_segundos": None,
            "incluye_sabado": incluye,
            "fecha_inicio": None,
            "fecha_fin": None,
            "servidor_ahora": ahora.isoformat(),
        }

    # EN_DESARROLLO activo
    restante = calcular_tiempo_restante_subtarea(subtarea, ahora=ahora)
    retraso = calcular_retraso_subtarea(subtarea, ahora=ahora)
    return {
        "activo": True,
        "pausado": False,
        "finalizado": False,
        "segundos_restantes": int(restante.total_seconds()),
        "con_retraso": retraso > timedelta(0),
        "segundos_retraso": int(retraso.total_seconds()),
        "tiempo_tomado_segundos": None,
        "incluye_sabado": incluye,
        "fecha_inicio": subtarea.fecha_inicio.isoformat() if subtarea.fecha_inicio else None,
        "fecha_fin": None,
        "servidor_ahora": ahora.isoformat(),
    }
