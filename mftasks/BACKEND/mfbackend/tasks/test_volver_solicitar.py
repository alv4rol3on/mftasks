from rest_framework import status
from rest_framework.test import APITestCase

from entidades.models import Campana, SubCampana
from usuarios.models import Equipo, EquipoMiembro, Nivel, User, UserNivel

from .models import Tarea


class VolverASolicitarTestCase(APITestCase):
    def setUp(self):
        self.nivel_creador = Nivel.objects.create(
            nombre="Nivel Crea Volver",
            activo=True,
            puede_crear_solicitudes=True,
        )
        self.nivel_sin_permiso = Nivel.objects.create(
            nombre="Nivel Sin Crea Volver",
            activo=True,
            puede_crear_solicitudes=False,
        )

        self.creador = self._crear_usuario("creador-volver@test.com")
        UserNivel.objects.create(usuario=self.creador, nivel=self.nivel_creador)

        self.sin_permiso = self._crear_usuario("sin-permiso-volver@test.com")
        UserNivel.objects.create(
            usuario=self.sin_permiso,
            nivel=self.nivel_sin_permiso,
        )

        self.otro = self._crear_usuario("otro-volver@test.com")
        UserNivel.objects.create(usuario=self.otro, nivel=self.nivel_creador)

        self.lider = self._crear_usuario("lider-volver@test.com")
        self.equipo = Equipo.objects.create(
            nombre="Equipo Volver",
            lider=self.lider,
        )
        EquipoMiembro.objects.create(equipo=self.equipo, usuario=self.otro)
        self.campana = Campana.objects.create(
            nombre="Campana Volver",
            codigo="CAMP_VOLVER",
        )
        self.subcampana = SubCampana.objects.create(
            campana=self.campana,
            nombre="Sub Volver",
            codigo="SUB_VOLVER",
        )

        self.tarea_rechazada = Tarea.objects.create(
            asunto="Solicitud rechazada",
            descripcion="Descripción original",
            equipo=self.equipo,
            subcampana=self.subcampana,
            solicitante=self.creador,
            estado=Tarea.Estado.RECHAZADO,
        )

    def _crear_usuario(self, email):
        return User.objects.create_user(
            email=email,
            nombres="Usuario",
            apellidos="Prueba",
            password="segura-123",
        )

    def test_solicitante_con_permiso_puede_volver_a_solicitar(self):
        self.client.force_authenticate(user=self.creador)

        res = self.client.get("/api/tasks/tasks/?mis_solicitudes=1")

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        item = next(t for t in res.data if t["id"] == self.tarea_rechazada.id)
        self.assertTrue(item["puede_volver_solicitar"])
        self.assertEqual(item["campana"], self.campana.id)
        self.assertEqual(item["entidad"], self.campana.entidad_id)
        self.assertEqual(item["subcampana"], self.subcampana.id)

    def test_no_muestra_volver_a_solicitar_en_otro_estado(self):
        self.tarea_rechazada.estado = Tarea.Estado.SOLUCIONADO
        self.tarea_rechazada.save(update_fields=["estado"])
        self.client.force_authenticate(user=self.creador)

        res = self.client.get("/api/tasks/tasks/?mis_solicitudes=1")

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        item = next(t for t in res.data if t["id"] == self.tarea_rechazada.id)
        self.assertFalse(item["puede_volver_solicitar"])

    def test_solicitante_sin_permiso_no_puede_volver_a_solicitar(self):
        tarea = Tarea.objects.create(
            asunto="Rechazada sin permiso",
            descripcion="Desc",
            equipo=self.equipo,
            subcampana=self.subcampana,
            solicitante=self.sin_permiso,
            estado=Tarea.Estado.RECHAZADO,
        )
        self.client.force_authenticate(user=self.sin_permiso)

        res = self.client.get("/api/tasks/tasks/?mis_solicitudes=1")

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        item = next(t for t in res.data if t["id"] == tarea.id)
        self.assertFalse(item["puede_volver_solicitar"])

    def test_otro_usuario_no_puede_volver_a_solicitar(self):
        self.client.force_authenticate(user=self.otro)

        res = self.client.get("/api/tasks/tasks/")

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        item = next(t for t in res.data if t["id"] == self.tarea_rechazada.id)
        self.assertFalse(item["puede_volver_solicitar"])
