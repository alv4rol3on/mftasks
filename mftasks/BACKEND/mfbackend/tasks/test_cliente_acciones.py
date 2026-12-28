from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from usuarios.models import Equipo, EquipoMiembro, User

from .models import (
    ArchivoCierre,
    CierreTarea,
    ConfiguracionAprobacion,
    Subtarea,
    Tarea,
    TareaLog,
)
from .services.confirmacion import (
    confirmar_automaticamente,
    programar_confirmacion,
)
from .services.tiempo_laboral import sumar_tiempo_laboral
from .pruebas_calendario import CalendarioTestMixin


class ClienteAccionesTestCase(CalendarioTestMixin, APITestCase):
    def setUp(self):
        self.cliente = User.objects.create_user(
            email="cliente@test.com",
            nombres="Cliente",
            apellidos="Uno",
            password="segura-123",
            tipo_usuario="CLIENTE",
        )
        self.otro_cliente = User.objects.create_user(
            email="otro@test.com",
            nombres="Otro",
            apellidos="Cliente",
            password="segura-123",
            tipo_usuario="CLIENTE",
        )
        self.lider = User.objects.create_user(
            email="lider@test.com",
            nombres="Lider",
            apellidos="Equipo",
            password="segura-123",
        )
        self.equipo = Equipo.objects.create(nombre="Equipo Cliente", lider=self.lider)
        self.tarea = Tarea.objects.create(
            asunto="Solicitud cliente",
            descripcion="Descripcion",
            equipo=self.equipo,
            solicitante=self.cliente,
            estado=Tarea.Estado.EN_ESPERA_SUPERIORES,
        )

    def _auth(self, user=None):
        self.client.force_authenticate(user=user or self.cliente)

    def test_cliente_cancela_antes_de_iniciar(self):
        self._auth()
        res = self.client.delete(
            f"/api/tasks/tasks/{self.tarea.id}/",
            {"motivo_cancelacion": "Ya no lo necesito"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, Tarea.Estado.CANCELADO)
        self.assertFalse(self.tarea.activo)

    def test_cliente_no_cancela_en_desarrollo(self):
        self.tarea.estado = Tarea.Estado.EN_DESARROLLO
        self.tarea.save(update_fields=["estado"])
        self._auth()
        res = self.client.delete(
            f"/api/tasks/tasks/{self.tarea.id}/",
            {"motivo_cancelacion": "Ya no lo necesito"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, Tarea.Estado.EN_DESARROLLO)

    def test_otro_cliente_no_cancela(self):
        self._auth(self.otro_cliente)
        res = self.client.delete(
            f"/api/tasks/tasks/{self.tarea.id}/",
            {"motivo_cancelacion": "No es mía"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_cliente_agrega_informacion_y_archivo(self):
        self._auth()
        archivo = SimpleUploadedFile("nota.txt", b"contenido", content_type="text/plain")
        res = self.client.post(
            f"/api/tasks/tasks/{self.tarea.id}/informacion-adicional/",
            {"detalle": "Adjunto información", "archivos": archivo},
            format="multipart",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        log = TareaLog.objects.get(
            tarea=self.tarea,
            tipo_evento=TareaLog.TipoEvento.INFORMACION_ADICIONAL,
        )
        self.assertTrue(
            TareaLog.objects.filter(
                tarea=self.tarea,
                tipo_evento=TareaLog.TipoEvento.INFORMACION_ADICIONAL,
            ).exists()
        )
        self.assertEqual(self.tarea.archivos.count(), 1)
        self.assertEqual(self.tarea.archivos.first().informacion_log_id, log.id)

    def test_cliente_ve_su_informacion_agregada(self):
        self._auth()
        archivo = SimpleUploadedFile("mi-dato.txt", b"dato", content_type="text/plain")
        res = self.client.post(
            f"/api/tasks/tasks/{self.tarea.id}/informacion-adicional/",
            {"detalle": "Mi nota", "archivos": archivo},
            format="multipart",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        res = self.client.get(
            f"/api/tasks/tasks/{self.tarea.id}/informacion-cliente/"
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 1)
        self.assertEqual(res.data[0]["detalle"], "Mi nota")
        self.assertEqual(len(res.data[0]["archivos"]), 1)

    def test_miembro_del_equipo_ve_informacion_cliente(self):
        miembro = User.objects.create_user(
            email="miembro@test.com",
            nombres="Miembro",
            apellidos="Equipo",
            password="segura-123",
        )
        EquipoMiembro.objects.create(equipo=self.equipo, usuario=miembro)
        self._auth()
        archivo = SimpleUploadedFile("datos.txt", b"datos", content_type="text/plain")
        res = self.client.post(
            f"/api/tasks/tasks/{self.tarea.id}/informacion-adicional/",
            {"detalle": "Datos faltantes", "archivos": archivo},
            format="multipart",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        self._auth(miembro)
        res = self.client.get(
            f"/api/tasks/tasks/{self.tarea.id}/informacion-cliente/"
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 1)
        self.assertEqual(res.data[0]["detalle"], "Datos faltantes")
        self.assertEqual(len(res.data[0]["archivos"]), 1)
        self.assertEqual(res.data[0]["archivos"][0]["nombre"], "datos.txt")

    def test_informacion_rechaza_extension(self):
        self._auth()
        archivo = SimpleUploadedFile("malware.exe", b"x", content_type="application/octet-stream")
        res = self.client.post(
            f"/api/tasks/tasks/{self.tarea.id}/informacion-adicional/",
            {"archivos": archivo},
            format="multipart",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def _tarea_solucionada(self, **kwargs):
        ahora = timezone.localtime(timezone.now())
        datos = {
            "asunto": "Solucionada",
            "descripcion": "Descripcion",
            "equipo": self.equipo,
            "solicitante": self.cliente,
            "estado": Tarea.Estado.EN_REVISION_FINAL,
            "fecha_solucion": ahora,
            "confirmacion_cliente": Tarea.ConfirmacionCliente.PENDIENTE,
            "fecha_limite_confirmacion": ahora + timedelta(days=5),
        }
        datos.update(kwargs)
        return Tarea.objects.create(**datos)

    def test_cliente_confirma_solucion(self):
        tarea = self._tarea_solucionada()
        self._auth()
        res = self.client.post(f"/api/tasks/tasks/{tarea.id}/confirmar-solucion/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        tarea.refresh_from_db()
        self.assertEqual(tarea.confirmacion_cliente, "CONFIRMADA")
        self.assertEqual(tarea.estado, Tarea.Estado.SOLUCIONADO)
        self.assertIsNotNone(tarea.fecha_confirmacion_cliente)
        self.assertTrue(
            TareaLog.objects.filter(
                tarea=tarea,
                tipo_evento=TareaLog.TipoEvento.CONFIRMACION_CLIENTE,
            ).exists()
        )

    def test_cliente_solicita_reapertura(self):
        tarea = self._tarea_solucionada()
        self._auth()
        res = self.client.post(
            f"/api/tasks/tasks/{tarea.id}/reabrir/",
            {"motivo": "El error continúa"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        tarea.refresh_from_db()
        self.assertEqual(tarea.estado, Tarea.Estado.REAPERTURA_PENDIENTE)
        self.assertEqual(tarea.reaperturas_cliente, 0)
        self.assertEqual(tarea.confirmacion_cliente, "PENDIENTE")
        self.assertEqual(tarea.motivo_reapertura, "El error continúa")
        self.assertIsNotNone(tarea.fecha_solicitud_reapertura)
        self.assertFalse(
            Subtarea.objects.filter(
                tarea=tarea,
                descripcion__icontains="El error continúa",
            ).exists()
        )
        self.assertTrue(
            TareaLog.objects.filter(
                tarea=tarea,
                tipo_evento=TareaLog.TipoEvento.SOLICITUD_REAPERTURA,
            ).exists()
        )

    def test_lider_aprueba_reapertura_con_nueva_subtarea(self):
        tarea = self._tarea_solucionada()
        anterior = Subtarea.objects.create(
            tarea=tarea,
            descripcion="Trabajo anterior",
            peso=1,
            estado=Subtarea.Estado.SOLUCIONADO,
        )
        anterior.asignados.set([self.lider])
        self._auth()
        self.client.post(
            f"/api/tasks/tasks/{tarea.id}/reabrir/",
            {"motivo": "Falta corregir"},
            format="json",
        )

        self._auth(self.lider)
        res = self.client.post(
            f"/api/tasks/tasks/{tarea.id}/aprobar-reapertura/",
            {
                "plazo_dias": 3,
                "subtareas": [
                    {
                        "descripcion": "Corregir detalle",
                        "asignados": [self.lider.id],
                        "peso": 2,
                    }
                ],
                "subtareas_reactivar": [anterior.id],
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        tarea.refresh_from_db()
        anterior.refresh_from_db()
        self.assertEqual(tarea.estado, Tarea.Estado.EN_DESARROLLO)
        self.assertEqual(tarea.reaperturas_cliente, 1)
        self.assertEqual(tarea.confirmacion_cliente, "REABIERTA")
        self.assertEqual(tarea.plazo_reapertura_dias, 3)
        self.assertIsNone(tarea.fecha_solucion)
        self.assertIsNotNone(tarea.fecha_entrega_aproximada)
        self.assertEqual(anterior.estado, Subtarea.Estado.EN_DESARROLLO)
        self.assertTrue(
            Subtarea.objects.filter(
                tarea=tarea,
                descripcion="Corregir detalle",
            ).exists()
        )
        self.assertTrue(
            TareaLog.objects.filter(
                tarea=tarea,
                tipo_evento=TareaLog.TipoEvento.REAPERTURA,
            ).exists()
        )
        self.assertTrue(
            TareaLog.objects.filter(
                tarea=tarea,
                subtarea=anterior,
                tipo_evento=TareaLog.TipoEvento.INICIO,
            ).exists()
        )

    def test_lider_aprueba_reapertura_con_fecha_entrega_exacta(self):
        from .services.tiempo_laboral import sumar_dias_habiles

        tarea = self._tarea_solucionada()
        self._auth()
        self.client.post(
            f"/api/tasks/tasks/{tarea.id}/reabrir/",
            {"motivo": "Falta corregir"},
            format="json",
        )

        ahora = timezone.localtime(timezone.now())
        entrega = sumar_dias_habiles(ahora, 2).replace(
            hour=10,
            minute=0,
            second=0,
            microsecond=0,
        )

        self._auth(self.lider)
        res = self.client.post(
            f"/api/tasks/tasks/{tarea.id}/aprobar-reapertura/",
            {
                "plazo_dias": 2,
                "fecha_entrega_aproximada": entrega.isoformat(),
                "subtareas": [
                    {
                        "descripcion": "Corregir detalle",
                        "asignados": [self.lider.id],
                        "peso": 1,
                    }
                ],
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

        tarea.refresh_from_db()
        self.assertEqual(tarea.fecha_entrega_aproximada, entrega)
        self.assertEqual(tarea.plazo_reapertura_dias, 2)

    def test_aprobar_reapertura_rechaza_fecha_fuera_horario(self):
        from .services.tiempo_laboral import sumar_dias_habiles

        tarea = self._tarea_solucionada()
        self._auth()
        self.client.post(
            f"/api/tasks/tasks/{tarea.id}/reabrir/",
            {"motivo": "Falta corregir"},
            format="json",
        )

        ahora = timezone.localtime(timezone.now())
        entrega = sumar_dias_habiles(ahora, 2).replace(
            hour=23,
            minute=0,
            second=0,
            microsecond=0,
        )

        self._auth(self.lider)
        res = self.client.post(
            f"/api/tasks/tasks/{tarea.id}/aprobar-reapertura/",
            {
                "plazo_dias": 2,
                "fecha_entrega_aproximada": entrega.isoformat(),
                "subtareas": [
                    {
                        "descripcion": "Corregir detalle",
                        "asignados": [self.lider.id],
                        "peso": 1,
                    }
                ],
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_lider_rechaza_reapertura_con_motivo(self):
        tarea = self._tarea_solucionada()
        self._auth()
        self.client.post(
            f"/api/tasks/tasks/{tarea.id}/reabrir/",
            {"motivo": "No quedó resuelto"},
            format="json",
        )

        self._auth(self.lider)
        res = self.client.post(
            f"/api/tasks/tasks/{tarea.id}/rechazar-reapertura/",
            {"motivo": "La solución ya cumple lo solicitado"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        tarea.refresh_from_db()
        self.assertEqual(tarea.estado, Tarea.Estado.EN_REVISION_FINAL)
        self.assertEqual(tarea.confirmacion_cliente, "PENDIENTE")
        self.assertEqual(
            tarea.motivo_rechazo_reapertura,
            "La solución ya cumple lo solicitado",
        )
        self.assertTrue(
            TareaLog.objects.filter(
                tarea=tarea,
                tipo_evento=TareaLog.TipoEvento.REAPERTURA_RECHAZADA,
            ).exists()
        )

    def test_rechazo_reapertura_requiere_motivo(self):
        tarea = self._tarea_solucionada()
        self._auth()
        self.client.post(
            f"/api/tasks/tasks/{tarea.id}/reabrir/",
            {"motivo": "No quedó resuelto"},
            format="json",
        )

        self._auth(self.lider)
        res = self.client.post(
            f"/api/tasks/tasks/{tarea.id}/rechazar-reapertura/",
            {},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_reabrir_respeta_maximo(self):
        tarea = self._tarea_solucionada(reaperturas_cliente=2)
        self._auth()
        res = self.client.post(
            f"/api/tasks/tasks/{tarea.id}/reabrir/",
            {"motivo": "Otra vez"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_reabrir_usa_limite_congelado_al_crear(self):
        config = ConfiguracionAprobacion.obtener()
        config.reaperturas_permitidas = 2
        config.save()

        tarea = self._tarea_solucionada(reaperturas_cliente=1)
        self.assertEqual(tarea.reaperturas_permitidas_snapshot, 2)

        # El admin reduce el límite después de crear la solicitud.
        config.reaperturas_permitidas = 1
        config.save()

        self._auth()
        res = self.client.post(
            f"/api/tasks/tasks/{tarea.id}/reabrir/",
            {"motivo": "Ajuste pendiente"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_aprobar_reapertura_respeta_limite(self):
        from .services.confirmacion import ConfirmacionInvalida, aprobar_reapertura

        config = ConfiguracionAprobacion.obtener()
        config.reaperturas_permitidas = 2
        config.save()

        tarea = self._tarea_solucionada(
            estado=Tarea.Estado.REAPERTURA_PENDIENTE,
            reaperturas_cliente=2,
            motivo_reapertura="Otra vez",
            fecha_solicitud_reapertura=timezone.localtime(timezone.now()),
        )

        with self.assertRaises(ConfirmacionInvalida):
            aprobar_reapertura(tarea, self.lider, 2)

    def test_reabrir_fuera_de_plazo(self):
        tarea = self._tarea_solucionada(
            fecha_limite_confirmacion=timezone.now() - timedelta(minutes=1)
        )
        self._auth()
        res = self.client.post(
            f"/api/tasks/tasks/{tarea.id}/reabrir/",
            {"motivo": "Tarde"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_confirmacion_automatica_vencida(self):
        tarea = self._tarea_solucionada(
            fecha_limite_confirmacion=timezone.now() - timedelta(minutes=1)
        )
        confirmar_automaticamente(tarea)
        tarea.refresh_from_db()
        self.assertEqual(tarea.confirmacion_cliente, "CONFIRMADA")
        self.assertTrue(
            TareaLog.objects.filter(
                tarea=tarea,
                tipo_evento=TareaLog.TipoEvento.CONFIRMACION_AUTOMATICA,
            ).exists()
        )

    def test_constancia_pdf(self):
        self._auth()
        res = self.client.get(f"/api/tasks/tasks/{self.tarea.id}/constancia/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res["Content-Type"], "application/pdf")
        self.assertTrue(res.content.startswith(b"%PDF"))

    def test_detalle_expone_explicacion_y_permisos(self):
        self._auth()
        res = self.client.get(f"/api/tasks/tasks/{self.tarea.id}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("estado_explicado", res.data)
        self.assertIn("siguiente_paso", res.data)
        self.assertTrue(res.data["puede_cancelar"])
        self.assertFalse(res.data["puede_confirmar_solucion"])


    def test_lider_reabre_subtarea_solucionada(self):
        subtarea = Subtarea.objects.create(
            tarea=self.tarea,
            descripcion="Trabajo solucionado",
            peso=1,
            estado=Subtarea.Estado.SOLUCIONADO,
        )
        subtarea.asignados.set([self.lider])
        self.tarea.estado = Tarea.Estado.SOLUCIONADO
        self.tarea.fecha_solucion = timezone.now()
        self.tarea.save(update_fields=["estado", "fecha_solucion"])

        self._auth(self.lider)
        res = self.client.post(
            f"/api/tasks/tasks/{self.tarea.id}/subtareas/{subtarea.id}/reabrir/",
            {"motivo": "El cliente reportó un error"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        subtarea.refresh_from_db()
        self.tarea.refresh_from_db()
        self.assertEqual(subtarea.estado, Subtarea.Estado.EN_DESARROLLO)
        self.assertEqual(self.tarea.estado, Tarea.Estado.EN_DESARROLLO)
        self.assertIsNone(self.tarea.fecha_solucion)
        self.assertEqual(self.tarea.confirmacion_cliente, "REABIERTA")
        self.assertTrue(
            TareaLog.objects.filter(
                tarea=self.tarea,
                subtarea=subtarea,
                tipo_evento=TareaLog.TipoEvento.REAPERTURA,
            ).exists()
        )
        self.assertTrue(
            TareaLog.objects.filter(
                tarea=self.tarea,
                subtarea=subtarea,
                tipo_evento=TareaLog.TipoEvento.INICIO,
            ).exists()
        )

    def test_reabrir_subtarea_requiere_motivo(self):
        subtarea = Subtarea.objects.create(
            tarea=self.tarea,
            descripcion="Trabajo solucionado",
            peso=1,
            estado=Subtarea.Estado.SOLUCIONADO,
        )
        subtarea.asignados.set([self.lider])
        self._auth(self.lider)
        res = self.client.post(
            f"/api/tasks/tasks/{self.tarea.id}/subtareas/{subtarea.id}/reabrir/",
            {},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)


class ConfirmacionPlazoConfigurableTestCase(CalendarioTestMixin, APITestCase):

    def setUp(self):
        self.cliente = User.objects.create_user(
            email="clientep@test.com",
            nombres="Cliente",
            apellidos="Plazo",
            password="segura-123",
            tipo_usuario="CLIENTE",
        )
        self.lider = User.objects.create_user(
            email="liderp@test.com",
            nombres="Lider",
            apellidos="Plazo",
            password="segura-123",
        )
        self.equipo = Equipo.objects.create(
            nombre="Equipo Plazo",
            lider=self.lider,
        )
        config = ConfiguracionAprobacion.obtener()
        config.horas_confirmacion = 45
        config.save()
        self.tarea = Tarea.objects.create(
            asunto="Solicitud plazo",
            descripcion="Descripcion",
            equipo=self.equipo,
            solicitante=self.cliente,
            estado=Tarea.Estado.SOLUCIONADO,
            fecha_solucion=timezone.localtime(timezone.now()),
        )

    def test_programar_confirmacion_usa_horas_laborales(self):
        programar_confirmacion(self.tarea)

        self.tarea.refresh_from_db()
        esperado = sumar_tiempo_laboral(
            self.tarea.fecha_solucion,
            timedelta(hours=45),
        )

        self.assertEqual(
            self.tarea.confirmacion_cliente,
            Tarea.ConfirmacionCliente.PENDIENTE,
        )
        self.assertEqual(self.tarea.fecha_limite_confirmacion, esperado)

class RecalculoPlazosConfiguracionTestCase(CalendarioTestMixin, APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            email="admin-plazos@test.com",
            nombres="Admin",
            apellidos="Plazos",
            password="segura-123",
            tipo_usuario="ADMINISTRADOR",
        )
        self.lider = User.objects.create_user(
            email="lider-recalculo@test.com",
            nombres="Lider",
            apellidos="Recalculo",
            password="segura-123",
        )
        self.equipo = Equipo.objects.create(
            nombre="Equipo Recalculo",
            lider=self.lider,
        )

        config = ConfiguracionAprobacion.obtener()
        config.horas_limite = 72
        config.horas_confirmacion = 45
        config.save()

        self.tarea_espera = Tarea.objects.create(
            asunto="Pendiente aprobacion",
            descripcion="d",
            equipo=self.equipo,
            estado=Tarea.Estado.EN_ESPERA_SUPERIORES,
        )
        self.tarea_confirmacion = Tarea.objects.create(
            asunto="Pendiente confirmacion",
            descripcion="d",
            equipo=self.equipo,
            estado=Tarea.Estado.EN_REVISION_FINAL,
            fecha_solucion=timezone.localtime(timezone.now()),
            confirmacion_cliente=Tarea.ConfirmacionCliente.PENDIENTE,
            fecha_limite_confirmacion=timezone.now() + timedelta(days=5),
        )
        self.tarea_cerrada = Tarea.objects.create(
            asunto="Cerrada",
            descripcion="d",
            equipo=self.equipo,
            estado=Tarea.Estado.CANCELADO,
        )
        Tarea.objects.filter(pk=self.tarea_cerrada.pk).update(
            fecha_limite_aprobacion=timezone.now() + timedelta(days=30),
            fecha_limite_confirmacion=timezone.now() + timedelta(days=30),
        )

        self.client.force_authenticate(user=self.admin)

    def test_guardar_configuracion_no_altera_plazos_de_aprobacion_existentes(self):
        plazo_aprobacion_original = self.tarea_espera.fecha_limite_aprobacion
        plazo_confirmacion_original = (
            self.tarea_confirmacion.fecha_limite_confirmacion
        )
        self.assertIsNotNone(plazo_aprobacion_original)
        self.assertIsNotNone(plazo_confirmacion_original)

        res = self.client.patch(
            "/api/tasks/configuracion-aprobacion/1/",
            {"horas_limite": 2, "horas_confirmacion": 3},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        self.tarea_espera.refresh_from_db()
        self.tarea_confirmacion.refresh_from_db()
        self.tarea_cerrada.refresh_from_db()

        # La solicitud creada antes del cambio conserva su plazo exacto.
        self.assertEqual(
            self.tarea_espera.fecha_limite_aprobacion,
            plazo_aprobacion_original,
        )

        # La confirmación también queda congelada: no se recalcula.
        self.assertEqual(
            self.tarea_confirmacion.fecha_limite_confirmacion,
            plazo_confirmacion_original,
        )
        self.assertEqual(
            self.tarea_confirmacion.estado,
            Tarea.Estado.EN_REVISION_FINAL,
        )

        # Las solicitudes cerradas no se alteran.
        self.assertGreater(
            self.tarea_cerrada.fecha_limite_aprobacion,
            timezone.now() + timedelta(days=20),
        )
        self.assertGreater(
            self.tarea_cerrada.fecha_limite_confirmacion,
            timezone.now() + timedelta(days=20),
        )

        # Una solicitud creada después del cambio usa el plazo nuevo.
        tarea_nueva = Tarea.objects.create(
            asunto="Creada despues del cambio",
            descripcion="d",
            equipo=self.equipo,
            estado=Tarea.Estado.EN_ESPERA_SUPERIORES,
        )
        tarea_nueva.refresh_from_db()
        esperado = sumar_tiempo_laboral(
            tarea_nueva.fecha_creacion,
            timedelta(hours=2),
        )
        self.assertLess(
            abs(tarea_nueva.fecha_limite_aprobacion - esperado),
            timedelta(seconds=2),
        )

    def test_horas_confirmacion_cero_no_afecta_solicitudes_existentes(self):
        plazo_original = self.tarea_confirmacion.fecha_limite_confirmacion

        res = self.client.patch(
            "/api/tasks/configuracion-aprobacion/1/",
            {"horas_confirmacion": 0},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["reaperturas_permitidas"], 0)

        self.tarea_confirmacion.refresh_from_db()
        self.assertEqual(
            self.tarea_confirmacion.confirmacion_cliente,
            Tarea.ConfirmacionCliente.PENDIENTE,
        )
        self.assertEqual(
            self.tarea_confirmacion.estado,
            Tarea.Estado.EN_REVISION_FINAL,
        )
        self.assertEqual(
            self.tarea_confirmacion.fecha_limite_confirmacion,
            plazo_original,
        )

        # Una solicitud nueva sí nace con plazo 0 y se soluciona al cerrar.
        nueva = Tarea.objects.create(
            asunto="Nueva sin plazo",
            descripcion="d",
            equipo=self.equipo,
            estado=Tarea.Estado.EN_DESARROLLO,
            fecha_inicio=timezone.localtime(timezone.now()),
        )
        self.assertEqual(nueva.horas_confirmacion_snapshot, 0)

        programar_confirmacion(nueva)
        nueva.refresh_from_db()
        self.assertEqual(nueva.estado, Tarea.Estado.SOLUCIONADO)
        self.assertEqual(
            nueva.confirmacion_cliente,
            Tarea.ConfirmacionCliente.CONFIRMADA,
        )
        self.assertIsNone(nueva.fecha_limite_confirmacion)

    def test_configuracion_reaperturas_fuera_de_rango(self):
        res = self.client.patch(
            "/api/tasks/configuracion-aprobacion/1/",
            {"reaperturas_permitidas": 11},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        res = self.client.patch(
            "/api/tasks/configuracion-aprobacion/1/",
            {"horas_confirmacion": 45, "reaperturas_permitidas": 0},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_configuracion_horas_cero_fuerza_reaperturas_cero(self):
        res = self.client.patch(
            "/api/tasks/configuracion-aprobacion/1/",
            {"horas_confirmacion": 0, "reaperturas_permitidas": 5},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["reaperturas_permitidas"], 0)

    def test_configuracion_reactivar_horas_restaura_reaperturas(self):
        self.client.patch(
            "/api/tasks/configuracion-aprobacion/1/",
            {"horas_confirmacion": 0},
            format="json",
        )

        res = self.client.patch(
            "/api/tasks/configuracion-aprobacion/1/",
            {"horas_confirmacion": 45},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["reaperturas_permitidas"], 2)


class RevisionFinalTestCase(CalendarioTestMixin, APITestCase):
    def setUp(self):
        self.lider = User.objects.create_user(
            email="lider-revision@test.com",
            nombres="Lider",
            apellidos="Revision",
            password="segura-123",
        )
        self.equipo = Equipo.objects.create(
            nombre="Equipo Revision",
            lider=self.lider,
        )
        config = ConfiguracionAprobacion.obtener()
        config.horas_confirmacion = 45
        config.save()

        ahora = timezone.localtime(timezone.now())
        self.tarea = Tarea.objects.create(
            asunto="Solicitud revision",
            descripcion="d",
            equipo=self.equipo,
            estado=Tarea.Estado.EN_DESARROLLO,
            fecha_inicio=ahora,
            fecha_entrega_aproximada=ahora + timedelta(days=1),
        )
        self.subtarea = Subtarea.objects.create(
            tarea=self.tarea,
            descripcion="Trabajo",
            peso=1,
            estado=Subtarea.Estado.EN_DESARROLLO,
            fecha_inicio=ahora,
        )
        self.subtarea.asignados.set([self.lider])
        self.url_completar = (
            f"/api/tasks/tasks/{self.tarea.id}/"
            f"subtareas/{self.subtarea.id}/completar/"
        )

    def _completar(self):
        self.client.force_authenticate(user=self.lider)
        return self.client.post(self.url_completar)

    def test_ultima_subtarea_habilita_cierre(self):
        res = self._completar()
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

        self.tarea.refresh_from_db()
        # La solicitud permanece en desarrollo hasta registrar el cierre.
        self.assertEqual(self.tarea.estado, Tarea.Estado.EN_DESARROLLO)
        self.assertIsNone(self.tarea.fecha_solucion)
        self.assertTrue(res.data.get("cierre_disponible"))

        res_cierre = self.client.post(
            f"/api/tasks/tasks/{self.tarea.id}/cierre/",
            {"contenido": "<p>Trabajo culminado</p>"},
            format="multipart",
        )
        self.assertEqual(res_cierre.status_code, status.HTTP_201_CREATED, res_cierre.data)

        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, Tarea.Estado.EN_REVISION_FINAL)
        self.assertEqual(
            self.tarea.confirmacion_cliente,
            Tarea.ConfirmacionCliente.PENDIENTE,
        )
        self.assertIsNotNone(self.tarea.fecha_limite_confirmacion)
        self.assertTrue(
            CierreTarea.objects.filter(tarea=self.tarea).exists()
        )

    def test_cierre_usa_plazo_congelado_al_crear(self):
        # La tarea del setUp se creó con 45 horas de confirmación.
        config = ConfiguracionAprobacion.obtener()
        config.horas_confirmacion = 3
        config.save()

        self._completar()
        res_cierre = self.client.post(
            f"/api/tasks/tasks/{self.tarea.id}/cierre/",
            {"contenido": "<p>Cierre</p>"},
            format="multipart",
        )
        self.assertEqual(
            res_cierre.status_code,
            status.HTTP_201_CREATED,
            res_cierre.data,
        )

        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, Tarea.Estado.EN_REVISION_FINAL)
        esperado = sumar_tiempo_laboral(
            self.tarea.fecha_solucion,
            timedelta(hours=45),
        )
        self.assertEqual(self.tarea.fecha_limite_confirmacion, esperado)

    def test_plazo_confirmacion_existente_no_cambia_tras_config(self):
        self._completar()
        res_cierre = self.client.post(
            f"/api/tasks/tasks/{self.tarea.id}/cierre/",
            {"contenido": "<p>Cierre</p>"},
            format="multipart",
        )
        self.assertEqual(
            res_cierre.status_code,
            status.HTTP_201_CREATED,
            res_cierre.data,
        )

        self.tarea.refresh_from_db()
        plazo = self.tarea.fecha_limite_confirmacion
        self.assertIsNotNone(plazo)

        admin = User.objects.create_user(
            email="admin-cierre@test.com",
            nombres="Admin",
            apellidos="Cierre",
            password="segura-123",
            tipo_usuario="ADMINISTRADOR",
        )
        self.client.force_authenticate(user=admin)
        res = self.client.patch(
            "/api/tasks/configuracion-aprobacion/1/",
            {"horas_confirmacion": 1},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.fecha_limite_confirmacion, plazo)
        self.assertEqual(self.tarea.estado, Tarea.Estado.EN_REVISION_FINAL)

    def test_sin_plazo_el_cierre_pasa_directo_a_solucionado(self):
        config = ConfiguracionAprobacion.obtener()
        config.horas_confirmacion = 0
        config.save()

        # Simula una solicitud creada cuando el plazo ya estaba desactivado.
        Tarea.objects.filter(pk=self.tarea.pk).update(
            horas_confirmacion_snapshot=0,
            reaperturas_permitidas_snapshot=0,
        )

        res = self._completar()
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, Tarea.Estado.EN_DESARROLLO)

        res_cierre = self.client.post(
            f"/api/tasks/tasks/{self.tarea.id}/cierre/",
            {"contenido": "<p>Cierre</p>"},
            format="multipart",
        )
        self.assertEqual(res_cierre.status_code, status.HTTP_201_CREATED, res_cierre.data)

        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, Tarea.Estado.SOLUCIONADO)
        self.assertEqual(
            self.tarea.confirmacion_cliente,
            Tarea.ConfirmacionCliente.CONFIRMADA,
        )
        self.assertIsNone(self.tarea.fecha_limite_confirmacion)

    def test_cierre_con_archivo_y_unico_por_ciclo(self):
        self._completar()
        self.tarea.refresh_from_db()

        archivo = SimpleUploadedFile(
            "evidencia.txt",
            b"evidencia del trabajo",
            content_type="text/plain",
        )
        res = self.client.post(
            f"/api/tasks/tasks/{self.tarea.id}/cierre/",
            {"contenido": "<p>Adjunto evidencia</p>", "archivos": archivo},
            format="multipart",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertTrue(
            ArchivoCierre.objects.filter(cierre__tarea=self.tarea).exists()
        )

        # El cierre ya finalizó la solicitud: no se permite otro en el ciclo.
        self.tarea.refresh_from_db()
        self.assertNotEqual(self.tarea.estado, Tarea.Estado.EN_DESARROLLO)
        res_dup = self.client.post(
            f"/api/tasks/tasks/{self.tarea.id}/cierre/",
            {"contenido": "<p>Otro cierre</p>"},
            format="multipart",
        )
        self.assertEqual(res_dup.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(CierreTarea.objects.filter(tarea=self.tarea).count(), 1)

    def test_rechazo_reapertura_con_plazo_vencido_queda_solucionado(self):
        ahora = timezone.localtime(timezone.now())
        Tarea.objects.filter(pk=self.tarea.pk).update(
            estado=Tarea.Estado.REAPERTURA_PENDIENTE,
            confirmacion_cliente=Tarea.ConfirmacionCliente.PENDIENTE,
            fecha_solucion=ahora,
            fecha_limite_confirmacion=ahora - timedelta(hours=1),
        )
        self.subtarea.estado = Subtarea.Estado.SOLUCIONADO
        self.subtarea.save(update_fields=["estado"])

        self.client.force_authenticate(user=self.lider)
        res = self.client.post(
            f"/api/tasks/tasks/{self.tarea.id}/rechazar-reapertura/",
            {"motivo": "El plazo de confirmación ya venció"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, Tarea.Estado.SOLUCIONADO)
        self.assertEqual(
            self.tarea.confirmacion_cliente,
            Tarea.ConfirmacionCliente.CONFIRMADA,
        )
