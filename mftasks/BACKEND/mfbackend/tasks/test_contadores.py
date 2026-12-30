from datetime import datetime
from zoneinfo import ZoneInfo

from django.test import TestCase

from entidades.models import Campana, SubCampana
from usuarios.models import Equipo, User

from .models import Subtarea, Tarea, TareaLog
from .pruebas_calendario import CalendarioTestMixin
from .services.tiempo_laboral import (
    calcular_tiempo_util_tarea,
    obtener_contador_tarea,
)


class ContadorTareaContinuoTestCase(CalendarioTestMixin, TestCase):
    lima = ZoneInfo("America/Lima")

    def setUp(self):
        self.lider = User.objects.create_user(
            email="lider-contador@test.com",
            nombres="Lider",
            apellidos="Contador",
            password="segura-123",
        )
        self.equipo = Equipo.objects.create(
            nombre="Equipo Continuo",
            lider=self.lider,
        )
        campana = Campana.objects.create(
            nombre="Campana Cont",
            codigo="CAMP_CONT_T",
        )
        self.subcampana = SubCampana.objects.create(
            campana=campana,
            nombre="Sub Cont",
            codigo="SUB_CONT_T",
        )

    def _tarea(self, **kwargs):
        datos = {
            "asunto": "Tarea contador",
            "descripcion": "d",
            "equipo": self.equipo,
            "subcampana": self.subcampana,
            "estado": Tarea.Estado.EN_DESARROLLO,
            "fecha_inicio": datetime(2026, 9, 14, 9, 0, tzinfo=self.lima),
            "fecha_entrega_aproximada": datetime(
                2026, 9, 14, 11, 0, tzinfo=self.lima
            ),
        }
        datos.update(kwargs)
        return Tarea.objects.create(**datos)

    def _log_tarea(self, tarea, tipo, fecha, estado_nuevo=None):
        log = TareaLog.objects.create(
            tarea=tarea,
            tipo_evento=tipo,
            estado_nuevo=estado_nuevo,
        )
        TareaLog.objects.filter(pk=log.pk).update(fecha=fecha)
        return log

    def _log_subtarea(self, tarea, subtarea, tipo, fecha, estado_nuevo=None):
        log = TareaLog.objects.create(
            tarea=tarea,
            subtarea=subtarea,
            tipo_evento=tipo,
            estado_nuevo=estado_nuevo,
        )
        TareaLog.objects.filter(pk=log.pk).update(fecha=fecha)
        return log

    def _subtarea(self, tarea, descripcion, estado=Subtarea.Estado.EN_ESPERA):
        subtarea = Subtarea.objects.create(
            tarea=tarea,
            descripcion=descripcion,
            peso=1,
            estado=estado,
        )
        subtarea.asignados.set([self.lider])
        return subtarea

    def test_contador_no_se_reinicia_al_aparecer_primer_log_de_subtarea(self):
        inicio = datetime(2026, 9, 14, 9, 0, tzinfo=self.lima)
        tarea = self._tarea(fecha_inicio=inicio)
        self._log_tarea(
            tarea,
            TareaLog.TipoEvento.INICIO,
            inicio,
            estado_nuevo=Tarea.Estado.EN_DESARROLLO,
        )
        subtarea = self._subtarea(tarea, "Sub")

        antes = obtener_contador_tarea(
            tarea,
            ahora=datetime(2026, 9, 14, 9, 30, tzinfo=self.lima),
        )
        self.assertEqual(antes["tiempo_neto_segundos"], 30 * 60)
        self.assertEqual(antes["segundos_restantes"], 90 * 60)

        self._log_subtarea(
            tarea,
            subtarea,
            TareaLog.TipoEvento.INICIO,
            datetime(2026, 9, 14, 9, 30, tzinfo=self.lima),
            estado_nuevo=Subtarea.Estado.EN_DESARROLLO,
        )

        despues = obtener_contador_tarea(
            tarea,
            ahora=datetime(2026, 9, 14, 9, 40, tzinfo=self.lima),
        )
        self.assertEqual(despues["tiempo_neto_segundos"], 40 * 60)
        self.assertEqual(despues["segundos_restantes"], 80 * 60)

    def test_contador_sigue_avanzando_entre_subtareas_en_desarrollo(self):
        inicio = datetime(2026, 9, 14, 9, 0, tzinfo=self.lima)
        tarea = self._tarea(fecha_inicio=inicio)
        self._log_tarea(
            tarea,
            TareaLog.TipoEvento.INICIO,
            inicio,
            estado_nuevo=Tarea.Estado.EN_DESARROLLO,
        )

        sub_a = self._subtarea(tarea, "A", Subtarea.Estado.SOLUCIONADO)
        self._log_subtarea(
            tarea,
            sub_a,
            TareaLog.TipoEvento.INICIO,
            inicio,
            estado_nuevo=Subtarea.Estado.EN_DESARROLLO,
        )
        self._log_subtarea(
            tarea,
            sub_a,
            TareaLog.TipoEvento.FIN,
            datetime(2026, 9, 14, 9, 30, tzinfo=self.lima),
            estado_nuevo=Subtarea.Estado.SOLUCIONADO,
        )
        self._subtarea(tarea, "B", Subtarea.Estado.EN_ESPERA)

        contador = obtener_contador_tarea(
            tarea,
            ahora=datetime(2026, 9, 14, 9, 40, tzinfo=self.lima),
        )

        self.assertEqual(contador["tiempo_neto_segundos"], 40 * 60)
        self.assertEqual(contador["segundos_restantes"], 80 * 60)

    def test_logs_no_desarrollo_no_reinician_ni_desactivan_fallback(self):
        inicio = datetime(2026, 9, 14, 9, 0, tzinfo=self.lima)
        tarea = self._tarea(fecha_inicio=inicio)
        subtarea = self._subtarea(tarea, "Sub")
        self._log_subtarea(
            tarea,
            subtarea,
            TareaLog.TipoEvento.CAMBIO_NOMBRE_SUBTAREA,
            datetime(2026, 9, 14, 9, 20, tzinfo=self.lima),
        )

        contador = obtener_contador_tarea(
            tarea,
            ahora=datetime(2026, 9, 14, 9, 30, tzinfo=self.lima),
        )

        self.assertEqual(contador["tiempo_neto_segundos"], 30 * 60)
        self.assertEqual(contador["segundos_restantes"], 90 * 60)

    def test_standby_global_excluye_pausa_y_continua_al_reanudar(self):
        inicio = datetime(2026, 9, 14, 9, 0, tzinfo=self.lima)
        tarea = self._tarea(fecha_inicio=inicio)
        self._log_tarea(
            tarea,
            TareaLog.TipoEvento.INICIO,
            inicio,
            estado_nuevo=Tarea.Estado.EN_DESARROLLO,
        )
        self._log_tarea(
            tarea,
            TareaLog.TipoEvento.STANDBY_INICIO,
            datetime(2026, 9, 14, 9, 20, tzinfo=self.lima),
            estado_nuevo=Tarea.Estado.STAND_BY,
        )
        self._log_tarea(
            tarea,
            TareaLog.TipoEvento.STANDBY_FIN,
            datetime(2026, 9, 14, 9, 40, tzinfo=self.lima),
            estado_nuevo=Tarea.Estado.EN_DESARROLLO,
        )

        contador = obtener_contador_tarea(
            tarea,
            ahora=datetime(2026, 9, 14, 10, 0, tzinfo=self.lima),
        )

        self.assertEqual(contador["tiempo_neto_segundos"], 40 * 60)
        self.assertEqual(contador["segundos_restantes"], 80 * 60)

    def test_ciclos_de_reapertura_excluyen_espera(self):
        inicio = datetime(2026, 9, 14, 9, 0, tzinfo=self.lima)
        cierre = datetime(2026, 9, 14, 10, 0, tzinfo=self.lima)
        reapertura = datetime(2026, 9, 14, 15, 0, tzinfo=self.lima)
        tarea = self._tarea(
            fecha_inicio=inicio,
            fecha_entrega_base=datetime(2026, 9, 14, 17, 0, tzinfo=self.lima),
        )
        self._log_tarea(
            tarea,
            TareaLog.TipoEvento.INICIO,
            inicio,
            estado_nuevo=Tarea.Estado.EN_DESARROLLO,
        )
        self._log_tarea(tarea, TareaLog.TipoEvento.CIERRE, cierre)
        self._log_tarea(
            tarea,
            TareaLog.TipoEvento.SOLICITUD_REAPERTURA,
            cierre,
            estado_nuevo=Tarea.Estado.REAPERTURA_PENDIENTE,
        )
        self._log_tarea(
            tarea,
            TareaLog.TipoEvento.REAPERTURA,
            reapertura,
            estado_nuevo=Tarea.Estado.EN_DESARROLLO,
        )

        contador = obtener_contador_tarea(
            tarea,
            ahora=datetime(2026, 9, 14, 16, 0, tzinfo=self.lima),
        )

        self.assertEqual(contador["tiempo_neto_segundos"], 2 * 3600)
        self.assertEqual(contador["segundos_restantes"], 6 * 3600)

    def test_tiempo_util_es_continuo_en_desarrollo(self):
        inicio = datetime(2026, 9, 14, 9, 0, tzinfo=self.lima)
        tarea = self._tarea(fecha_inicio=inicio)
        self._log_tarea(
            tarea,
            TareaLog.TipoEvento.INICIO,
            inicio,
            estado_nuevo=Tarea.Estado.EN_DESARROLLO,
        )

        util = calcular_tiempo_util_tarea(
            tarea,
            fecha_fin=datetime(2026, 9, 14, 9, 25, tzinfo=self.lima),
        )

        self.assertEqual(util.total_seconds(), 25 * 60)
