import tempfile
from datetime import date, datetime, time, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import render_to_string
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from entidades.models import Campana, PermisoCampana, SubCampana
from usuarios.models import (
    Equipo,
    EquipoMiembro,
    Nivel,
    User,
    UserNivel,
)

from .pruebas_calendario import CalendarioTestMixin
from .models import (
    AprobacionTarea,
    CalendarioDia,
    ConfiguracionAprobacion,
    ConfiguracionCorreo,
    Feriado,
    Prioridad,
    Subtarea,
    Tarea,
    TareaLog,
    TipoDia,
    TramoDia,
)
from .services.tiempo_laboral import (
    calcular_tiempo_bruto_tarea,
    calcular_tiempo_laboral,
    calcular_tiempo_planificado_tarea,
    calcular_tiempo_tomado_tarea,
    calcular_tiempo_util_tarea,
    sumar_tiempo_laboral,
    validar_fecha_laboral,
)


def _crear_usuario(email, nombres="X", apellidos="Y"):
    return User.objects.create_user(
        email=email,
        nombres=nombres,
        apellidos=apellidos,
        password="segura-123",
    )


def _asignar_rol(user, nombre):
    jerarquia = {
        "GERENTE": None,
        "SUBGERENTE": "GERENTE",
        "JEFE": "SUBGERENTE",
        "COORDINADOR": "JEFE",
        "GTR": "JEFE",
        "MIEMBRO": "GTR",
        "SUPERVISOR": "JEFE",
    }
    def _obtener_nivel(valor):
        existente = Nivel.objects.filter(nombre__iexact=valor).first()
        if existente is not None:
            return existente
        es_admin_nivel = valor.lower() == "administrador"
        es_cliente = valor.upper() == "CLIENTE"
        superior_nombre = jerarquia.get(valor.upper())
        superior = (
            _obtener_nivel(superior_nombre) if superior_nombre else None
        )
        return Nivel.objects.create(
            nombre=valor,
            es_sistema=es_admin_nivel,
            superior=superior,
            puede_liderar=(
                not es_admin_nivel
                and valor.upper() not in ("MIEMBRO", "CLIENTE")
            ),
            puede_crear_solicitudes=es_cliente,
        )

    es_admin = nombre.lower() == "administrador"
    es_cliente = nombre.upper() == "CLIENTE"
    nivel = _obtener_nivel(nombre)
    if es_admin:
        user.tipo_usuario = "ADMINISTRADOR"
        user.save(update_fields=["tipo_usuario"])
    elif es_cliente:
        user.tipo_usuario = "COLABORADOR"
        user.save(update_fields=["tipo_usuario"])
        if not nivel.puede_crear_solicitudes:
            nivel.puede_crear_solicitudes = True
            nivel.save(update_fields=["puede_crear_solicitudes"])
    return UserNivel.objects.get_or_create(usuario=user, nivel=nivel)


