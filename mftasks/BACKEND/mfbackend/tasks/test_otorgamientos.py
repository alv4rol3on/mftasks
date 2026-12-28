from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from .pruebas_calendario import CalendarioTestMixin

from usuarios.models import Equipo, EquipoMiembro, User

from .models import SolicitudOtorgamiento, Subtarea, Tarea, TareaLog


class OtorgamientosTestCase(CalendarioTestMixin, APITestCase):
    def setUp(self):
        self.lider = User.objects.create_user(
            email="lider-ot@test.com",
            nombres="Lider",
            apellidos="Uno",
            password="segura-123",
        )
        self.sublider = User.objects.create_user(
            email="sublider-ot@test.com",
            nombres="Sublider",
            apellidos="Dos",
            password="segura-123",
        )
        self.miembro1 = User.objects.create_user(
            email="miembro1-ot@test.com",
            nombres="Miembro",
            apellidos="Uno",
            password="segura-123",
        )
        self.miembro2 = User.objects.create_user(
            email="miembro2-ot@test.com",
            nombres="Miembro",
            apellidos="Dos",
            password="segura-123",
        )
        self.externo = User.objects.create_user(
            email="externo-ot@test.com",
            nombres="Externo",
            apellidos="Tres",
            password="segura-123",
        )

        self.equipo = Equipo.objects.create(nombre="Equipo Ot", lider=self.lider)
        EquipoMiembro.objects.create(
            equipo=self.equipo,
            usuario=self.sublider,
            rol_en_equipo=EquipoMiembro.RolEnEquipo.SUB_LIDER,
            estado=EquipoMiembro.EstadoMiembro.ACTIVO,
        )
        EquipoMiembro.objects.create(
            equipo=self.equipo,
            usuario=self.miembro1,
            rol_en_equipo=EquipoMiembro.RolEnEquipo.MIEMBRO,
            estado=EquipoMiembro.EstadoMiembro.ACTIVO,
        )
        EquipoMiembro.objects.create(
            equipo=self.equipo,
            usuario=self.miembro2,
            rol_en_equipo=EquipoMiembro.RolEnEquipo.MIEMBRO,
            estado=EquipoMiembro.EstadoMiembro.ACTIVO,
        )

        self.tarea = Tarea.objects.create(
            asunto="Tarea otorgamiento",
            descripcion="d",
            equipo=self.equipo,
            estado=Tarea.Estado.EN_DESARROLLO,
        )
        self.subtarea = Subtarea.objects.create(
            tarea=self.tarea,
            descripcion="Subtarea otorgable",
            peso=1,
            estado=Subtarea.Estado.EN_DESARROLLO,
            fecha_inicio=timezone.localtime(timezone.now()),
        )
        self.subtarea.asignados.set([self.miembro1])

    def _crear_url(self):
        return (
            f"/api/tasks/tasks/{self.tarea.id}/subtareas/"
            f"{self.subtarea.id}/otorgamientos/"
        )

    def _aceptar_url(self, solicitud_id):
        return (
            f"/api/tasks/tasks/{self.tarea.id}/otorgamientos/"
            f"{solicitud_id}/aceptar/"
        )

    def _rechazar_url(self, solicitud_id):
        return (
            f"/api/tasks/tasks/{self.tarea.id}/otorgamientos/"
            f"{solicitud_id}/rechazar/"
        )

    def _solicitud(self, destinatario="__any__", motivo="Necesito apoyo"):
        payload = {"motivo": motivo}
        if destinatario != "__any__":
            payload["destinatario"] = destinatario
        return self.client.post(self._crear_url(), payload, format="json")

    def test_miembro_crea_solicitud_a_destinatario_especifico(self):
        self.client.force_authenticate(self.miembro1)
        res = self._solicitud(self.miembro2.id)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertEqual(res.data["estado"], "PENDIENTE")
        self.assertEqual(res.data["destinatario"], self.miembro2.id)
        self.assertFalse(res.data["es_cualquiera"])
        self.assertTrue(
            SolicitudOtorgamiento.objects.filter(
                subtarea=self.subtarea,
                destinatario=self.miembro2,
                estado=SolicitudOtorgamiento.Estado.PENDIENTE,
            ).exists()
        )

    def test_externo_no_puede_crear_solicitud(self):
        self.client.force_authenticate(self.externo)
        res = self._solicitud(self.miembro2.id)
        self.assertIn(
            res.status_code,
            (status.HTTP_400_BAD_REQUEST, status.HTTP_404_NOT_FOUND),
        )

    def test_motivo_es_obligatorio(self):
        self.client.force_authenticate(self.miembro1)
        res = self._solicitud(self.miembro2.id, motivo="   ")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_solo_una_pendiente_por_subtarea(self):
        self.client.force_authenticate(self.miembro1)
        self.assertEqual(self._solicitud(self.miembro2.id).status_code, 201)
        res = self._solicitud(self.lider.id)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_destinatario_acepta_y_reemplaza_asignados(self):
        self.client.force_authenticate(self.miembro1)
        res = self._solicitud(self.miembro2.id)
        solicitud_id = res.data["id"]

        self.client.force_authenticate(self.miembro2)
        res = self.client.post(
            self._aceptar_url(solicitud_id),
            {"motivo": "Puedo asumir la subtarea"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        solicitud = SolicitudOtorgamiento.objects.get(pk=solicitud_id)
        self.assertEqual(solicitud.estado, SolicitudOtorgamiento.Estado.ACEPTADA)
        self.assertEqual(solicitud.asignado_final_id, self.miembro2.id)
        self.assertEqual(solicitud.motivo_aceptacion, "Puedo asumir la subtarea")
        self.assertEqual(
            list(self.subtarea.asignados.values_list("id", flat=True)),
            [self.miembro2.id],
        )
        self.assertFalse(
            TareaLog.objects.filter(
                tarea=self.tarea,
                subtarea=self.subtarea,
            ).exists()
        )

    def test_aceptar_y_rechazar_requieren_motivo(self):
        self.client.force_authenticate(self.miembro1)
        solicitud_id = self._solicitud(self.miembro2.id).data["id"]

        self.client.force_authenticate(self.miembro2)
        res = self.client.post(self._aceptar_url(solicitud_id), {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        res = self.client.post(self._rechazar_url(solicitud_id), {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(
            SolicitudOtorgamiento.objects.filter(
                pk=solicitud_id,
                estado=SolicitudOtorgamiento.Estado.PENDIENTE,
            ).exists()
        )

    def test_lider_acepta_solicitud_especifica(self):
        self.client.force_authenticate(self.miembro1)
        solicitud_id = self._solicitud(self.miembro2.id).data["id"]

        self.client.force_authenticate(self.lider)
        res = self.client.post(
            self._aceptar_url(solicitud_id),
            {"motivo": "Aprobado por el líder"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.subtarea.refresh_from_db()
        self.assertEqual(
            list(self.subtarea.asignados.values_list("id", flat=True)),
            [self.miembro2.id],
        )

    def test_miembro_no_relacionado_no_puede_resolver(self):
        self.client.force_authenticate(self.miembro1)
        solicitud_id = self._solicitud(self.miembro2.id).data["id"]

        self.client.force_authenticate(self.miembro1)
        res = self.client.post(
            self._aceptar_url(solicitud_id),
            {"motivo": "Intento no permitido"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.client.force_authenticate(self.externo)
        res = self.client.post(
            self._rechazar_url(solicitud_id),
            {"motivo": "Intento externo"},
            format="json",
        )
        self.assertIn(
            res.status_code,
            (status.HTTP_400_BAD_REQUEST, status.HTTP_404_NOT_FOUND),
        )

    def test_destinatario_rechaza_y_no_cambian_asignados(self):
        self.client.force_authenticate(self.miembro1)
        solicitud_id = self._solicitud(self.miembro2.id).data["id"]

        self.client.force_authenticate(self.miembro2)
        res = self.client.post(
            self._rechazar_url(solicitud_id),
            {"motivo": "No tengo disponibilidad"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        solicitud = SolicitudOtorgamiento.objects.get(pk=solicitud_id)
        self.assertEqual(solicitud.estado, SolicitudOtorgamiento.Estado.RECHAZADA)
        self.assertEqual(solicitud.motivo_rechazo, "No tengo disponibilidad")
        self.assertEqual(
            list(self.subtarea.asignados.values_list("id", flat=True)),
            [self.miembro1.id],
        )

    def test_cualquiera_solo_lo_resuelve_lider_o_sublider(self):
        self.client.force_authenticate(self.miembro1)
        res = self._solicitud()
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        solicitud_id = res.data["id"]
        self.assertTrue(res.data["es_cualquiera"])

        self.client.force_authenticate(self.miembro2)
        res = self.client.post(
            self._aceptar_url(solicitud_id),
            {"usuario_id": self.miembro2.id, "motivo": "Intento no permitido"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        self.client.force_authenticate(self.sublider)
        res = self.client.post(
            self._aceptar_url(solicitud_id),
            {"motivo": "Falta asignar miembro"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        res = self.client.post(
            self._aceptar_url(solicitud_id),
            {"usuario_id": self.miembro2.id, "motivo": "Asignado por sublíder"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(
            list(self.subtarea.asignados.values_list("id", flat=True)),
            [self.miembro2.id],
        )
        solicitud = SolicitudOtorgamiento.objects.get(pk=solicitud_id)
        self.assertEqual(solicitud.estado, SolicitudOtorgamiento.Estado.ACEPTADA)
        self.assertEqual(solicitud.asignado_final_id, self.miembro2.id)
        self.assertEqual(solicitud.motivo_aceptacion, "Asignado por sublíder")

    def test_completar_subtarea_cancela_solicitudes_pendientes(self):
        self.client.force_authenticate(self.miembro1)
        solicitud_id = self._solicitud(self.miembro2.id).data["id"]

        res = self.client.post(
            f"/api/tasks/tasks/{self.tarea.id}/subtareas/{self.subtarea.id}/completar/",
            {},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        solicitud = SolicitudOtorgamiento.objects.get(pk=solicitud_id)
        self.assertEqual(solicitud.estado, SolicitudOtorgamiento.Estado.CANCELADA)

    def test_serializer_expone_pendientes_y_capacidad_solicitud(self):
        self.client.force_authenticate(self.miembro1)
        self._solicitud(self.miembro2.id)

        res = self.client.get(f"/api/tasks/tasks/{self.tarea.id}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        subtarea = next(
            s for s in res.data["subtareas"] if s["id"] == self.subtarea.id
        )
        self.assertEqual(len(subtarea["solicitudes_otorgamiento"]), 1)
        self.assertFalse(subtarea["puede_solicitar_otorgamiento"])
        self.assertFalse(subtarea["solicitudes_otorgamiento"][0]["puede_resolver"])
