from datetime import date, time, timedelta

from django.core.cache import cache
from django.utils import timezone

from .models import CalendarioDia, TipoDia, TramoDia


def sembrar_calendario_pruebas():
    laborable, _ = TipoDia.objects.get_or_create(
        nombre="Prueba día laborable",
        defaults={"color": "#2563eb", "orden": 0, "activo": True},
    )
    if not laborable.tramos.exists():
        TramoDia.objects.create(
            tipo_dia=laborable,
            hora_inicio=time(9, 0),
            hora_fin=time(18, 0),
            orden=0,
        )

    sabado, _ = TipoDia.objects.get_or_create(
        nombre="Prueba sábado",
        defaults={"color": "#0ea5e9", "orden": 1, "activo": True},
    )
    if not sabado.tramos.exists():
        TramoDia.objects.create(
            tipo_dia=sabado,
            hora_inicio=time(9, 0),
            hora_fin=time(13, 0),
            orden=0,
        )

    hoy = timezone.localdate()
    inicio = min(date(2026, 1, 1), hoy - timedelta(days=500))
    fin = max(date(2027, 12, 31), hoy + timedelta(days=900))

    existentes = set(
        CalendarioDia.objects.filter(fecha__range=(inicio, fin))
        .values_list("fecha", flat=True)
    )
    filas = []
    cursor = inicio
    while cursor <= fin:
        if cursor not in existentes:
            dia_semana = cursor.weekday()
            if dia_semana < 5:
                filas.append(CalendarioDia(fecha=cursor, tipo_dia=laborable))
            elif dia_semana == 5:
                filas.append(CalendarioDia(fecha=cursor, tipo_dia=sabado))
        cursor += timedelta(days=1)

    if filas:
        CalendarioDia.objects.bulk_create(filas, batch_size=1000)
    cache.delete("calendario_laboral_overrides")


class CalendarioTestMixin:
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        sembrar_calendario_pruebas()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cache.delete("calendario_laboral_overrides")

    def _pre_setup(self):
        super()._pre_setup()
        cache.delete("calendario_laboral_overrides")