class TareaFlujoTestCase(CalendarioTestMixin, APITestCase):

    def setUp(self):

        self.admin = _crear_usuario("admin@empresa.com")
        _asignar_rol(self.admin, "Administrador")

        self.lider1 = _crear_usuario("lider1@empresa.com")
        self.asignador1 = _crear_usuario("asignador1@empresa.com")
        _asignar_rol(self.asignador1, "ASIGNADOR")
        self.miembro1 = _crear_usuario("miembro1@empresa.com")

        self.lider2 = _crear_usuario("lider2@empresa.com")

        self.campana = Campana.objects.create(nombre="Campana Test", codigo="CAMP_TEST")
        self.subcampana = SubCampana.objects.create(campana=self.campana, nombre="Sub Test", codigo="SUB_TEST")

        self.equipo1 = Equipo.objects.create(
            nombre="Equipo 1",
            lider=self.lider1,
        )

        EquipoMiembro.objects.create(
            equipo=self.equipo1,
            usuario=self.asignador1,
        )

        EquipoMiembro.objects.create(
            equipo=self.equipo1,
            usuario=self.miembro1,
        )

        self.equipo2 = Equipo.objects.create(
            nombre="Equipo 2",
            lider=self.lider2,
        )

        self.tarea1 = Tarea.objects.create(
            asunto="Solicitud 1",
            descripcion="d1",
            subcampana=self.subcampana,
            estado=Tarea.Estado.EN_ESPERA_SUPERIORES,
            equipo=self.equipo1,
        )

        self.tarea2 = Tarea.objects.create(
            asunto="Solicitud 2",
            descripcion="d2",
            subcampana=self.subcampana,
            estado=Tarea.Estado.EN_ESPERA_SUPERIORES,
            equipo=self.equipo2,
        )

    def _fecha_laboral_valida(self, hora=10):
        base = timezone.localtime(timezone.now())

        for offset in range(6):
            candidata = (base + timedelta(days=offset)).replace(
                hour=hora,
                minute=0,
                second=0,
                microsecond=0,
            )

            if validar_fecha_laboral(candidata) is None:
                return candidata

        raise AssertionError("No se encontró una fecha laboral válida.")

    def test_miembro_ve_solo_su_equipo(self):

        self.client.force_authenticate(user=self.miembro1)

        res = self.client.get(reverse("task-list"))

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        ids = {t["id"] for t in res.data}
        self.assertEqual(ids, {self.tarea1.id})

    def test_admin_ve_todo(self):

        self.client.force_authenticate(user=self.admin)

        res = self.client.get(reverse("task-list"))

        ids = {t["id"] for t in res.data}
        self.assertEqual(ids, {self.tarea1.id, self.tarea2.id})

    def test_no_miembro_no_puede_acceder_a_tarea(self):

        self.client.force_authenticate(user=self.miembro1)

        res = self.client.get(
            reverse("task-detail", args=[self.tarea2.id])
        )

        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_iniciar_requiere_subtareas_del_equipo(self):

        self.tarea1.estado = Tarea.Estado.APROBADO
        self.tarea1.save()

        self.client.force_authenticate(user=self.admin)

        fecha_inicio = self._fecha_laboral_valida(10)
        fecha_entrega = fecha_inicio.replace(hour=11)

        payload = {
            "fecha_inicio": fecha_inicio.isoformat(),
            "fecha_entrega_aproximada": fecha_entrega.isoformat(),
            "prioridad": "ALTA",
            "subtareas": [
                {
                    "descripcion": "Revisar",
                    "asignados": [self.miembro1.id],
                    "peso": 5,
                }
            ],
        }

        res = self.client.post(
            reverse("task-iniciar", args=[self.tarea1.id]),
            payload,
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_200_OK)

        self.tarea1.refresh_from_db()

        self.assertIn(
            self.tarea1.estado,
            (Tarea.Estado.EN_DESARROLLO, Tarea.Estado.APROBADO),
        )
        self.assertEqual(
            Subtarea.objects.filter(tarea=self.tarea1).count(),
            1,
        )

    def test_empezar_subtarea_anticipada_promueve_tarea(self):

        ahora = timezone.localtime(timezone.now())
        self.tarea1.estado = Tarea.Estado.APROBADO
        self.tarea1.fecha_inicio = ahora + timedelta(hours=2)
        self.tarea1.fecha_entrega_aproximada = ahora + timedelta(days=2)
        self.tarea1.save()

        subtarea = Subtarea.objects.create(
            tarea=self.tarea1,
            descripcion="Inicio anticipado",
            peso=1,
        )
        subtarea.asignados.set([self.miembro1])

        self.client.force_authenticate(user=self.miembro1)

        res = self.client.post(
            reverse(
                "task-empezar-subtarea",
                args=[self.tarea1.id, subtarea.id],
            ),
        )

        self.assertEqual(res.status_code, status.HTTP_200_OK)

        subtarea.refresh_from_db()
        self.tarea1.refresh_from_db()

        self.assertEqual(subtarea.estado, Subtarea.Estado.EN_DESARROLLO)
        self.assertIsNotNone(subtarea.fecha_inicio)
        self.assertEqual(self.tarea1.estado, Tarea.Estado.EN_DESARROLLO)

    def test_iniciar_rechaza_asignado_fuera_del_equipo(self):

        self.tarea1.estado = Tarea.Estado.APROBADO
        self.tarea1.save()

        self.client.force_authenticate(user=self.admin)

        fecha_inicio = self._fecha_laboral_valida(10)
        fecha_entrega = fecha_inicio.replace(hour=11)

        payload = {
            "fecha_inicio": fecha_inicio.isoformat(),
            "fecha_entrega_aproximada": fecha_entrega.isoformat(),
            "prioridad": "ALTA",
            "subtareas": [
                {
                    "descripcion": "Revisar",
                    "asignados": [self.lider2.id],
                    "peso": 5,
                }
            ],
        }

        res = self.client.post(
            reverse("task-iniciar", args=[self.tarea1.id]),
            payload,
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("miembro", res.data["detail"].lower())

    def test_iniciar_rechaza_horas_fuera_del_horario(self):
        self.tarea1.estado = Tarea.Estado.APROBADO
        self.tarea1.save()

        self.client.force_authenticate(user=self.admin)

        fecha_inicio = self._fecha_laboral_valida(10).replace(hour=3)
        fecha_entrega = fecha_inicio.replace(hour=4)

        payload = {
            "fecha_inicio": fecha_inicio.isoformat(),
            "fecha_entrega_aproximada": fecha_entrega.isoformat(),
            "prioridad": "ALTA",
            "subtareas": [
                {
                    "descripcion": "Revisar",
                    "asignados": [self.miembro1.id],
                    "peso": 5,
                }
            ],
        }

        res = self.client.post(
            reverse("task-iniciar", args=[self.tarea1.id]),
            payload,
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("horario laboral", res.data["detail"].lower())

    def test_iniciar_solo_aprobada(self):

        self.client.force_authenticate(user=self.admin)

        res = self.client.post(
            reverse("task-iniciar", args=[self.tarea1.id]),
            {},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_agregar_subtarea(self):

        self.tarea1.estado = Tarea.Estado.EN_DESARROLLO
        self.tarea1.save()

        self.client.force_authenticate(user=self.lider1)

        res = self.client.post(
            reverse("task-agregar-subtarea", args=[self.tarea1.id]),
            {
                "descripcion": "Nueva",
                "asignados": [self.miembro1.id],
                "peso": 3,
            },
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_201_CREATED)

    def test_eliminar_dependencia_subtarea(self):
        from .models import DependenciaSubtarea

        self.tarea1.estado = Tarea.Estado.EN_DESARROLLO
        self.tarea1.save()
        bloqueada = Subtarea.objects.create(
            tarea=self.tarea1,
            descripcion="Bloqueada",
            peso=1,
            estado=Subtarea.Estado.EN_ESPERA,
        )
        bloqueada.asignados.set([self.miembro1])
        bloqueadora = Subtarea.objects.create(
            tarea=self.tarea1,
            descripcion="Bloqueadora",
            peso=1,
            estado=Subtarea.Estado.SOLUCIONADO,
        )
        bloqueadora.asignados.set([self.miembro1])
        DependenciaSubtarea.objects.create(
            bloqueada=bloqueada,
            bloqueadora=bloqueadora,
        )

        self.client.force_authenticate(user=self.lider1)
        res = self.client.delete(
            reverse(
                "task-eliminar-dependencia-subtarea",
                args=[self.tarea1.id, bloqueada.id, bloqueadora.id],
            )
        )

        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(
            DependenciaSubtarea.objects.filter(
                bloqueada=bloqueada,
                bloqueadora=bloqueadora,
            ).exists()
        )

    def test_crear_ignora_activo_false(self):
        # El campo activo es de solo lectura: un payload con activo=False no debe
        # crear la solicitud inactiva.
        solicitante = _crear_usuario("solicitante-activo@empresa.com")
        _asignar_rol(solicitante, "CLIENTE")
        PermisoCampana.objects.create(
            usuario=solicitante,
            subcampana=self.subcampana,
        )
        PermisoCampana.objects.create(
            usuario=self.equipo1.lider,
            subcampana=self.subcampana,
        )
        self.client.force_authenticate(user=solicitante)

        res = self.client.post(
            reverse("task-list"),
            {
                "asunto": "X",
                "descripcion": "x",
                "tipo_solicitud": "REPORTE",
                "subcampana": self.subcampana.id,
                "equipo": self.equipo1.id,
                "activo": False,
            },
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        tarea = Tarea.objects.get(id=res.data["id"])
        self.assertTrue(tarea.activo)

    def test_admin_no_crea_solicitud(self):
        self.client.force_authenticate(user=self.admin)

        res = self.client.post(
            reverse("task-list"),
            {
                "asunto": "X",
                "descripcion": "x",
                "tipo_solicitud": "REPORTE",
                "subcampana": self.subcampana.id,
                "equipo": self.equipo1.id,
            },
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_no_accede_a_mis_solicitudes(self):
        self.client.force_authenticate(user=self.admin)

        res = self.client.get(
            reverse("task-list"),
            {"mis_solicitudes": "1"},
        )

        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_crear_solo_admin(self):

        self.client.force_authenticate(user=self.asignador1)

        res = self.client.post(
            reverse("task-list"),
            {
                "asunto": "X",
                "descripcion": "x",
                "subcampana": self.subcampana.id,
                "equipo": self.equipo1.id,
            },
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def _payload_iniciar(self, asignados, prioridad="ALTA"):
        fecha_inicio = self._fecha_laboral_valida(10)
        fecha_entrega = fecha_inicio.replace(hour=11)
        payload = {
            "fecha_inicio": fecha_inicio.isoformat(),
            "fecha_entrega_aproximada": fecha_entrega.isoformat(),
            "subtareas": [
                {
                    "descripcion": "Revisar",
                    "asignados": asignados,
                    "peso": 5,
                }
            ],
        }
        if prioridad is not None:
            payload["prioridad"] = prioridad
        return payload

    def test_iniciar_exige_prioridad(self):
        Prioridad.objects.get_or_create(
            codigo="ALTA", defaults={"nombre": "Alta", "orden": 3}
        )
        self.tarea1.estado = Tarea.Estado.APROBADO
        self.tarea1.save()
        self.client.force_authenticate(user=self.admin)

        res = self.client.post(
            reverse("task-iniciar", args=[self.tarea1.id]),
            self._payload_iniciar([self.miembro1.id], prioridad=None),
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("prioridad", res.data["detail"].lower())

    def test_iniciar_guarda_prioridad_y_multiples_asignados(self):
        prioridad, _ = Prioridad.objects.get_or_create(
            codigo="ALTA", defaults={"nombre": "Alta", "orden": 3}
        )
        miembro2 = _crear_usuario("miembro2@empresa.com")
        EquipoMiembro.objects.create(equipo=self.equipo1, usuario=miembro2)
        self.tarea1.estado = Tarea.Estado.APROBADO
        self.tarea1.save()
        self.client.force_authenticate(user=self.admin)

        res = self.client.post(
            reverse("task-iniciar", args=[self.tarea1.id]),
            self._payload_iniciar([self.miembro1.id, miembro2.id], "ALTA"),
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.tarea1.refresh_from_db()
        self.assertEqual(self.tarea1.prioridad_id, prioridad.id)
        subtarea = Subtarea.objects.get(tarea=self.tarea1)
        self.assertEqual(
            set(subtarea.asignados.values_list("id", flat=True)),
            {self.miembro1.id, miembro2.id},
        )
        self.assertTrue(
            TareaLog.objects.filter(
                tarea=self.tarea1,
                tipo_evento=TareaLog.TipoEvento.CAMBIO_PRIORIDAD,
            ).exists()
        )

    def test_cualquiera_asignado_empezar_y_completar(self):
        miembro2 = _crear_usuario("miembro2@empresa.com")
        EquipoMiembro.objects.create(equipo=self.equipo1, usuario=miembro2)
        self.tarea1.estado = Tarea.Estado.EN_DESARROLLO
        self.tarea1.save(update_fields=["estado"])
        subtarea = Subtarea.objects.create(
            tarea=self.tarea1,
            descripcion="Compartida",
            peso=1,
            estado=Subtarea.Estado.EN_ESPERA,
        )
        subtarea.asignados.set([self.miembro1, miembro2])

        self.client.force_authenticate(user=miembro2)
        res = self.client.post(
            reverse(
                "task-empezar-subtarea",
                args=[self.tarea1.id, subtarea.id],
            )
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

        self.client.force_authenticate(user=self.miembro1)
        res = self.client.post(
            reverse(
                "task-completar-subtarea",
                args=[self.tarea1.id, subtarea.id],
            )
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

    def test_agregar_y_quitar_asignado_subtarea(self):
        miembro2 = _crear_usuario("miembro2@empresa.com")
        EquipoMiembro.objects.create(equipo=self.equipo1, usuario=miembro2)
        self.tarea1.estado = Tarea.Estado.EN_DESARROLLO
        self.tarea1.save(update_fields=["estado"])
        subtarea = Subtarea.objects.create(
            tarea=self.tarea1,
            descripcion="Compartida",
            peso=1,
        )
        subtarea.asignados.set([self.miembro1])
        self.client.force_authenticate(user=self.lider1)

        url_agregar = (
            f"/api/tasks/tasks/{self.tarea1.id}/subtareas/{subtarea.id}/asignados/agregar/"
        )
        url_quitar = (
            f"/api/tasks/tasks/{self.tarea1.id}/subtareas/{subtarea.id}/asignados/quitar/"
        )

        res = self.client.post(url_agregar, {"usuario": miembro2.id}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(
            set(subtarea.asignados.values_list("id", flat=True)),
            {self.miembro1.id, miembro2.id},
        )

        res = self.client.post(url_agregar, {"usuario": miembro2.id}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        res = self.client.post(url_quitar, {"usuario": miembro2.id}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

        res = self.client.post(url_quitar, {"usuario": self.miembro1.id}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            list(subtarea.asignados.values_list("id", flat=True)),
            [self.miembro1.id],
        )

    def test_cambiar_prioridad_desde_asignaciones(self):
        prioridad, _ = Prioridad.objects.get_or_create(
            codigo="ALTA", defaults={"nombre": "Alta", "orden": 3}
        )
        self.tarea1.estado = Tarea.Estado.EN_DESARROLLO
        self.tarea1.save(update_fields=["estado"])
        self.client.force_authenticate(user=self.lider1)

        res = self.client.post(
            f"/api/tasks/tasks/{self.tarea1.id}/prioridad/",
            {"prioridad": "ALTA"},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.tarea1.refresh_from_db()
        self.assertEqual(self.tarea1.prioridad_id, prioridad.id)
        self.assertTrue(
            TareaLog.objects.filter(
                tarea=self.tarea1,
                tipo_evento=TareaLog.TipoEvento.CAMBIO_PRIORIDAD,
            ).exists()
        )


class TiempoLaboralTestCase(CalendarioTestMixin, TestCase):
    """El horario laboral debe evaluarse en America/Lima (no UTC)."""

    lima = ZoneInfo("America/Lima")

    def test_lunes_a_viernes_9_18_cuenta(self):
        inicio = datetime(2026, 9, 14, 10, 0, tzinfo=self.lima)  # lunes
        fin = datetime(2026, 9, 14, 11, 0, tzinfo=self.lima)
        self.assertEqual(calcular_tiempo_laboral(inicio, fin), timedelta(hours=1))

    def test_mismo_instante_en_utc_da_igual(self):
        inicio = datetime(2026, 9, 14, 10, 0, tzinfo=self.lima)
        fin = datetime(2026, 9, 14, 11, 0, tzinfo=self.lima)
        self.assertEqual(
            calcular_tiempo_laboral(
                inicio.astimezone(timezone.utc), fin.astimezone(timezone.utc)
            ),
            timedelta(hours=1),
        )

    def test_fuera_de_jornada_no_cuenta(self):
        inicio = datetime(2026, 9, 14, 19, 0, tzinfo=self.lima)
        fin = datetime(2026, 9, 14, 20, 0, tzinfo=self.lima)
        self.assertEqual(calcular_tiempo_laboral(inicio, fin), timedelta(0))

    def test_sabado_siempre_cuenta(self):
        inicio = datetime(2026, 9, 19, 10, 0, tzinfo=self.lima)  # sábado
        fin = datetime(2026, 9, 19, 11, 0, tzinfo=self.lima)
        self.assertEqual(calcular_tiempo_laboral(inicio, fin), timedelta(hours=1))

    def test_sabado_fuera_de_jornada_no_cuenta(self):
        inicio = datetime(2026, 9, 19, 14, 0, tzinfo=self.lima)  # sábado 14:00
        fin = datetime(2026, 9, 19, 15, 0, tzinfo=self.lima)
        self.assertEqual(calcular_tiempo_laboral(inicio, fin), timedelta(0))

    def test_domingo_nunca_cuenta(self):
        inicio = datetime(2026, 9, 20, 10, 0, tzinfo=self.lima)  # domingo
        fin = datetime(2026, 9, 20, 11, 0, tzinfo=self.lima)
        self.assertEqual(calcular_tiempo_laboral(inicio, fin), timedelta(0))
        # tampoco de madrugada ni con cualquier flag
        madrugada_i = datetime(2026, 9, 20, 2, 0, tzinfo=self.lima)
        madrugada_f = datetime(2026, 9, 20, 2, 30, tzinfo=self.lima)
        self.assertEqual(
            calcular_tiempo_laboral(madrugada_i, madrugada_f, incluye_sabado=True),
            timedelta(0),
        )

    def test_sumar_tiempo_laboral_dentro_de_jornada(self):
        base = datetime(2026, 9, 14, 10, 0, tzinfo=self.lima)  # lunes
        self.assertEqual(
            sumar_tiempo_laboral(base, timedelta(hours=3)),
            datetime(2026, 9, 14, 13, 0, tzinfo=self.lima),
        )

    def test_sumar_tiempo_laboral_cruza_fin_de_jornada(self):
        # viernes 17:00 + 2h laborales -> sábado 10:00 (sábado 9-13 cuenta)
        base = datetime(2026, 9, 18, 17, 0, tzinfo=self.lima)  # viernes
        res = sumar_tiempo_laboral(base, timedelta(hours=2))
        self.assertEqual(res, datetime(2026, 9, 19, 10, 0, tzinfo=self.lima))


class TiempoTomadoReaperturaTestCase(CalendarioTestMixin, TestCase):
    """El tiempo tomado debe acumular los ciclos reales de trabajo."""

    lima = ZoneInfo("America/Lima")

    def setUp(self):
        cache.delete("calendario_laboral_overrides")
        self.lider = _crear_usuario("lider-tiempo@empresa.com")
        self.equipo = Equipo.objects.create(
            nombre="Equipo Tiempo",
            lider=self.lider,
        )

    def tearDown(self):
        cache.delete("calendario_laboral_overrides")

    def _tarea(self, **kwargs):
        datos = {
            "asunto": "Solicitud de prueba",
            "descripcion": "d",
            "equipo": self.equipo,
            "estado": Tarea.Estado.SOLUCIONADO,
        }
        datos.update(kwargs)
        return Tarea.objects.create(**datos)

    def _subtarea(self, tarea, descripcion, inicio=None, fin=None):
        subtarea = Subtarea.objects.create(
            tarea=tarea,
            descripcion=descripcion,
            peso=1,
            estado=Subtarea.Estado.SOLUCIONADO,
            fecha_inicio=inicio,
            fecha_fin=fin,
        )
        subtarea.asignados.set([self.lider])
        return subtarea

    def _log(self, tarea, subtarea, tipo, fecha):
        log = TareaLog.objects.create(
            tarea=tarea,
            subtarea=subtarea,
            tipo_evento=tipo,
        )
        TareaLog.objects.filter(pk=log.pk).update(fecha=fecha)

    def test_suma_ciclos_de_reapertura_y_excluye_espera(self):
        inicio_ciclo_1 = datetime(2026, 9, 14, 10, 0, tzinfo=self.lima)
        fin_ciclo_1 = datetime(2026, 9, 14, 10, 30, tzinfo=self.lima)
        inicio_ciclo_2 = datetime(2026, 9, 14, 11, 0, tzinfo=self.lima)
        fin_ciclo_2 = datetime(2026, 9, 14, 11, 20, tzinfo=self.lima)

        tarea = self._tarea(
            fecha_inicio=inicio_ciclo_1,
            fecha_solucion=fin_ciclo_2,
        )
        sub_1 = self._subtarea(
            tarea, "Trabajo original", inicio_ciclo_1, fin_ciclo_1
        )
        sub_2 = self._subtarea(
            tarea, "Trabajo de reapertura", inicio_ciclo_2, fin_ciclo_2
        )
        self._log(tarea, sub_1, TareaLog.TipoEvento.INICIO, inicio_ciclo_1)
        self._log(tarea, sub_1, TareaLog.TipoEvento.FIN, fin_ciclo_1)
        self._log(tarea, sub_2, TareaLog.TipoEvento.INICIO, inicio_ciclo_2)
        self._log(tarea, sub_2, TareaLog.TipoEvento.FIN, fin_ciclo_2)

        self.assertEqual(
            calcular_tiempo_tomado_tarea(tarea),
            timedelta(minutes=50),
        )

    def test_subtareas_paralelas_solapadas_cuentan_una_vez(self):
        inicio_1 = datetime(2026, 9, 14, 10, 0, tzinfo=self.lima)
        fin_1 = datetime(2026, 9, 14, 10, 30, tzinfo=self.lima)
        inicio_2 = datetime(2026, 9, 14, 10, 15, tzinfo=self.lima)
        fin_2 = datetime(2026, 9, 14, 10, 45, tzinfo=self.lima)

        tarea = self._tarea(fecha_inicio=inicio_1, fecha_solucion=fin_2)
        sub_1 = self._subtarea(tarea, "Paralela 1", inicio_1, fin_1)
        sub_2 = self._subtarea(tarea, "Paralela 2", inicio_2, fin_2)
        self._log(tarea, sub_1, TareaLog.TipoEvento.INICIO, inicio_1)
        self._log(tarea, sub_1, TareaLog.TipoEvento.FIN, fin_1)
        self._log(tarea, sub_2, TareaLog.TipoEvento.INICIO, inicio_2)
        self._log(tarea, sub_2, TareaLog.TipoEvento.FIN, fin_2)

        self.assertEqual(
            calcular_tiempo_tomado_tarea(tarea),
            timedelta(minutes=45),
        )

    def test_trabajo_fuera_de_horario_devuelve_cero(self):
        inicio = datetime(2026, 9, 14, 19, 0, tzinfo=self.lima)
        fin = datetime(2026, 9, 14, 19, 30, tzinfo=self.lima)
        tarea = self._tarea(fecha_inicio=inicio, fecha_solucion=fin)
        sub = self._subtarea(tarea, "Fuera de horario", inicio, fin)
        self._log(tarea, sub, TareaLog.TipoEvento.INICIO, inicio)
        self._log(tarea, sub, TareaLog.TipoEvento.FIN, fin)

        self.assertEqual(calcular_tiempo_tomado_tarea(tarea), timedelta(0))

    def test_fallback_sin_logs_usa_fecha_inicio_y_solucion(self):
        inicio = datetime(2026, 9, 14, 10, 0, tzinfo=self.lima)
        fin = datetime(2026, 9, 14, 10, 30, tzinfo=self.lima)
        tarea = self._tarea(fecha_inicio=inicio, fecha_solucion=fin)

        self.assertEqual(
            calcular_tiempo_tomado_tarea(tarea),
            timedelta(minutes=30),
        )


    def test_neto_excluye_standby_sin_duplicar_y_bruto_lo_incluye(self):
        inicio = datetime(2026, 9, 14, 9, 0, tzinfo=self.lima)
        standby_inicio = datetime(2026, 9, 14, 10, 0, tzinfo=self.lima)
        standby_fin = datetime(2026, 9, 14, 11, 0, tzinfo=self.lima)
        reanuda = datetime(2026, 9, 14, 11, 30, tzinfo=self.lima)
        fin = datetime(2026, 9, 14, 12, 0, tzinfo=self.lima)

        tarea = self._tarea(fecha_inicio=inicio, fecha_solucion=fin)
        sub = self._subtarea(tarea, "Con pausa", inicio, fin)
        self._log(tarea, sub, TareaLog.TipoEvento.INICIO, inicio)
        self._log(tarea, sub, TareaLog.TipoEvento.STANDBY_INICIO, standby_inicio)
        self._log(tarea, sub, TareaLog.TipoEvento.STANDBY_FIN, standby_fin)
        self._log(tarea, sub, TareaLog.TipoEvento.INICIO, reanuda)
        self._log(tarea, sub, TareaLog.TipoEvento.FIN, fin)

        self.assertEqual(
            calcular_tiempo_tomado_tarea(tarea),
            timedelta(hours=1, minutes=30),
        )
        self.assertEqual(
            calcular_tiempo_bruto_tarea(tarea),
            timedelta(hours=3),
        )

    def test_contador_activo_continua_tras_reapertura_sin_incluir_espera(self):
        from .services.tiempo_laboral import obtener_contador_tarea

        inicio_1 = datetime(2026, 9, 14, 9, 0, tzinfo=self.lima)
        fin_1 = datetime(2026, 9, 14, 10, 0, tzinfo=self.lima)
        inicio_2 = datetime(2026, 9, 14, 15, 0, tzinfo=self.lima)
        ahora = datetime(2026, 9, 14, 16, 0, tzinfo=self.lima)

        tarea = self._tarea(
            estado=Tarea.Estado.EN_DESARROLLO,
            fecha_inicio=inicio_1,
            fecha_entrega_base=datetime(2026, 9, 14, 17, 0, tzinfo=self.lima),
            fecha_entrega_aproximada=datetime(2026, 9, 14, 17, 0, tzinfo=self.lima),
            fecha_solucion=None,
        )
        sub = Subtarea.objects.create(
            tarea=tarea,
            descripcion="Ciclo reabierto",
            peso=1,
            estado=Subtarea.Estado.EN_DESARROLLO,
            fecha_inicio=inicio_2,
        )
        sub.asignados.set([self.lider])
        self._log(tarea, sub, TareaLog.TipoEvento.INICIO, inicio_1)
        self._log(tarea, sub, TareaLog.TipoEvento.FIN, fin_1)
        self._log(tarea, sub, TareaLog.TipoEvento.INICIO, inicio_2)

        contador = obtener_contador_tarea(tarea, ahora=ahora)
        # Neto: 9-10 (1h) + 15-16 (1h) = 2h. Espera 10-15 excluida.
        self.assertEqual(contador["tiempo_neto_segundos"], 2 * 3600)
        # Bruto laboral: 9-16 = 7h.
        self.assertEqual(contador["tiempo_bruto_segundos"], 7 * 3600)
        self.assertEqual(contador["segundos_restantes"], 6 * 3600)

    def test_aprobar_reapertura_conserva_restante_y_suma_extension(self):
        from unittest.mock import patch

        from .services.confirmacion import aprobar_reapertura

        lima = self.lima
        inicio = datetime(2026, 9, 14, 9, 0, tzinfo=lima)
        entrega_anterior = datetime(2026, 9, 14, 17, 0, tzinfo=lima)
        ahora = datetime(2026, 9, 14, 12, 0, tzinfo=lima)
        nueva_entrega = datetime(2026, 9, 15, 17, 0, tzinfo=lima)

        tarea = self._tarea(
            estado=Tarea.Estado.REAPERTURA_PENDIENTE,
            fecha_inicio=inicio,
            fecha_entrega_aproximada=entrega_anterior,
            fecha_solucion=None,
            reaperturas_cliente=0,
            reaperturas_permitidas_snapshot=2,
        )

        with patch("tasks.services.confirmacion._ahora", return_value=ahora):
            actualizada = aprobar_reapertura(
                tarea,
                self.lider,
                2,
                subtareas_nuevas=[
                    {
                        "descripcion": "Corrección",
                        "asignados": [self.lider.id],
                        "peso": 1,
                    }
                ],
                fecha_entrega_aproximada=nueva_entrega,
            )

        self.assertEqual(actualizada.fecha_entrega_base, entrega_anterior)
        # Extensión: lunes 17:00 -> martes 17:00 = 9h laborales (1h + 8h).
        self.assertEqual(actualizada.extension_reapertura_segundos, 9 * 3600)
        # Plan base 8h + extensión 9h = 17h.
        self.assertEqual(
            calcular_tiempo_planificado_tarea(actualizada),
            timedelta(hours=17),
        )


class HorarioConfigurableTestCase(CalendarioTestMixin, TestCase):
    lima = ZoneInfo("America/Lima")

    def setUp(self):
        cache.delete("calendario_laboral_overrides")

    def tearDown(self):
        cache.delete("calendario_laboral_overrides")

    def _tipo(self, nombre, tramos):
        tipo = TipoDia.objects.create(nombre=nombre, color="#2563eb")
        for orden, (inicio, fin) in enumerate(tramos):
            TramoDia.objects.create(
                tipo_dia=tipo,
                hora_inicio=inicio,
                hora_fin=fin,
                orden=orden,
            )
        return tipo

    def test_cambio_en_bd_se_refleja_por_fecha(self):
        cache.delete("calendario_laboral_overrides")
        inicio = datetime(2026, 9, 14, 10, 0, tzinfo=self.lima)
        fin = datetime(2026, 9, 14, 11, 0, tzinfo=self.lima)
        self.assertEqual(calcular_tiempo_laboral(inicio, fin), timedelta(hours=1))

        tipo_no_laborable = self._tipo("Feriado prueba", [])
        CalendarioDia.objects.update_or_create(
            fecha=date(2026, 9, 14),
            defaults={"tipo_dia": tipo_no_laborable},
        )
        self.assertEqual(calcular_tiempo_laboral(inicio, fin), timedelta(0))

    def test_dia_sin_configurar_no_es_laborable(self):
        CalendarioDia.objects.filter(fecha=date(2026, 9, 15)).delete()
        inicio = datetime(2026, 9, 15, 10, 0, tzinfo=self.lima)
        fin = datetime(2026, 9, 15, 11, 0, tzinfo=self.lima)
        self.assertEqual(calcular_tiempo_laboral(inicio, fin), timedelta(0))
        self.assertEqual(validar_fecha_laboral(inicio), "El día seleccionado no es laborable.")

    def test_tipo_con_multiples_tramos(self):
        tipo = self._tipo(
            "Jornada partida",
            [(time(9, 0), time(13, 0)), (time(14, 0), time(18, 0))],
        )
        CalendarioDia.objects.update_or_create(
            fecha=date(2026, 9, 16),
            defaults={"tipo_dia": tipo},
        )
        inicio = datetime(2026, 9, 16, 8, 0, tzinfo=self.lima)
        fin = datetime(2026, 9, 16, 19, 0, tzinfo=self.lima)
        self.assertEqual(calcular_tiempo_laboral(inicio, fin), timedelta(hours=8))

        almuerzo = datetime(2026, 9, 16, 13, 30, tzinfo=self.lima)
        self.assertIn("09:00-13:00", validar_fecha_laboral(almuerzo) or "")
        self.assertIsNone(
            validar_fecha_laboral(datetime(2026, 9, 16, 15, 0, tzinfo=self.lima))
        )


class CalendarioLaboralApiTestCase(CalendarioTestMixin, APITestCase):
    def setUp(self):
        cache.delete("calendario_laboral_overrides")
        self.admin = User.objects.create_user(
            email="admin-calendario@empresa.com",
            nombres="Admin",
            apellidos="Calendario",
            password="segura-123",
            tipo_usuario="ADMINISTRADOR",
        )
        self.usuario = _crear_usuario("usuario-calendario@empresa.com")
        self.client.force_authenticate(user=self.admin)

    def tearDown(self):
        cache.delete("calendario_laboral_overrides")

    def test_admin_crea_edita_y_elimina_tipo_dia_con_tramos(self):
        res = self.client.post(
            "/api/tasks/tipos-dia/",
            {
                "nombre": "Jornada especial API",
                "color": "#123456",
                "orden": 5,
                "activo": True,
                "tramos": [
                    {"hora_inicio": "09:00", "hora_fin": "13:00", "orden": 0},
                    {"hora_inicio": "14:00", "hora_fin": "18:00", "orden": 1},
                ],
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertTrue(res.data["es_laborable"])
        self.assertEqual(len(res.data["tramos"]), 2)
        tipo_id = res.data["id"]

        res = self.client.patch(
            f"/api/tasks/tipos-dia/{tipo_id}/",
            {
                "nombre": "Feriado API",
                "tramos": [],
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertFalse(res.data["es_laborable"])
        self.assertEqual(res.data["tramos"], [])

        CalendarioDia.objects.update_or_create(
            fecha=date(2026, 9, 14),
            defaults={"tipo_dia": TipoDia.objects.get(id=tipo_id)},
        )
        res = self.client.delete(f"/api/tasks/tipos-dia/{tipo_id}/")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        TipoDia.objects.get(id=tipo_id).dias.all().delete()
        res = self.client.delete(f"/api/tasks/tipos-dia/{tipo_id}/")
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)

    def test_tipos_dia_rechaza_tramos_solapados(self):
        res = self.client.post(
            "/api/tasks/tipos-dia/",
            {
                "nombre": "Solapado",
                "color": "#123456",
                "tramos": [
                    {"hora_inicio": "09:00", "hora_fin": "13:00"},
                    {"hora_inicio": "12:00", "hora_fin": "18:00"},
                ],
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_usuario_normal_no_puede_crear_calendario(self):
        self.client.force_authenticate(user=self.usuario)
        res = self.client.post(
            "/api/tasks/calendario-dias/",
            {"fecha": "2026-09-20", "tipo_dia": TipoDia.objects.first().id},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_asigna_y_limpia_dia_y_consulta_por_rango(self):
        tipo = TipoDia.objects.create(nombre="Tipo rango", color="#abcdef")
        TramoDia.objects.create(
            tipo_dia=tipo,
            hora_inicio=time(10, 0),
            hora_fin=time(14, 0),
            orden=0,
        )
        res = self.client.post(
            "/api/tasks/calendario-dias/",
            {"fecha": "2030-01-15", "tipo_dia": tipo.id, "nota": "Especial"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        dia_id = res.data["id"]
        self.assertEqual(
            res.data["tipo_dia_detalle"]["tramos"][0]["hora_inicio"],
            "10:00",
        )

        res = self.client.get(
            "/api/tasks/calendario-dias/?desde=2030-01-15&hasta=2030-01-15"
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 1)
        self.assertEqual(res.data[0]["fecha"], "2030-01-15")

        res = self.client.delete(f"/api/tasks/calendario-dias/{dia_id}/")
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(CalendarioDia.objects.filter(fecha=date(2030, 1, 15)).exists())


class FeriadoYConfiguracionGeneralTestCase(CalendarioTestMixin, APITestCase):
    lima = ZoneInfo("America/Lima")

    def setUp(self):
        cache.delete("calendario_laboral_overrides")
        self.admin = User.objects.create_user(
            email="admin-feriados@empresa.com",
            nombres="Admin",
            apellidos="Feriados",
            password="segura-123",
            tipo_usuario="ADMINISTRADOR",
        )
        self.usuario = _crear_usuario("usuario-feriados@empresa.com")
        self.tipo_laborable = TipoDia.objects.create(
            nombre="Laborable feriados test",
            color="#2563eb",
        )
        TramoDia.objects.create(
            tipo_dia=self.tipo_laborable,
            hora_inicio=time(9, 0),
            hora_fin=time(18, 0),
            orden=0,
        )
        CalendarioDia.objects.update_or_create(
            fecha=date(2026, 9, 14),
            defaults={"tipo_dia": self.tipo_laborable},
        )
        self.client.force_authenticate(user=self.admin)

    def tearDown(self):
        cache.delete("calendario_laboral_overrides")

    def test_feriado_tiene_prioridad_sobre_calendario(self):
        inicio = datetime(2026, 9, 14, 10, 0, tzinfo=self.lima)
        fin = datetime(2026, 9, 14, 11, 0, tzinfo=self.lima)
        self.assertEqual(calcular_tiempo_laboral(inicio, fin), timedelta(hours=1))

        feriado = Feriado.objects.create(
            nombre="Feriado prioridad",
            fecha=date(2026, 9, 14),
        )
        self.assertEqual(calcular_tiempo_laboral(inicio, fin), timedelta(0))
        self.assertEqual(
            validar_fecha_laboral(inicio),
            "El día seleccionado no es laborable.",
        )

        res = self.client.get(
            "/api/tasks/calendario-dias/efectivo/?desde=2026-09-14&hasta=2026-09-14"
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data, [])

        feriado.delete()
        self.assertEqual(calcular_tiempo_laboral(inicio, fin), timedelta(hours=1))

    def test_feriado_fecha_duplicada_rechazado(self):
        Feriado.objects.create(
            nombre="Existente",
            fecha=date(2026, 9, 15),
        )
        res = self.client.post(
            "/api/tasks/feriados/",
            {
                "nombre": "Duplicado",
                "fecha": "2026-09-15",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_crud_feriado_y_permisos(self):
        res = self.client.post(
            "/api/tasks/feriados/",
            {
                "nombre": "Feriado API",
                "fecha": "2026-09-15",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertEqual(res.data["fecha"], "2026-09-15")
        feriado_id = res.data["id"]

        self.client.force_authenticate(user=self.usuario)
        res = self.client.get("/api/tasks/feriados/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        res = self.client.delete(f"/api/tasks/feriados/{feriado_id}/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.admin)
        res = self.client.delete(f"/api/tasks/feriados/{feriado_id}/")
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)

    def test_aplicar_masivo_por_rango_y_dias_semana(self):
        otro_tipo = TipoDia.objects.create(
            nombre="Otro tipo masivo",
            color="#111111",
        )
        existente = CalendarioDia.objects.update_or_create(
            fecha=date(2031, 1, 8),
            defaults={"tipo_dia": otro_tipo},
        )[0]
        Feriado.objects.create(
            nombre="Feriado masivo",
            fecha=date(2031, 1, 9),
        )

        res = self.client.post(
            "/api/tasks/calendario-dias/aplicar-masivo/",
            {
                "tipo_dia": self.tipo_laborable.id,
                "fecha_inicio": "2031-01-06",
                "fecha_fin": "2031-01-12",
                "dias_semana": [0, 1, 2, 3, 4],
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data["creados"], 3)
        self.assertEqual(res.data["actualizados"], 1)
        self.assertEqual(res.data["omitidos_feriados"], 1)
        actualizado = CalendarioDia.objects.get(fecha=date(2031, 1, 8))
        self.assertEqual(actualizado.id, existente.id)
        self.assertEqual(actualizado.tipo_dia_id, self.tipo_laborable.id)
        self.assertFalse(
            CalendarioDia.objects.filter(fecha=date(2031, 1, 9)).exists()
        )
        for fecha in (date(2031, 1, 6), date(2031, 1, 7), date(2031, 1, 10)):
            self.assertTrue(
                CalendarioDia.objects.filter(
                    fecha=fecha,
                    tipo_dia=self.tipo_laborable,
                ).exists()
            )
        self.assertFalse(
            CalendarioDia.objects.filter(fecha=date(2031, 1, 11)).exists()
        )
        self.assertFalse(
            CalendarioDia.objects.filter(fecha=date(2031, 1, 12)).exists()
        )

    def test_aplicar_masivo_fecha_especifica(self):
        res = self.client.post(
            "/api/tasks/calendario-dias/aplicar-masivo/",
            {
                "tipo_dia": self.tipo_laborable.id,
                "fecha_especifica": "2032-03-10",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data["creados"], 1)
        self.assertTrue(
            CalendarioDia.objects.filter(
                fecha=date(2032, 3, 10),
                tipo_dia=self.tipo_laborable,
            ).exists()
        )

    def test_aplicar_masivo_recalcula_plazos_abiertos(self):
        from .models import Tarea

        equipo = Equipo.objects.create(
            nombre="Equipo recalculo",
            lider=self.admin,
        )
        tipo_no_laborable = TipoDia.objects.create(
            nombre="No laborable recalculo",
            color="#999999",
        )
        base = datetime(2026, 9, 14, 10, 0, tzinfo=self.lima)

        tarea_aprobacion = Tarea.objects.create(
            asunto="Aprobacion recalculo",
            descripcion="d",
            equipo=equipo,
            estado=Tarea.Estado.EN_ESPERA_EQUIPO,
        )
        Tarea.objects.filter(pk=tarea_aprobacion.pk).update(
            fecha_creacion=base,
            horas_limite_aprobacion_snapshot=2,
            fecha_limite_aprobacion=base + timedelta(hours=2),
        )

        tarea_confirmacion = Tarea.objects.create(
            asunto="Confirmacion recalculo",
            descripcion="d",
            equipo=equipo,
            estado=Tarea.Estado.EN_REVISION_FINAL,
            confirmacion_cliente=Tarea.ConfirmacionCliente.PENDIENTE,
            horas_confirmacion_snapshot=1,
            fecha_solucion=base,
        )
        Tarea.objects.filter(pk=tarea_confirmacion.pk).update(
            fecha_limite_confirmacion=base + timedelta(hours=1),
        )

        fecha_cerrada = datetime(2026, 9, 14, 12, 0, tzinfo=self.lima)
        tarea_cerrada = Tarea.objects.create(
            asunto="Cerrada recalculo",
            descripcion="d",
            equipo=equipo,
            estado=Tarea.Estado.SOLUCIONADO,
        )
        Tarea.objects.filter(pk=tarea_cerrada.pk).update(
            fecha_limite_aprobacion=fecha_cerrada,
            fecha_limite_confirmacion=fecha_cerrada,
        )

        res = self.client.post(
            "/api/tasks/calendario-dias/aplicar-masivo/",
            {
                "tipo_dia": tipo_no_laborable.id,
                "fecha_especifica": "2026-09-14",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data["actualizados"], 1)
        self.assertEqual(res.data["tareas_recalculadas"], 2)

        tarea_aprobacion.refresh_from_db()
        tarea_confirmacion.refresh_from_db()
        tarea_cerrada.refresh_from_db()

        self.assertEqual(
            tarea_aprobacion.fecha_limite_aprobacion,
            datetime(2026, 9, 15, 11, 0, tzinfo=self.lima),
        )
        self.assertEqual(
            tarea_confirmacion.fecha_limite_confirmacion,
            datetime(2026, 9, 15, 10, 0, tzinfo=self.lima),
        )
        self.assertEqual(tarea_cerrada.fecha_limite_aprobacion, fecha_cerrada)
        self.assertEqual(tarea_cerrada.fecha_limite_confirmacion, fecha_cerrada)

    def test_aplicar_masivo_solo_admin(self):
        self.client.force_authenticate(user=self.usuario)
        res = self.client.post(
            "/api/tasks/calendario-dias/aplicar-masivo/",
            {
                "tipo_dia": self.tipo_laborable.id,
                "fecha_inicio": "2031-01-06",
                "fecha_fin": "2031-01-06",
                "dias_semana": [0],
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)


class DigestDiarioCalendarioTestCase(CalendarioTestMixin, TestCase):
    lima = ZoneInfo("America/Lima")

    def setUp(self):
        cache.delete("calendario_laboral_overrides")
        cache.delete("digest_diario_enviado_2026-09-14")
        self.config = ConfiguracionAprobacion.obtener()
        self.config.hora_alerta_diaria = time(9, 0)
        self.config.save()

    def tearDown(self):
        cache.delete("calendario_laboral_overrides")
        cache.delete("digest_diario_enviado_2026-09-14")

    def _dia(self, tipo):
        CalendarioDia.objects.update_or_create(
            fecha=date(2026, 9, 14),
            defaults={"tipo_dia": tipo},
        )

    def test_digest_se_omite_en_dia_no_laborable(self):
        from .scheduler import ejecutar_digest_diario_si_corresponde

        no_laborable = TipoDia.objects.create(nombre="No laborable digest")
        self._dia(no_laborable)
        ahora = datetime(2026, 9, 14, 9, 0, tzinfo=self.lima)

        with patch("tasks.scheduler.timezone.localtime", return_value=ahora), \
                patch("tasks.scheduler.enviar_digest_miembros") as enviar:
            ejecutar_digest_diario_si_corresponde()
            enviar.assert_not_called()

    def test_digest_se_envia_en_dia_laborable(self):
        from .scheduler import ejecutar_digest_diario_si_corresponde

        laborable = TipoDia.objects.create(nombre="Laborable digest", color="#123456")
        TramoDia.objects.create(
            tipo_dia=laborable,
            hora_inicio=time(9, 0),
            hora_fin=time(18, 0),
            orden=0,
        )
        self._dia(laborable)
        ahora = datetime(2026, 9, 14, 9, 0, tzinfo=self.lima)

        with patch("tasks.scheduler.timezone.localtime", return_value=ahora), \
                patch("tasks.scheduler.enviar_digest_miembros") as enviar:
            ejecutar_digest_diario_si_corresponde()
            enviar.assert_called_once()


class ReanudarSubtareaTestCase(CalendarioTestMixin, APITestCase):

    def setUp(self):
        self.lider = _crear_usuario("lider-r@empresa.com")
        self.miembro = _crear_usuario("miembro-r@empresa.com")

        campana = Campana.objects.create(nombre="C R", codigo="CAMP_R")
        sub = SubCampana.objects.create(campana=campana, nombre="S R", codigo="SUB_R")

        self.equipo = Equipo.objects.create(nombre="Equipo R", lider=self.lider)
        EquipoMiembro.objects.create(equipo=self.equipo, usuario=self.miembro)

        self.tarea = Tarea.objects.create(
            asunto="Tarea R",
            descripcion="d",
            subcampana=sub,
            estado=Tarea.Estado.EN_DESARROLLO,
            equipo=self.equipo,
            incluye_sabado=True,
            fecha_inicio=timezone.now() - timedelta(hours=2),
            fecha_entrega_aproximada=timezone.now() + timedelta(days=2),
        )
        self.subtarea = Subtarea.objects.create(
            tarea=self.tarea,
            descripcion="Sub R",
            peso=1,
            estado=Subtarea.Estado.STAND_BY,
            motivo_standby="pausa",
            fecha_standby=timezone.now() - timedelta(days=7),
        )
        self.subtarea.asignados.set([self.miembro])

    def _url(self):
        return reverse(
            "task-reanudar-subtarea", args=[self.tarea.id, self.subtarea.id]
        )

    def _ultimo_standby_fin(self):
        return (
            TareaLog.objects.filter(
                tarea=self.tarea,
                subtarea=self.subtarea,
                tipo_evento=TareaLog.TipoEvento.STANDBY_FIN,
            )
            .order_by("-id")
            .first()
        )

    def test_tarea_pausada_si_subtarea_en_standby(self):
        from .services.tiempo_laboral import obtener_contador_tarea

        self.tarea.estado = Tarea.Estado.EN_DESARROLLO
        self.tarea.save(update_fields=["estado"])
        self.subtarea.estado = Subtarea.Estado.STAND_BY
        self.subtarea.save(update_fields=["estado", "motivo_standby"])

        contador = obtener_contador_tarea(self.tarea)

        self.assertTrue(contador["pausado"])
        self.assertFalse(contador["activo"])

    def test_reanudar_continuar_amplia_fecha(self):
        self.client.force_authenticate(user=self.miembro)
        entrega = self.tarea.fecha_entrega_aproximada

        res = self.client.post(self._url(), {"modo": "continuar"}, format="json")

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.subtarea.refresh_from_db()
        self.tarea.refresh_from_db()
        self.assertEqual(self.subtarea.estado, Subtarea.Estado.EN_DESARROLLO)
        self.assertGreater(self.tarea.fecha_entrega_aproximada, entrega)
        log = self._ultimo_standby_fin()
        self.assertIsNotNone(log)
        self.assertFalse(log.standby_excluido)

    def test_reanudar_con_nueva_fecha(self):
        self.client.force_authenticate(user=self.miembro)
        nueva = (timezone.now() + timedelta(days=5)).isoformat()

        res = self.client.post(
            self._url(),
            {"modo": "nueva_fecha", "nueva_fecha_entrega": nueva},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.tarea.refresh_from_db()
        self.assertGreater(
            self.tarea.fecha_entrega_aproximada,
            timezone.now() + timedelta(days=4),
        )

    def test_reanudar_mantener_no_cambia_fecha(self):
        self.client.force_authenticate(user=self.miembro)
        entrega = self.tarea.fecha_entrega_aproximada

        res = self.client.post(self._url(), {"modo": "mantener"}, format="json")

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.fecha_entrega_aproximada, entrega)
        log = self._ultimo_standby_fin()
        self.assertIsNotNone(log)
        self.assertFalse(log.standby_excluido)

    def test_reanudar_modo_invalido_falla(self):
        self.client.force_authenticate(user=self.miembro)

        res = self.client.post(self._url(), {"modo": "otro"}, format="json")

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_reanudar_fecha_no_posterior_falla(self):
        self.client.force_authenticate(user=self.miembro)
        anterior = (timezone.now() + timedelta(days=1)).isoformat()

        res = self.client.post(
            self._url(),
            {"modo": "nueva_fecha", "nueva_fecha_entrega": anterior},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)


class LogsClienteTestCase(CalendarioTestMixin, APITestCase):

    def setUp(self):
        self.lider = _crear_usuario("lider-logs@empresa.com")
        self.cliente = _crear_usuario("cliente-logs@empresa.com")
        _asignar_rol(self.cliente, "CLIENTE")
        self.otro_cliente = _crear_usuario("otro-logs@empresa.com")
        _asignar_rol(self.otro_cliente, "CLIENTE")

        campana = Campana.objects.create(nombre="C L", codigo="CAMP_L")
        sub = SubCampana.objects.create(campana=campana, nombre="S L", codigo="SUB_L")

        self.equipo = Equipo.objects.create(nombre="Equipo L", lider=self.lider)
        self.tarea = Tarea.objects.create(
            asunto="Tarea L",
            descripcion="d",
            subcampana=sub,
            estado=Tarea.Estado.EN_DESARROLLO,
            equipo=self.equipo,
            solicitante=self.cliente,
        )

        # Evento de solicitud (visible) y evento interno de subtarea (no visible).
        TareaLog.objects.create(
            tarea=self.tarea,
            tipo_evento=TareaLog.TipoEvento.CREACION,
            estado_nuevo="EN_ESPERA",
        )
        subtarea = Subtarea.objects.create(
            tarea=self.tarea, descripcion="Sub", peso=1
        )
        subtarea.asignados.set([self.lider])
        TareaLog.objects.create(
            tarea=self.tarea,
            subtarea=subtarea,
            tipo_evento=TareaLog.TipoEvento.CAMBIO_ASIGNADO,
            detalle="interno",
        )

    def test_cliente_solicitante_ve_historial_completo(self):
        self.client.force_authenticate(user=self.cliente)

        res = self.client.get(reverse("task-logs", args=[self.tarea.id]))

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        eventos = {l["tipo_evento"] for l in res.data}
        self.assertIn("CREACION", eventos)
        self.assertIn("CAMBIO_ASIGNADO", eventos)
        interno = next(
            l for l in res.data if l["tipo_evento"] == "CAMBIO_ASIGNADO"
        )
        self.assertIsNotNone(interno["subtarea_id"])
        self.assertEqual(interno["detalle"], "interno")
        self.assertEqual(interno["usuario"], None)

    def test_otro_cliente_no_ve_logs(self):
        self.client.force_authenticate(user=self.otro_cliente)

        res = self.client.get(reverse("task-logs", args=[self.tarea.id]))

        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)


class FueraDeTiempoContadorTestCase(CalendarioTestMixin, APITestCase):
    """Estado derivado 'FUERA DE TIEMPO': el contador sigue pasado el plan."""

    def setUp(self):
        self.lider = _crear_usuario("lider-ft@empresa.com")
        self.miembro = _crear_usuario("miembro-ft@empresa.com")
        campana = Campana.objects.create(nombre="C FT", codigo="CAMP_FT")
        sub = SubCampana.objects.create(campana=campana, nombre="S FT", codigo="SUB_FT")

        self.equipo = Equipo.objects.create(nombre="Equipo FT", lider=self.lider)
        EquipoMiembro.objects.create(equipo=self.equipo, usuario=self.miembro)

        self.lima = ZoneInfo("America/Lima")
        self.inicio = datetime(2026, 9, 14, 9, 0, tzinfo=self.lima)  # lunes
        self.entrega = datetime(2026, 9, 14, 10, 0, tzinfo=self.lima)

        self.tarea = Tarea.objects.create(
            asunto="Tarea FT",
            descripcion="d",
            subcampana=sub,
            estado=Tarea.Estado.EN_DESARROLLO,
            equipo=self.equipo,
            fecha_inicio=self.inicio,
            fecha_entrega_aproximada=self.entrega,
        )
        self.subtarea = Subtarea.objects.create(
            tarea=self.tarea,
            descripcion="Sub FT",
            peso=1,
            estado=Subtarea.Estado.EN_DESARROLLO,
            fecha_inicio=self.inicio,
        )
        self.subtarea.asignados.set([self.miembro])
        log = TareaLog.objects.create(
            tarea=self.tarea,
            subtarea=self.subtarea,
            tipo_evento=TareaLog.TipoEvento.INICIO,
        )
        # TareaLog.fecha es auto_now_add: forzar el inicio real del segmento.
        TareaLog.objects.filter(pk=log.pk).update(fecha=self.inicio)

    def test_tarea_dentro_de_tiempo_sin_retraso(self):
        from .services.tiempo_laboral import obtener_contador_tarea
        ahora = datetime(2026, 9, 14, 9, 30, tzinfo=self.lima)
        contador = obtener_contador_tarea(self.tarea, ahora=ahora)
        self.assertFalse(contador["con_retraso"])
        self.assertEqual(contador["segundos_retraso"], 0)

    def test_tarea_vencida_marca_retraso_y_restante_en_cero(self):
        from .services.tiempo_laboral import obtener_contador_tarea
        ahora = datetime(2026, 9, 14, 12, 0, tzinfo=self.lima)
        contador = obtener_contador_tarea(self.tarea, ahora=ahora)
        self.assertTrue(contador["activo"])
        self.assertTrue(contador["con_retraso"])
        self.assertEqual(contador["segundos_restantes"], 0)
        self.assertEqual(contador["segundos_retraso"], 2 * 3600)

    def test_subtarea_vencida_marca_retraso(self):
        from .services.tiempo_laboral import obtener_contador_subtarea
        ahora = datetime(2026, 9, 14, 12, 0, tzinfo=self.lima)
        self.subtarea.refresh_from_db()
        contador = obtener_contador_subtarea(self.subtarea, ahora=ahora)
        self.assertTrue(contador["con_retraso"])
        self.assertEqual(contador["segundos_retraso"], 2 * 3600)

    def test_esta_fuera_de_tiempo_segun_estado(self):
        from .services.tiempo_laboral import esta_fuera_de_tiempo_tarea
        dentro = datetime(2026, 9, 14, 9, 30, tzinfo=self.lima)
        fuera = datetime(2026, 9, 14, 12, 0, tzinfo=self.lima)
        self.assertFalse(esta_fuera_de_tiempo_tarea(self.tarea, ahora=dentro))
        self.assertTrue(esta_fuera_de_tiempo_tarea(self.tarea, ahora=fuera))
        # Una tarea solucionada nunca se marca fuera de tiempo.
        self.tarea.estado = Tarea.Estado.SOLUCIONADO
        self.tarea.save(update_fields=["estado"])
        self.assertFalse(esta_fuera_de_tiempo_tarea(self.tarea, ahora=fuera))

    def test_serializer_fuera_de_tiempo_gateado_por_param(self):
        self.tarea.estado = Tarea.Estado.EN_DESARROLLO
        self.tarea.save(update_fields=["estado"])
        self.client.force_authenticate(user=self.lider)

        # Sin el parámetro -> None (no se calcula).
        res = self.client.get(reverse("task-list"))
        fila = next(t for t in res.data if t["id"] == self.tarea.id)
        self.assertIsNone(fila["fuera_de_tiempo"])

        # Con ?con_retraso=1 -> True (la tarea ya venció respecto a ahora real).
        res2 = self.client.get(reverse("task-list"), {"con_retraso": "1"})
        fila2 = next(t for t in res2.data if t["id"] == self.tarea.id)
        self.assertTrue(fila2["fuera_de_tiempo"])


class TaskFiltrosTestCase(CalendarioTestMixin, APITestCase):
    """Filtrado en servidor del listado de tareas."""

    def setUp(self):
        self.lider = _crear_usuario("lider-fil@empresa.com")
        campana = Campana.objects.create(nombre="C Fil", codigo="CAMP_FIL")
        sub = SubCampana.objects.create(campana=campana, nombre="S Fil", codigo="SUB_FIL")
        self.equipo = Equipo.objects.create(nombre="Equipo Fil", lider=self.lider)

        ahora = timezone.now()

        # Día laboral pasado con 1 hora de trabajo, para que el retraso sea
        # determinista sin depender de la hora en que se ejecuten las pruebas.
        inicio_dev = None
        for offset in range(1, 15):
            candidato = (
                timezone.localtime(timezone.now()) - timedelta(days=offset)
            ).replace(hour=10, minute=0, second=0, microsecond=0)
            if validar_fecha_laboral(candidato) is None:
                inicio_dev = candidato
                break

        self.assertIsNotNone(inicio_dev)
        entrega_dev = inicio_dev.replace(hour=11)

        self.t_espera = Tarea.objects.create(
            asunto="En espera", descripcion="d", subcampana=sub,
            estado=Tarea.Estado.EN_ESPERA_SUPERIORES, equipo=self.equipo,
        )
        # Vencida: inicio y entrega en el pasado.
        self.t_dev = Tarea.objects.create(
            asunto="Dev", descripcion="d", subcampana=sub,
            estado=Tarea.Estado.EN_DESARROLLO, equipo=self.equipo,
            fecha_inicio=inicio_dev,
            fecha_entrega_aproximada=entrega_dev,
        )
        self.t_aprob = Tarea.objects.create(
            asunto="Aprob", descripcion="d", subcampana=sub,
            estado=Tarea.Estado.APROBADO, equipo=self.equipo,
            fecha_entrega_aproximada=ahora + timedelta(days=10),
        )
        self.t_sol = Tarea.objects.create(
            asunto="Sol antigua", descripcion="d", subcampana=sub,
            estado=Tarea.Estado.SOLUCIONADO, equipo=self.equipo,
            fecha_solucion=ahora - timedelta(days=10),
        )

        self.solicitante = _crear_usuario(
            "solicitante-fil@empresa.com",
            nombres="Ana",
            apellidos="Torres",
        )
        Tarea.objects.filter(pk=self.t_dev.pk).update(
            solicitante=self.solicitante
        )

        # fecha_creacion es auto_now_add: forzar valores para probar el filtro.
        Tarea.objects.filter(pk=self.t_dev.pk).update(fecha_creacion=ahora - timedelta(days=20))
        Tarea.objects.filter(pk=self.t_aprob.pk).update(fecha_creacion=ahora - timedelta(days=1))

        self.client.force_authenticate(user=self.lider)

    def _ids(self, **params):
        res = self.client.get(reverse("task-list"), params)
        self.assertEqual(res.status_code, 200)
        return {t["id"] for t in res.data}

    def test_filtra_por_estado(self):
        self.assertEqual(self._ids(estado="EN_DESARROLLO"), {self.t_dev.id})

    def test_filtra_multiples_estados(self):
        self.assertEqual(
            self._ids(
                estado=["APROBADO", "EN_DESARROLLO", "EN_ESPERA_EQUIPO"],
            ),
            {self.t_dev.id, self.t_aprob.id, self.t_espera.id},
        )

    def test_multiples_estados_separados_por_coma(self):
        self.assertEqual(
            self._ids(estado="APROBADO,EN_DESARROLLO"),
            {self.t_dev.id, self.t_aprob.id},
        )

    def test_multiples_estados_puede_excluir_espera(self):
        self.assertEqual(
            self._ids(
                estado=["APROBADO", "EN_DESARROLLO", "EN_ESPERA_EQUIPO"],
                excluir_espera="1",
            ),
            {self.t_dev.id, self.t_aprob.id},
        )

    def test_excluir_espera(self):
        ids = self._ids(excluir_espera="1")
        self.assertNotIn(self.t_espera.id, ids)
        self.assertIn(self.t_dev.id, ids)

    def test_busqueda_por_campana(self):
        ids = self._ids(search="C Fil")
        self.assertIn(self.t_dev.id, ids)
        self.assertIn(self.t_espera.id, ids)

    def test_busqueda_por_subcampana(self):
        ids = self._ids(search="S Fil")
        self.assertIn(self.t_dev.id, ids)

    def test_busqueda_por_solicitante(self):
        self.assertEqual(self._ids(search="Ana Torres"), {self.t_dev.id})
        self.assertEqual(self._ids(search="Ana"), {self.t_dev.id})

    def test_busqueda_por_equipo(self):
        ids = self._ids(search="Equipo Fil")
        self.assertIn(self.t_dev.id, ids)

    def test_filtra_por_equipo_encargado(self):
        admin = _crear_usuario("admin-fil@empresa.com")
        _asignar_rol(admin, "Administrador")
        otro_equipo = Equipo.objects.create(
            nombre="Equipo Otro", lider=self.lider
        )
        tarea_otro = Tarea.objects.create(
            asunto="Otra", descripcion="d", subcampana=self.t_dev.subcampana,
            estado=Tarea.Estado.EN_DESARROLLO, equipo=otro_equipo,
        )
        self.client.force_authenticate(user=admin)

        self.assertEqual(
            self._ids(equipo=self.equipo.id),
            {self.t_dev.id, self.t_aprob.id, self.t_espera.id, self.t_sol.id},
        )
        self.assertEqual(
            self._ids(equipo=otro_equipo.id),
            {tarea_otro.id},
        )
        self.assertEqual(self._ids(equipo="invalido"), set())

    def test_busqueda_respeta_rango_de_fechas(self):
        desde = (timezone.now() - timedelta(days=2)).date().isoformat()
        ids = self._ids(search="Dev", campo_fecha="creacion", desde=desde)
        self.assertNotIn(self.t_dev.id, ids)

        ids = self._ids(search="Aprob", campo_fecha="creacion", desde=desde)
        self.assertIn(self.t_aprob.id, ids)

    def test_filtra_por_fecha_entrega(self):
        desde = (timezone.now() + timedelta(days=5)).date().isoformat()
        hasta = (timezone.now() + timedelta(days=15)).date().isoformat()
        ids = self._ids(campo_fecha="entrega", desde=desde, hasta=hasta)
        self.assertEqual(ids, {self.t_aprob.id})

    def test_filtra_por_fecha_creacion(self):
        desde = (timezone.now() - timedelta(days=2)).date().isoformat()
        ids = self._ids(campo_fecha="creacion", desde=desde)
        self.assertIn(self.t_aprob.id, ids)
        self.assertNotIn(self.t_dev.id, ids)

    def test_solo_recientes_oculta_solucionada_antigua(self):
        ids = self._ids(solo_recientes="1")
        self.assertNotIn(self.t_sol.id, ids)
        self.assertIn(self.t_dev.id, ids)

    def test_filtra_fuera_de_tiempo(self):
        self.assertEqual(self._ids(estado="FUERA_DE_TIEMPO"), {self.t_dev.id})

    def test_fuera_de_tiempo_combinado_con_estado(self):
        self.assertEqual(
            self._ids(estado=["APROBADO", "FUERA_DE_TIEMPO"]),
            {self.t_dev.id, self.t_aprob.id},
        )

    def test_estado_invalido_se_ignora(self):
        self.assertEqual(
            self._ids(estado="NO_EXISTE"),
            {self.t_dev.id, self.t_aprob.id, self.t_espera.id, self.t_sol.id},
        )


_MEDIA_TMP = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=_MEDIA_TMP)
class CrearSolicitudConAdjuntoTestCase(CalendarioTestMixin, APITestCase):
    """El cliente crea una solicitud adjuntando un archivo (multipart)."""

    def setUp(self):
        self.lider = _crear_usuario("lider-up@empresa.com")
        _asignar_rol(self.lider, "GTR")
        self.cliente = _crear_usuario("cliente-up@empresa.com")
        _asignar_rol(self.cliente, "CLIENTE")

        self.campana = Campana.objects.create(nombre="C UP", codigo="CAMP_UP")
        self.sub = SubCampana.objects.create(campana=self.campana, nombre="S UP", codigo="SUB_UP")
        self.equipo = Equipo.objects.create(nombre="Equipo UP", lider=self.lider)

        PermisoCampana.objects.create(usuario=self.cliente, subcampana=self.sub)
        # El líder del equipo destino debe tener permiso a la subcampaña.
        PermisoCampana.objects.create(usuario=self.lider, subcampana=self.sub)

        self.client.force_authenticate(user=self.cliente)

    def _payload(self, archivo=None):
        data = {
            "asunto": "Solicitud con adjunto",
            "descripcion": "detalle",
            "tipo_solicitud": "REPORTE",
            "subcampana": self.sub.id,
            "equipo": self.equipo.id,
        }
        if archivo is not None:
            data["archivo"] = archivo
        return data

    def test_crear_solicitud_con_xlsx(self):
        archivo = SimpleUploadedFile(
            "Libro1.xlsx",
            b"PK\x03\x04contenido-xlsx",
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        res = self.client.post(reverse("task-list"), self._payload(archivo), format="multipart")

        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        tarea = Tarea.objects.get(id=res.data["id"])
        self.assertEqual(tarea.solicitante_id, self.cliente.id)
        self.assertEqual(tarea.archivos.count(), 1)
        self.assertEqual(tarea.archivos.first().nombre, "Libro1.xlsx")

    def test_descarga_adjunto_autenticada(self):
        archivo = SimpleUploadedFile(
            "Libro1.xlsx",
            b"PK\x03\x04contenido-xlsx",
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        res = self.client.post(
            reverse("task-list"),
            self._payload(archivo),
            format="multipart",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)

        tarea = Tarea.objects.get(id=res.data["id"])
        archivo_obj = tarea.archivos.first()
        url = (
            f"/api/tasks/tasks/{tarea.id}/archivos/"
            f"{archivo_obj.id}/descargar/"
        )

        # El serializer no debe exponer la ruta pública de /media.
        self.assertNotIn("/media/", str(res.data.get("archivos")))
        self.assertIn(url, str(res.data.get("archivos")))

        descarga = self.client.get(url)
        self.assertEqual(descarga.status_code, status.HTTP_200_OK)
        self.assertEqual(
            b"".join(descarga.streaming_content),
            b"PK\x03\x04contenido-xlsx",
        )

        # Otro cliente sin acceso a la tarea no puede descargarla.
        otro = _crear_usuario("otro-up@empresa.com")
        _asignar_rol(otro, "CLIENTE")
        self.client.force_authenticate(user=otro)
        self.assertIn(
            self.client.get(url).status_code,
            (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND),
        )

    def test_rechaza_extension_no_permitida(self):
        archivo = SimpleUploadedFile("mal.exe", b"x", content_type="application/octet-stream")
        res = self.client.post(reverse("task-list"), self._payload(archivo), format="multipart")

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("archivo", res.data)

    def test_crear_solicitud_sanitiza_html(self):
        data = self._payload()
        data["descripcion"] = (
            '<p>Hola <strong>mundo</strong></p>'
            '<script>alert(1)</script>'
            '<img src="/media/x.png" onerror="alert(1)">'
        )

        res = self.client.post(reverse("task-list"), data, format="multipart")

        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        tarea = Tarea.objects.get(id=res.data["id"])
        self.assertIn("<strong>mundo</strong>", tarea.descripcion)
        self.assertIn('src="/media/x.png"', tarea.descripcion)
        self.assertNotIn("<script", tarea.descripcion)
        self.assertNotIn("onerror", tarea.descripcion)

    def test_conserva_descripcion_en_texto_plano(self):
        data = self._payload()
        data["descripcion"] = "Tom & Jerry <3"

        res = self.client.post(reverse("task-list"), data, format="multipart")

        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        tarea = Tarea.objects.get(id=res.data["id"])
        self.assertEqual(tarea.descripcion, "Tom & Jerry <3")

    def test_rechaza_descripcion_html_vacia(self):
        data = self._payload()
        data["descripcion"] = "<p><br></p>"

        res = self.client.post(reverse("task-list"), data, format="multipart")

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("descripcion", res.data)

    def test_subir_imagen_para_descripcion(self):
        imagen = SimpleUploadedFile(
            "foto.png",
            b"\x89PNG\r\n\x1a\n" + b"contenido-imagen",
            content_type="image/png",
        )

        res = self.client.post(
            reverse("task-subir-imagen"),
            {"imagen": imagen},
            format="multipart",
        )

        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertTrue(res.data["url"].startswith("/media/descripciones/"))

    def test_rechaza_imagen_con_formato_invalido(self):
        archivo = SimpleUploadedFile(
            "mal.exe",
            b"no-es-imagen",
            content_type="application/octet-stream",
        )

        res = self.client.post(
            reverse("task-subir-imagen"),
            {"imagen": archivo},
            format="multipart",
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_rechaza_imagen_con_contenido_invalido(self):
        archivo = SimpleUploadedFile(
            "falsa.png",
            b"no-es-una-imagen",
            content_type="image/png",
        )

        res = self.client.post(
            reverse("task-subir-imagen"),
            {"imagen": archivo},
            format="multipart",
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_solo_cliente_o_admin_sube_imagenes(self):
        self.client.force_authenticate(user=self.lider)

        res = self.client.post(
            reverse("task-subir-imagen"),
            {
                "imagen": SimpleUploadedFile(
                    "foto.png",
                    b"\x89PNG\r\n\x1a\n" + b"contenido-imagen",
                    content_type="image/png",
                )
            },
            format="multipart",
        )

        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)


class NotificacionesDiariasTestCase(CalendarioTestMixin, APITestCase):

    def setUp(self):
        self.campana = Campana.objects.create(nombre="Camp N", codigo="CAMP_N")
        self.sub = SubCampana.objects.create(campana=self.campana, nombre="Sub N", codigo="SUB_N")
        self.lider = _crear_usuario("lidern@empresa.com")
        self.equipo = Equipo.objects.create(nombre="Equipo N", lider=self.lider)
        self.tarea = Tarea.objects.create(
            asunto="Pendiente",
            descripcion="d",
            subcampana=self.sub,
            estado=Tarea.Estado.EN_ESPERA_SUPERIORES,
            equipo=self.equipo,
        )

    @patch("tasks.services.notificaciones_email.programar_correo_tarea")
    def test_digest_incluye_sub_lider(self, mock_envio):
        mock_envio.return_value = True
        sublider = _crear_usuario("sublidern@empresa.com")
        EquipoMiembro.objects.create(
            equipo=self.equipo,
            usuario=sublider,
            rol_en_equipo=EquipoMiembro.RolEnEquipo.SUB_LIDER,
            estado=EquipoMiembro.EstadoMiembro.ACTIVO,
        )
        Tarea.objects.create(
            asunto="Abierta",
            descripcion="d",
            subcampana=self.sub,
            estado=Tarea.Estado.EN_DESARROLLO,
            equipo=self.equipo,
        )

        from tasks.scheduler import enviar_digest_miembros
        enviar_digest_miembros()

        destinatarios = []
        for call in mock_envio.call_args_list:
            if call.kwargs.get("evento") == "EQUIPO_ALERTA_DIARIA":
                destinatarios.extend(call.kwargs.get("destinatarios") or [])

        self.assertIn("sublidern@empresa.com", destinatarios)


class ContenidoCorreosTestCase(CalendarioTestMixin, TestCase):
    """Contenido y destinatarios de los correos."""

    def setUp(self):
        self.campana = Campana.objects.create(nombre="Camp E", codigo="CAMP_E")
        self.sub = SubCampana.objects.create(campana=self.campana, nombre="Sub E", codigo="SUB_E")
        self.lider = _crear_usuario("liderE@empresa.com")
        self.equipo = Equipo.objects.create(nombre="Equipo E", lider=self.lider)
        self.solicitante = _crear_usuario("solicitanteE@empresa.com")
        self.tarea = Tarea.objects.create(
            asunto="Solicitud E",
            descripcion="d",
            subcampana=self.sub,
            estado=Tarea.Estado.EN_DESARROLLO,
            equipo=self.equipo,
            solicitante=self.solicitante,
        )

    def test_no_agrega_solicitante_sin_destinatario_explicito(self):
        from tasks.services.notificaciones_email import programar_correo_tarea

        with patch("tasks.services.notificaciones_email.enviar_notificacion_email") as mock_send:
            with self.captureOnCommitCallbacks(execute=True):
                programar_correo_tarea(
                    evento="EQUIPO_ALERTA_DIARIA",
                    tarea=self.tarea,
                    destinatarios=["miembro@empresa.com"],
                    mensaje="x",
                )

        self.assertTrue(mock_send.called)
        _, kwargs = mock_send.call_args
        self.assertEqual(kwargs["destinatarios"], ["miembro@empresa.com"])
        self.assertNotIn(self.solicitante.email, kwargs["destinatarios"])

    def test_agrega_solicitante_con_destinatario_explicito(self):
        from tasks.services.notificaciones_email import programar_correo_tarea

        with patch("tasks.services.notificaciones_email.enviar_notificacion_email") as mock_send:
            with self.captureOnCommitCallbacks(execute=True):
                programar_correo_tarea(
                    evento="SOLICITUD_APROBADA",
                    tarea=self.tarea,
                    usuario_destinatario=self.solicitante,
                    mensaje="x",
                )

        _, kwargs = mock_send.call_args
        self.assertIn(self.solicitante.email, kwargs["destinatarios"])

    def test_plantilla_rechazo_incluye_motivo(self):
        html = render_to_string(
            "emails/solicitud_rechazada.html",
            {
                "codigo": "T-1",
                "mensaje": "Tu solicitud fue rechazada.",
                "motivo_rechazo": "No aplica",
            },
        )
        self.assertIn("No aplica", html)
        self.assertNotIn("Resuelto por", html)

    def test_saludo_neutro_sin_aprobadores(self):
        html = render_to_string(
            "emails/equipo_pendiente_revision.html",
            {
                "codigo": "T-1",
                "mensaje": "Pendiente de revisión.",
                "nivel_nombre": "Líder",
            },
        )
        self.assertIn("Hola", html)
        self.assertNotIn("aprobadores de", html)


class VisibilidadEquiposTestCase(CalendarioTestMixin, APITestCase):
    """Visibilidad: cada usuario ve solo los equipos donde es líder o integrante."""

    def setUp(self):
        self.campana = Campana.objects.create(nombre="Camp V", codigo="CAMP_V")
        self.sub = SubCampana.objects.create(campana=self.campana, nombre="Sub V", codigo="SUB_V")

        self.gerente = _crear_usuario("gervert@empresa.com")
        _asignar_rol(self.gerente, "GERENTE")
        self.subgerente = _crear_usuario("subvert@empresa.com")
        _asignar_rol(self.subgerente, "SUBGERENTE")
        self.jefe = _crear_usuario("jefvert@empresa.com")
        _asignar_rol(self.jefe, "JEFE")
        self.gtr = _crear_usuario("gtrvert@empresa.com")
        _asignar_rol(self.gtr, "GTR")
        self.miembro = _crear_usuario("miemvert@empresa.com")

        # Cadena: equipo del gerente -> subgerente -> jefe -> gtr
        self.eq_gerente = Equipo.objects.create(nombre="Eq Vert Ger", lider=self.gerente)
        self.eq_sub = Equipo.objects.create(nombre="Eq Vert Sub", lider=self.subgerente)
        self.eq_jefe = Equipo.objects.create(nombre="Eq Vert Jefe", lider=self.jefe)
        self.eq_gtr = Equipo.objects.create(nombre="Eq Vert Gtr", lider=self.gtr)

        EquipoMiembro.objects.create(equipo=self.eq_gerente, usuario=self.subgerente)
        EquipoMiembro.objects.create(equipo=self.eq_sub, usuario=self.jefe)
        EquipoMiembro.objects.create(equipo=self.eq_jefe, usuario=self.gtr)
        EquipoMiembro.objects.create(equipo=self.eq_gtr, usuario=self.miembro)

        def tarea(nombre, equipo):
            return Tarea.objects.create(
                asunto=nombre,
                descripcion="d",
                subcampana=self.sub,
                estado=Tarea.Estado.EN_ESPERA_SUPERIORES,
                equipo=equipo,
            )

        self.t_gerente = tarea("t gerente", self.eq_gerente)
        self.t_sub = tarea("t sub", self.eq_sub)
        self.t_jefe = tarea("t jefe", self.eq_jefe)
        self.t_gtr = tarea("t gtr", self.eq_gtr)

    def _ids_visibles(self, user):
        self.client.force_authenticate(user=user)
        res = self.client.get(reverse("task-list"))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        return {t["id"] for t in res.data}

    def test_gerente_ve_solo_su_equipo(self):
        # Lidera el equipo del gerente; no ve los equipos de los subgerentes.
        ids = self._ids_visibles(self.gerente)
        self.assertEqual(ids, {self.t_gerente.id})

    def test_subgerente_ve_sus_equipos(self):
        # Lidera su equipo y es integrante del equipo del gerente.
        ids = self._ids_visibles(self.subgerente)
        self.assertEqual(ids, {self.t_gerente.id, self.t_sub.id})

    def test_jefe_ve_sus_equipos(self):
        # Lidera su equipo y es integrante del equipo del subgerente.
        ids = self._ids_visibles(self.jefe)
        self.assertEqual(ids, {self.t_sub.id, self.t_jefe.id})

    def test_gtr_ve_sus_equipos(self):
        # Lidera su equipo y es integrante del equipo del jefe.
        ids = self._ids_visibles(self.gtr)
        self.assertEqual(ids, {self.t_gtr.id, self.t_jefe.id})

    def test_miembro_ve_solo_su_equipo(self):
        ids = self._ids_visibles(self.miembro)
        self.assertEqual(ids, {self.t_gtr.id})


class AprobacionPorEquipoTestCase(CalendarioTestMixin, APITestCase):
    """Fase de aprobadores del equipo -> revisión del líder."""

    def setUp(self):
        self.campana = Campana.objects.create(nombre="Camp AE", codigo="CAMP_AE")
        self.sub = SubCampana.objects.create(campana=self.campana, nombre="Sub AE", codigo="SUB_AE")

        self.lider = _crear_usuario("liderae@empresa.com")
        _asignar_rol(self.lider, "GTR")
        self.gerente = _crear_usuario("gerae@empresa.com")
        _asignar_rol(self.gerente, "GERENTE")
        self.subgerente = _crear_usuario("subae@empresa.com")
        _asignar_rol(self.subgerente, "SUBGERENTE")
        self.jefe = _crear_usuario("jefeae@empresa.com")
        _asignar_rol(self.jefe, "JEFE")
        self.otro_gerente = _crear_usuario("otrogerae@empresa.com")
        _asignar_rol(self.otro_gerente, "GERENTE")

        self.equipo = Equipo.objects.create(nombre="Equipo AE", lider=self.lider)
        # Aprobadores automáticos: roles superiores con permiso a la subcampaña.
        PermisoCampana.objects.create(usuario=self.gerente, subcampana=self.sub)
        PermisoCampana.objects.create(usuario=self.subgerente, subcampana=self.sub)
        PermisoCampana.objects.create(usuario=self.jefe, subcampana=self.sub)

        self.tarea = Tarea.objects.create(
            asunto="Solicitud AE",
            descripcion="d",
            subcampana=self.sub,
            estado=Tarea.Estado.EN_ESPERA_SUPERIORES,
            equipo=self.equipo,
        )

    def _url(self, accion):
        return reverse(f"task-{accion}", args=[self.tarea.id])

    def test_flujo_aprobador_y_lider(self):
        self.assertEqual(
            self.tarea.estado, Tarea.Estado.EN_ESPERA_SUPERIORES
        )
        # Un aprobador (cualquiera) aprueba -> pasa a revisión del líder.
        self.client.force_authenticate(user=self.jefe)
        res = self.client.post(self._url("aprobar"))
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, Tarea.Estado.EN_ESPERA_EQUIPO)
        self.assertEqual(self.tarea.paso_aprobacion, "LIDER")

        # El líder finaliza.
        self.client.force_authenticate(user=self.lider)
        res = self.client.post(self._url("aprobar"))
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, Tarea.Estado.APROBADO)
        self.assertEqual(self.tarea.paso_aprobacion, "COMPLETADO")
        self.assertEqual(self.tarea.aprobador, self.lider)
        self.assertEqual(
            AprobacionTarea.objects.filter(tarea=self.tarea, accion="APROBADO").count(),
            2,
        )

    def test_aprobador_sin_permiso_no_puede(self):
        # Mismo rol superior (GERENTE) pero sin permiso a la subcampaña.
        self.client.force_authenticate(user=self.otro_gerente)
        res = self.client.post(self._url("aprobar"))
        self.assertIn(res.status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))

    def test_lider_no_aprueba_fase_aprobadores(self):
        self.client.force_authenticate(user=self.lider)
        res = self.client.post(self._url("aprobar"))
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_rechazo_por_aprobador(self):
        self.client.force_authenticate(user=self.subgerente)
        res = self.client.post(
            self._url("rechazar"),
            {"motivo_rechazo": "No aplica"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, Tarea.Estado.RECHAZADO)

    def test_sin_aprobadores_con_permiso_pasa_a_lider(self):
        # Subcampaña sin permiso para ningún superior: la tarea nace en LIDER.
        sub_sin_permiso = SubCampana.objects.create(
            campana=self.campana, nombre="Sub sin permiso", codigo="SUB_SP"
        )
        tarea2 = Tarea.objects.create(
            asunto="Sin aprobadores con permiso",
            descripcion="d",
            subcampana=sub_sin_permiso,
            estado=Tarea.Estado.EN_ESPERA_SUPERIORES,
            equipo=self.equipo,
        )
        tarea2.refresh_from_db()
        self.assertEqual(tarea2.paso_aprobacion, "LIDER")
        self.client.force_authenticate(user=self.lider)
        res = self.client.post(reverse("task-aprobar", args=[tarea2.id]))
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

    def test_aprobador_sin_permiso_aprobar_superior_no_puede(self):
        # El nivel del jefe está en la cadena, pero sin el permiso
        # "Aprobación como superior" no puede resolver la fase.
        nivel_jefe = self.jefe.niveles.select_related("nivel").first().nivel
        nivel_jefe.puede_aprobar_superior = False
        nivel_jefe.save(update_fields=["puede_aprobar_superior"])

        self.client.force_authenticate(user=self.jefe)
        res = self.client.post(self._url("aprobar"))
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_sin_niveles_con_permiso_aprobar_superior_pasa_a_lider(self):
        # Si ningún superior de la cadena tiene el permiso, no hay aprobadores
        # elegibles: la solicitud pasa directo a revisión del líder.
        for usuario in (self.jefe, self.subgerente, self.gerente):
            nivel = usuario.niveles.select_related("nivel").first().nivel
            nivel.puede_aprobar_superior = False
            nivel.save(update_fields=["puede_aprobar_superior"])

        tarea3 = Tarea.objects.create(
            asunto="Sin permiso de aprobación como superior",
            descripcion="d",
            subcampana=self.sub,
            estado=Tarea.Estado.EN_ESPERA_SUPERIORES,
            equipo=self.equipo,
        )
        tarea3.refresh_from_db()
        self.assertEqual(tarea3.paso_aprobacion, "LIDER")
        self.assertEqual(tarea3.estado, Tarea.Estado.EN_ESPERA_EQUIPO)

    def test_aprobador_ve_solicitudes_del_equipo(self):
        self.client.force_authenticate(user=self.gerente)

        # En el listado normal de /tareas solo ve solicitudes de su equipo.
        res = self.client.get(reverse("task-list"))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertNotIn(self.tarea.id, {t["id"] for t in res.data})

        # En la bandeja de aprobaciones conserva la visibilidad por jerarquía.
        res = self.client.get(reverse("task-list"), {"bandeja": "1"})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn(self.tarea.id, {t["id"] for t in res.data})

    def test_filtro_por_campana_y_subcampana(self):
        otra_campana = Campana.objects.create(nombre="Otra Camp", codigo="OTRA_CAMP")
        otra_sub = SubCampana.objects.create(campana=otra_campana, nombre="Otra Sub", codigo="OTRA_SUB")
        # El gerente necesita permiso para ver la solicitud de la otra subcampaña.
        PermisoCampana.objects.create(usuario=self.gerente, subcampana=otra_sub)
        tarea_otra = Tarea.objects.create(
            asunto="Otra subcampana",
            descripcion="d",
            subcampana=otra_sub,
            estado=Tarea.Estado.EN_ESPERA_SUPERIORES,
            equipo=self.equipo,
        )

        self.client.force_authenticate(user=self.gerente)

        res = self.client.get(
            reverse("task-list"),
            {"bandeja": "1", "subcampana": self.sub.id},
        )
        ids = {t["id"] for t in res.data}
        self.assertIn(self.tarea.id, ids)
        self.assertNotIn(tarea_otra.id, ids)

        res = self.client.get(
            reverse("task-list"),
            {"bandeja": "1", "campana": otra_campana.id},
        )
        ids = {t["id"] for t in res.data}
        self.assertIn(tarea_otra.id, ids)
        self.assertNotIn(self.tarea.id, ids)

    def test_equipo_gerente_pasa_directo_a_revision_del_lider(self):
        # Un equipo de gerente no tiene aprobadores: la tarea nace en fase LIDER.
        equipo_ger = Equipo.objects.create(nombre="Equipo Ger AE", lider=self.gerente)
        tarea_ger = Tarea.objects.create(
            asunto="Solicitud gerente",
            descripcion="d",
            subcampana=self.sub,
            estado=Tarea.Estado.EN_ESPERA_SUPERIORES,
            equipo=equipo_ger,
        )
        tarea_ger.refresh_from_db()
        self.assertEqual(tarea_ger.paso_aprobacion, "LIDER")
        self.assertEqual(tarea_ger.estado, Tarea.Estado.EN_ESPERA_EQUIPO)

        self.client.force_authenticate(user=self.gerente)
        res = self.client.post(reverse("task-aprobar", args=[tarea_ger.id]))
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        tarea_ger.refresh_from_db()
        self.assertEqual(tarea_ger.estado, Tarea.Estado.APROBADO)
        self.assertEqual(tarea_ger.paso_aprobacion, "COMPLETADO")

    def test_solicitante_superior_con_autoaprobacion_pasa_a_lider(self):
        # Un superior con auto_aprobar que crea la solicitud omite aprobadores.
        nivel_gerente = UserNivel.objects.select_related("nivel").get(
            usuario=self.gerente
        ).nivel
        nivel_gerente.auto_aprobar = True
        nivel_gerente.save(update_fields=["auto_aprobar"])

        tarea = Tarea.objects.create(
            asunto="Solicitud de superior auto",
            descripcion="d",
            subcampana=self.sub,
            estado=Tarea.Estado.EN_ESPERA_SUPERIORES,
            equipo=self.equipo,
            solicitante=self.gerente,
        )
        tarea.refresh_from_db()
        self.assertEqual(tarea.paso_aprobacion, "LIDER")
        self.assertEqual(tarea.estado, Tarea.Estado.EN_ESPERA_EQUIPO)

    def test_solicitante_superior_sin_autoaprobacion_pasa_por_aprobadores(self):
        # Sin auto_aprobar, aunque sea superior, se revisa por aprobadores.
        tarea = Tarea.objects.create(
            asunto="Solicitud de superior normal",
            descripcion="d",
            subcampana=self.sub,
            estado=Tarea.Estado.EN_ESPERA_SUPERIORES,
            equipo=self.equipo,
            solicitante=self.gerente,
        )
        tarea.refresh_from_db()
        self.assertEqual(tarea.paso_aprobacion, "APROBADORES")
        self.assertEqual(tarea.estado, Tarea.Estado.EN_ESPERA_SUPERIORES)

    def _crear_equipo_auto(self, nombre="Equipo Auto Sub"):
        """Crea una solicitud de un superior con auto_aprobar a un equipo inferior.

        Devuelve (líder del equipo, tarea).
        """
        nivel_gerente = UserNivel.objects.select_related("nivel").get(
            usuario=self.gerente
        ).nivel
        nivel_gerente.auto_aprobar = True
        nivel_gerente.save(update_fields=["auto_aprobar"])

        equipo = Equipo.objects.create(nombre=nombre, lider=self.lider)
        tarea = Tarea.objects.create(
            asunto="Solicitud auto con superiores",
            descripcion="d",
            subcampana=self.sub,
            estado=Tarea.Estado.EN_ESPERA_SUPERIORES,
            equipo=equipo,
            solicitante=self.gerente,
        )
        tarea.refresh_from_db()
        return self.lider, tarea

    def test_superior_no_ve_autoaprobada_en_bandeja(self):
        _, tarea = self._crear_equipo_auto("Equipo Auto Ver")
        self.assertEqual(tarea.paso_aprobacion, "LIDER")

        self.client.force_authenticate(user=self.jefe)
        res = self.client.get(reverse("task-list"), {"estado": "EN_ESPERA_SUPERIORES,EN_ESPERA_EQUIPO"})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertNotIn(tarea.id, {t["id"] for t in res.data})

    def test_superior_no_aprueba_autoaprobada(self):
        _, tarea = self._crear_equipo_auto("Equipo Auto Aprobar")
        self.client.force_authenticate(user=self.jefe)
        res = self.client.post(reverse("task-aprobar", args=[tarea.id]))
        self.assertIn(
            res.status_code,
            (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND),
        )
        tarea.refresh_from_db()
        self.assertEqual(tarea.estado, Tarea.Estado.EN_ESPERA_EQUIPO)
        self.assertEqual(tarea.paso_aprobacion, "LIDER")

    def test_superior_rechaza_autoaprobada(self):
        _, tarea = self._crear_equipo_auto("Equipo Auto Rechazar")
        self.client.force_authenticate(user=self.jefe)
        res = self.client.post(
            reverse("task-rechazar", args=[tarea.id]),
            {"motivo_rechazo": "No aplica"},
            format="json",
        )
        self.assertIn(
            res.status_code,
            (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND),
        )
        tarea.refresh_from_db()
        self.assertEqual(tarea.estado, Tarea.Estado.EN_ESPERA_EQUIPO)

    def test_lider_sigue_aprobando_autoaprobada(self):
        lider_auto, tarea = self._crear_equipo_auto("Equipo Auto Lider")
        self.client.force_authenticate(user=lider_auto)
        res = self.client.post(reverse("task-aprobar", args=[tarea.id]))
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        tarea.refresh_from_db()
        self.assertEqual(tarea.estado, Tarea.Estado.APROBADO)

    def test_tareas_solo_muestran_solicitudes_del_equipo_propio(self):
        lider_auto, tarea = self._crear_equipo_auto("Equipo Auto Desarrollo")
        self.client.force_authenticate(user=lider_auto)
        res = self.client.post(reverse("task-aprobar", args=[tarea.id]))
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

        # El superior no integra el equipo asignado: no aparece en /tareas.
        self.client.force_authenticate(user=self.jefe)
        res = self.client.get(
            reverse("task-list"),
            {
                "estado": ["APROBADO", "EN_DESARROLLO"],
                "excluir_espera": "1",
            },
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertNotIn(tarea.id, {t["id"] for t in res.data})

        # El líder del equipo sí la ve en su listado normal y en su detalle.
        self.client.force_authenticate(user=lider_auto)
        res = self.client.get(
            reverse("task-list"),
            {
                "estado": ["APROBADO", "EN_DESARROLLO"],
                "excluir_espera": "1",
            },
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn(tarea.id, {t["id"] for t in res.data})

    def test_tarea_normal_en_lider_no_es_pendiente_para_superior(self):
        # Un superior resuelve la fase APROBADORES de una solicitud normal.
        self.client.force_authenticate(user=self.jefe)
        res = self.client.post(reverse("task-aprobar", args=[self.tarea.id]))
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

        # Queda en revisión del líder; no vuelve a contarse como pendiente para
        # el resto de superiores (solo seguimiento).
        self.client.force_authenticate(user=self.gerente)
        res = self.client.get(reverse("task-list"), {"estado": "EN_ESPERA_SUPERIORES,EN_ESPERA_EQUIPO"})
        self.assertNotIn(self.tarea.id, {t["id"] for t in res.data})


class TicketSecuencialTestCase(CalendarioTestMixin, TestCase):

    def setUp(self):
        self.lider = _crear_usuario("lider-ticket@empresa.com")
        campana = Campana.objects.create(nombre="Campana Ticket", codigo="CAMP_TICKET")
        self.subcampana = SubCampana.objects.create(
            campana=campana, nombre="Sub Ticket", codigo="SUB_TICKET"
        )
        self.equipo = Equipo.objects.create(nombre="Equipo Ticket", lider=self.lider)

    def _crear_tarea(self, asunto="Ticket"):
        return Tarea.objects.create(
            asunto=asunto,
            descripcion="d",
            subcampana=self.subcampana,
            equipo=self.equipo,
        )

    def test_tickets_diarios_secuenciales_y_unicos(self):
        tareas = [self._crear_tarea(f"Ticket {i}") for i in range(5)]

        tickets = [t.ticket for t in tareas]
        self.assertEqual(len(tickets), len(set(tickets)))
        self.assertTrue(all(ticket.startswith(tickets[0][:8]) for ticket in tickets))

        secuencias = [int(ticket[8:]) for ticket in tickets]
        self.assertEqual(secuencias, list(range(secuencias[0], secuencias[0] + 5)))

    def test_continua_desde_el_maximo_ticket_existente(self):
        prefijo = timezone.localdate().strftime("%Y%m%d")
        Tarea.objects.create(
            asunto="Histórica",
            descripcion="d",
            subcampana=self.subcampana,
            equipo=self.equipo,
            ticket=f"{prefijo}00042",
        )

        nueva = self._crear_tarea()

        self.assertEqual(nueva.ticket, f"{prefijo}00043")

    def test_codigos_de_subtarea_secuenciales_por_tarea(self):
        tarea = self._crear_tarea()

        primera = Subtarea.objects.create(
            tarea=tarea, descripcion="Primera", peso=1
        )
        primera.asignados.set([self.lider])
        segunda = Subtarea.objects.create(
            tarea=tarea, descripcion="Segunda", peso=1
        )
        segunda.asignados.set([self.lider])

        self.assertEqual(primera.codigo, f"{tarea.ticket}-001")
        self.assertEqual(segunda.codigo, f"{tarea.ticket}-002")

    def test_standby_exige_motivo(self):
        tarea = self._crear_tarea()
        subtarea = Subtarea(
            tarea=tarea,
            descripcion="Pausa",
            peso=1,
            estado=Subtarea.Estado.STAND_BY,
            motivo_standby="",
        )

        with self.assertRaises(ValidationError):
            subtarea.full_clean()


class CancelacionTareaTestCase(CalendarioTestMixin, APITestCase):

    def setUp(self):
        self.admin = _crear_usuario("admin-cancel@empresa.com")
        _asignar_rol(self.admin, "Administrador")
        self.miembro = _crear_usuario("miembro-cancel@empresa.com")

        campana = Campana.objects.create(nombre="Campana Cancel", codigo="CAMP_CANCEL")
        self.subcampana = SubCampana.objects.create(
            campana=campana, nombre="Sub Cancel", codigo="SUB_CANCEL"
        )
        self.equipo = Equipo.objects.create(
            nombre="Equipo Cancel", lider=self.miembro
        )
        self.tarea = Tarea.objects.create(
            asunto="Solicitud cancelable",
            descripcion="d",
            subcampana=self.subcampana,
            equipo=self.equipo,
            estado=Tarea.Estado.EN_ESPERA_SUPERIORES,
        )

    def _url(self):
        return reverse("task-detail", args=[self.tarea.id])

    def test_admin_cancela_logicamente_sin_borrar(self):
        self.client.force_authenticate(user=self.admin)

        res = self.client.delete(
            self._url(),
            {"motivo_cancelacion": "Duplicada"},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertTrue(Tarea.objects.filter(pk=self.tarea.pk).exists())

        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, Tarea.Estado.CANCELADO)
        self.assertFalse(self.tarea.activo)
        self.assertEqual(self.tarea.motivo_cancelacion, "Duplicada")
        self.assertEqual(self.tarea.inactivada_por, self.admin)
        self.assertIsNotNone(self.tarea.fecha_inactivacion)
        self.assertEqual(res.data["motivo_cancelacion"], "Duplicada")

        self.assertTrue(
            TareaLog.objects.filter(
                tarea=self.tarea,
                tipo_evento=TareaLog.TipoEvento.CANCELACION,
            ).exists()
        )

    def test_no_admin_no_puede_cancelar(self):
        self.client.force_authenticate(user=self.miembro)

        res = self.client.delete(
            self._url(),
            {"motivo_cancelacion": "No permitido"},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, Tarea.Estado.EN_ESPERA_EQUIPO)

    def test_cancelar_exige_motivo(self):
        self.client.force_authenticate(user=self.admin)

        res = self.client.delete(self._url(), {}, format="json")

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, Tarea.Estado.EN_ESPERA_EQUIPO)

    def test_no_cancela_solucionada_ni_repetida(self):
        self.client.force_authenticate(user=self.admin)

        self.tarea.estado = Tarea.Estado.SOLUCIONADO
        self.tarea.save(update_fields=["estado"])

        res = self.client.delete(
            self._url(),
            {"motivo_cancelacion": "Ya terminó"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        self.tarea.estado = Tarea.Estado.EN_DESARROLLO
        self.tarea.save(update_fields=["estado"])

        res = self.client.delete(
            self._url(),
            {"motivo_cancelacion": "Primera cancelación"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

        res = self.client.delete(
            self._url(),
            {"motivo_cancelacion": "Segunda cancelación"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_contador_de_tarea_cancelada_esta_inactivo(self):
        from .services.cancelacion import cancelar_tarea
        from .services.tiempo_laboral import obtener_contador_tarea

        cancelada = cancelar_tarea(self.tarea, self.admin, "Cancelada en prueba")
        contador = obtener_contador_tarea(cancelada)

        self.assertFalse(contador["activo"])
        self.assertTrue(contador["finalizado"])
        self.assertEqual(contador["segundos_restantes"], 0)
        self.assertIsNone(contador["tiempo_tomado_segundos"])


class ContadorEstadosTerminalesTestCase(CalendarioTestMixin, TestCase):
    """Los contadores no deben seguir activos al cerrar tareas."""

    def setUp(self):
        self.lider = _crear_usuario("lidercontador@empresa.com")
        _asignar_rol(self.lider, "GTR")
        self.miembro = _crear_usuario("miembrocontador@empresa.com")

        self.equipo = Equipo.objects.create(
            nombre="Equipo contador terminal",
            lider=self.lider,
        )
        self.campana = Campana.objects.create(
            nombre="Camp contador",
            codigo="CAMP_CONT",
        )
        self.subcampana = SubCampana.objects.create(
            campana=self.campana,
            nombre="Sub contador",
            codigo="SUB_CONT",
        )
        self.tarea = Tarea.objects.create(
            asunto="Tarea contador",
            descripcion="d",
            equipo=self.equipo,
            subcampana=self.subcampana,
            estado=Tarea.Estado.EN_DESARROLLO,
            fecha_inicio=timezone.now() - timedelta(hours=2),
            fecha_entrega_aproximada=timezone.now() + timedelta(hours=2),
        )

    def test_reapertura_pendiente_congela_contador(self):
        from .services.tiempo_laboral import obtener_contador_tarea

        self.tarea.estado = Tarea.Estado.REAPERTURA_PENDIENTE
        self.tarea.save(update_fields=["estado"])

        contador = obtener_contador_tarea(self.tarea)

        self.assertFalse(contador["activo"])
        self.assertTrue(contador["pausado"])
        self.assertFalse(contador["finalizado"])
        self.assertEqual(contador["segundos_restantes"], 0)

    def test_cancelada_con_subtarea_standby_esta_finalizada(self):
        from .services.tiempo_laboral import obtener_contador_tarea

        subtarea = Subtarea.objects.create(
            tarea=self.tarea,
            descripcion="Sub en pausa",
            peso=1,
            estado=Subtarea.Estado.STAND_BY,
            motivo_standby="pausa",
            fecha_standby=timezone.now() - timedelta(hours=1),
        )
        subtarea.asignados.set([self.miembro])
        self.tarea.estado = Tarea.Estado.CANCELADO
        self.tarea.save(update_fields=["estado"])

        contador = obtener_contador_tarea(self.tarea)

        self.assertFalse(contador["activo"])
        self.assertTrue(contador["finalizado"])
        self.assertFalse(contador["pausado"])
        self.assertEqual(contador["segundos_restantes"], 0)

    def test_rechazada_esta_finalizada(self):
        from .services.tiempo_laboral import obtener_contador_tarea

        self.tarea.estado = Tarea.Estado.RECHAZADO
        self.tarea.save(update_fields=["estado"])

        contador = obtener_contador_tarea(self.tarea)

        self.assertFalse(contador["activo"])
        self.assertTrue(contador["finalizado"])
        self.assertEqual(contador["segundos_restantes"], 0)

    def test_subtarea_bajo_tarea_cancelada_esta_inactiva(self):
        from .services.tiempo_laboral import obtener_contador_subtarea

        subtarea = Subtarea.objects.create(
            tarea=self.tarea,
            descripcion="Sub en desarrollo",
            peso=1,
            estado=Subtarea.Estado.EN_DESARROLLO,
            fecha_inicio=timezone.now() - timedelta(hours=1),
        )
        subtarea.asignados.set([self.miembro])
        self.tarea.estado = Tarea.Estado.CANCELADO
        self.tarea.save(update_fields=["estado"])

        contador = obtener_contador_subtarea(subtarea)

        self.assertFalse(contador["activo"])
        self.assertTrue(contador["finalizado"])
        self.assertEqual(contador["segundos_restantes"], 0)


class ConfiguracionAdjuntosYCorreoTestCase(CalendarioTestMixin, APITestCase):

    def setUp(self):
        self.admin = _crear_usuario("admin-config@empresa.com")
        _asignar_rol(self.admin, "Administrador")
        self.usuario = _crear_usuario("user-config@empresa.com")
        _asignar_rol(self.usuario, "MIEMBRO")
        ConfiguracionAprobacion.objects.update_or_create(
            pk=1, defaults={"max_adjunto_mb": 10}
        )
        ConfiguracionCorreo.objects.update_or_create(
            pk=1, defaults={"resend_api_key": "", "from_email": ""}
        )

    def test_endpoint_publico_max_adjunto(self):
        ConfiguracionAprobacion.objects.filter(pk=1).update(max_adjunto_mb=25)
        self.client.force_authenticate(user=self.usuario)

        res = self.client.get("/api/tasks/configuracion-aprobacion/publica/")

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["max_adjunto_mb"], 25)

    def test_admin_actualiza_max_adjunto_y_valida_rango(self):
        self.client.force_authenticate(user=self.admin)
        url = "/api/tasks/configuracion-aprobacion/1/"

        res = self.client.patch(url, {"max_adjunto_mb": 30}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(
            ConfiguracionAprobacion.obtener().max_adjunto_mb, 30
        )

        res = self.client.patch(url, {"max_adjunto_mb": 51}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        res = self.client.patch(url, {"max_adjunto_mb": 0}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_usuario_no_admin_no_lee_ni_edita_configuracion(self):
        self.client.force_authenticate(user=self.usuario)
        res = self.client.get("/api/tasks/configuracion-aprobacion/1/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        res = self.client.patch(
            "/api/tasks/configuracion-aprobacion/1/",
            {"max_adjunto_mb": 20},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_validar_archivos_usa_limite_configurado(self):
        from rest_framework.exceptions import ValidationError as DRFValidationError
        from .services.archivos import validar_archivos

        ConfiguracionAprobacion.objects.filter(pk=1).update(max_adjunto_mb=1)
        archivo = SimpleUploadedFile(
            "grande.txt", b"a" * (2 * 1024 * 1024), content_type="text/plain"
        )
        with self.assertRaisesMessage(DRFValidationError, "1 MB"):
            validar_archivos([archivo])

        ConfiguracionAprobacion.objects.filter(pk=1).update(max_adjunto_mb=3)
        validar_archivos([archivo])

        ConfiguracionAprobacion.objects.filter(pk=1).update(max_adjunto_mb=1)
        parte = b"a" * (600 * 1024)
        a1 = SimpleUploadedFile("a.txt", parte, content_type="text/plain")
        a2 = SimpleUploadedFile("b.txt", parte, content_type="text/plain")
        with self.assertRaisesMessage(DRFValidationError, "1 MB en total"):
            validar_archivos([a1, a2])

    def test_credenciales_no_exponen_api_key_y_conservan_si_vacia(self):
        self.client.force_authenticate(user=self.admin)
        url = "/api/tasks/configuracion-correo/1/"

        res = self.client.patch(
            url,
            {
                "from_email": "MF Tasks <no-reply@mf.com>",
                "resend_api_key": "re_secreta",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertNotIn("resend_api_key", res.data)
        self.assertTrue(res.data["resend_api_key_configurada"])
        self.assertEqual(res.data["from_email"], "MF Tasks <no-reply@mf.com>")
        self.assertEqual(
            ConfiguracionCorreo.obtener().resend_api_key, "re_secreta"
        )

        res = self.client.patch(
            url, {"from_email": "otro@mf.com"}, format="json"
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(
            ConfiguracionCorreo.obtener().resend_api_key, "re_secreta"
        )

        res = self.client.patch(url, {"limpiar_api_key": True}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertFalse(res.data["resend_api_key_configurada"])
        self.assertEqual(ConfiguracionCorreo.obtener().resend_api_key, "")

    def test_credenciales_valida_remitente_y_permite_no_admin(self):
        self.client.force_authenticate(user=self.admin)
        res = self.client.patch(
            "/api/tasks/configuracion-correo/1/",
            {"from_email": "no-es-correo"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        self.client.force_authenticate(user=self.usuario)
        res = self.client.get("/api/tasks/configuracion-correo/1/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        res = self.client.patch(
            "/api/tasks/configuracion-correo/1/",
            {"from_email": "x@y.com"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_obtener_configuracion_correo_db_sobre_entorno(self):
        from .tasks import obtener_configuracion_correo

        ConfiguracionCorreo.objects.filter(pk=1).update(
            resend_api_key="", from_email=""
        )
        with patch.dict(
            "os.environ",
            {
                "RESEND_API_KEY": "env-key",
                "DEFAULT_FROM_EMAIL": "env@mf.com",
            },
            clear=False,
        ), override_settings(
            ANYMAIL={"RESEND_API_KEY": "settings-key"},
            DEFAULT_FROM_EMAIL="settings@mf.com",
        ):
            config = obtener_configuracion_correo()
            self.assertEqual(config["api_key"], "env-key")
            self.assertEqual(config["from_email"], "env@mf.com")

            ConfiguracionCorreo.objects.filter(pk=1).update(
                resend_api_key="db-key", from_email="db@mf.com"
            )
            config = obtener_configuracion_correo()
            self.assertEqual(config["api_key"], "db-key")
            self.assertEqual(config["from_email"], "db@mf.com")

    def test_probar_envio_usa_configuracion_y_es_solo_admin(self):
        ConfiguracionCorreo.objects.filter(pk=1).update(
            resend_api_key="re_test", from_email="MF <no-reply@mf.com>"
        )
        self.client.force_authenticate(user=self.admin)

        with patch("tasks.tasks.resend.Emails.send") as mock_send:
            res = self.client.post(
                "/api/tasks/configuracion-correo/1/probar/",
                {"destinatario": "destino@mf.com"},
                format="json",
            )

        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        mock_send.assert_called_once()
        payload = mock_send.call_args[0][0]
        self.assertEqual(payload["from"], "MF <no-reply@mf.com>")
        self.assertEqual(payload["to"], ["destino@mf.com"])

        ConfiguracionCorreo.objects.filter(pk=1).update(resend_api_key="")
        with patch.dict(
            "os.environ",
            {"RESEND_API_KEY": "", "DEFAULT_FROM_EMAIL": ""},
            clear=False,
        ), override_settings(ANYMAIL={}, DEFAULT_FROM_EMAIL=""):
            res = self.client.post(
                "/api/tasks/configuracion-correo/1/probar/",
                {"destinatario": "destino@mf.com"},
                format="json",
            )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        self.client.force_authenticate(user=self.usuario)
        res = self.client.post(
            "/api/tasks/configuracion-correo/1/probar/",
            {"destinatario": "destino@mf.com"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)


class CatalogosTareaTestCase(CalendarioTestMixin, APITestCase):

    def setUp(self):
        self.user = _crear_usuario("catalogos@empresa.com")

    def test_tipos_solicitud_requiere_autenticacion(self):
        res = self.client.get("/api/tasks/tipos-solicitud/")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_tipos_solicitud_lista_codigos(self):
        self.client.force_authenticate(self.user)
        res = self.client.get("/api/tasks/tipos-solicitud/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        codigos = {item["codigo"] for item in res.data}
        self.assertTrue({"REPORTE", "OTROS"}.issubset(codigos))

    def test_prioridades_lista_codigos(self):
        self.client.force_authenticate(self.user)
        res = self.client.get("/api/tasks/prioridades/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        codigos = {item["codigo"] for item in res.data}
        self.assertTrue(
            {"BAJA", "MEDIA", "ALTA", "URGENTE"}.issubset(codigos)
        )

class CentroSolicitudesSuperiorTestCase(CalendarioTestMixin, APITestCase):

    def setUp(self):
        self.campana = Campana.objects.create(
            nombre="Campana Centro Sup", codigo="CAMP_CENTRO_SUP"
        )
        self.sub_permitida = SubCampana.objects.create(
            campana=self.campana, nombre="Sub Permitida", codigo="SUB_PERM"
        )
        self.sub_no_permitida = SubCampana.objects.create(
            campana=self.campana, nombre="Sub No Permitida", codigo="SUB_NO_PERM"
        )

        self.superior = _crear_usuario("superior-centro@empresa.com")
        _asignar_rol(self.superior, "JEFE")
        self.subordinado = _crear_usuario("subordinado-centro@empresa.com")
        _asignar_rol(self.subordinado, "GTR")

        nivel_superior = UserNivel.objects.select_related("nivel").get(
            usuario=self.superior
        ).nivel
        nivel_superior.ver_solicitudes_como_superior = True
        nivel_superior.save(update_fields=["ver_solicitudes_como_superior"])

        PermisoCampana.objects.create(
            usuario=self.superior, subcampana=self.sub_permitida
        )

        self.equipo = Equipo.objects.create(
            nombre="Equipo Centro Sup", lider=self.subordinado
        )
        self.tarea_permitida = Tarea.objects.create(
            asunto="Visible por subcampana",
            descripcion="d",
            subcampana=self.sub_permitida,
            equipo=self.equipo,
            solicitante=self.subordinado,
        )
        self.tarea_no_permitida = Tarea.objects.create(
            asunto="Fuera de subcampana",
            descripcion="d",
            subcampana=self.sub_no_permitida,
            equipo=self.equipo,
            solicitante=self.subordinado,
        )

    def test_vista_superior_filtra_por_subcampania_permitida(self):
        self.client.force_authenticate(user=self.superior)
        res = self.client.get(reverse("task-list"), {"vista_superior": "1"})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        ids = {t["id"] for t in res.data}
        self.assertIn(self.tarea_permitida.id, ids)
        self.assertNotIn(self.tarea_no_permitida.id, ids)

    def test_vista_superior_requiere_permiso_del_nivel(self):
        nivel_superior = UserNivel.objects.select_related("nivel").get(
            usuario=self.superior
        ).nivel
        nivel_superior.ver_solicitudes_como_superior = False
        nivel_superior.save(update_fields=["ver_solicitudes_como_superior"])

        self.client.force_authenticate(user=self.superior)
        res = self.client.get(reverse("task-list"), {"vista_superior": "1"})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 0)

    def test_superior_no_accede_al_detalle_pero_si_al_historial_de_su_centro(self):
        self.client.force_authenticate(user=self.superior)
        detalle = self.client.get(
            reverse("task-detail", args=[self.tarea_permitida.id])
        )
        self.assertEqual(detalle.status_code, status.HTTP_404_NOT_FOUND)
        logs = self.client.get(
            reverse("task-logs", args=[self.tarea_permitida.id])
        )
        self.assertEqual(logs.status_code, status.HTTP_200_OK)

        detalle_ajeno = self.client.get(
            reverse("task-detail", args=[self.tarea_no_permitida.id])
        )
        self.assertEqual(detalle_ajeno.status_code, status.HTTP_404_NOT_FOUND)
