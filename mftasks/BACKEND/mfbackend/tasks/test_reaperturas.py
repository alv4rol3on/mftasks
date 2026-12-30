import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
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

from .models import (
    ConfiguracionAprobacion,
    Prioridad,
    Reapertura,
    Subtarea,
    Tarea,
    TareaLog,
    TipoSolicitud,
)
from .pruebas_calendario import CalendarioTestMixin


class ReaperturaTestCase(CalendarioTestMixin, APITestCase):
    def setUp(self):
        self.media_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media_dir, ignore_errors=True)
        self._media_override = override_settings(MEDIA_ROOT=self.media_dir)
        self._media_override.enable()
        self.addCleanup(self._media_override.disable)

        self.nivel_creador = Nivel.objects.create(
            nombre="Nivel Creador",
            activo=True,
            puede_crear_solicitudes=True,
        )
        self.nivel_lider = Nivel.objects.create(
            nombre="Nivel Lider",
            activo=True,
            puede_liderar=True,
            auto_aprobar=True,
            puede_aprobar_superior=True,
        )

        self.creador = self._crear_usuario("creador@test.com")

        self.lider = self._crear_usuario("lider@test.com")
        UserNivel.objects.create(usuario=self.lider, nivel=self.nivel_lider)

        self.miembro = self._crear_usuario("miembro@test.com")
        UserNivel.objects.create(usuario=self.miembro, nivel=self.nivel_creador)

        self.otro_usuario = self._crear_usuario("otro@test.com")
        UserNivel.objects.create(usuario=self.otro_usuario, nivel=self.nivel_creador)

        self.cliente = self._crear_usuario("cliente@test.com")

        self.campana = Campana.objects.create(
            nombre="Campana Reapertura",
            codigo="CAMP_REAP",
        )
        self.subcampana = SubCampana.objects.create(
            campana=self.campana,
            nombre="Sub Reapertura",
            codigo="SUB_REAP",
        )
        PermisoCampana.objects.create(
            usuario=self.lider,
            subcampana=self.subcampana,
        )

        self.equipo = Equipo.objects.create(
            nombre="Equipo Reapertura",
            lider=self.lider,
            nivel=self.nivel_lider,
        )
        EquipoMiembro.objects.create(
            equipo=self.equipo,
            usuario=self.miembro,
        )

        self.prioridad = Prioridad.objects.create(
            codigo="ALTA_REAP",
            nombre="Alta",
            orden=1,
        )
        self.tipo_solicitud = TipoSolicitud.objects.create(
            codigo="TIPO_REAP",
            nombre="Tipo reapertura",
            requiere_detalle=True,
        )

        self.config = ConfiguracionAprobacion.obtener()
        self.config.reaperturas_permitidas = 2
        self.config.save()

        self.original = Tarea.objects.create(
            asunto="Solicitud original",
            tipo_solicitud=self.tipo_solicitud,
            detalle_tipo_solicitud="Detalle original",
            descripcion="Descripción original",
            prioridad=self.prioridad,
            equipo=self.equipo,
            subcampana=self.subcampana,
            solicitante=self.creador,
            estado=Tarea.Estado.SOLUCIONADO,
            progreso=50,
            fecha_inicio=timezone.now(),
            fecha_entrega_aproximada=timezone.now(),
            fecha_entrega_base=timezone.now(),
            extension_reapertura_segundos=3600,
            fecha_solucion=timezone.now(),
        )
        self.subtarea_original = Subtarea.objects.create(
            tarea=self.original,
            descripcion="Subtarea original",
            peso=1,
        )
        self.subtarea_original.asignados.add(self.miembro)

    def _crear_usuario(self, email):
        return User.objects.create_user(
            email=email,
            nombres="Usuario",
            apellidos="Prueba",
            password="segura-123",
        )

    def _auth(self, usuario=None):
        self.client.force_authenticate(user=usuario or self.creador)

    def _crear(self, motivo="Falla luego de la solución", imagen=None):
        payload = {"motivo_reapertura": motivo}
        if imagen is not None:
            payload["imagen_adjunto"] = imagen
            return self.client.post(
                f"/api/tasks/tasks/{self.original.id}/reaperturas/",
                payload,
                format="multipart",
            )
        return self.client.post(
            f"/api/tasks/tasks/{self.original.id}/reaperturas/",
            payload,
            format="json",
        )

    def test_crear_reapertura_genera_nueva_tarea_independiente(self):
        self._auth()
        antes = {
            "estado": self.original.estado,
            "progreso": self.original.progreso,
            "fecha_inicio": self.original.fecha_inicio,
            "fecha_entrega_aproximada": self.original.fecha_entrega_aproximada,
            "fecha_entrega_base": self.original.fecha_entrega_base,
            "extension_reapertura_segundos": self.original.extension_reapertura_segundos,
            "fecha_solucion": self.original.fecha_solucion,
        }

        res = self._crear(motivo="  Falla luego de la solución  ")

        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        reapertura = Reapertura.objects.get(pk=res.data["id"])
        nueva = reapertura.tarea

        self.assertEqual(reapertura.tarea_original_id, self.original.id)
        self.assertEqual(reapertura.motivo_reapertura, "Falla luego de la solución")
        self.assertEqual(reapertura.creado_por_id, self.creador.id)
        self.assertEqual(res.data["tarea"], nueva.id)
        self.assertEqual(res.data["tarea_ticket"], nueva.ticket)

        self.assertTrue(nueva.ticket)
        self.assertNotEqual(nueva.ticket, self.original.ticket)
        self.assertEqual(
            nueva.asunto,
            f"REAPERTURA {self.original.ticket} - {self.original.asunto}",
        )
        self.assertIn("Falla luego de la solución", nueva.descripcion)
        self.assertEqual(nueva.equipo_id, self.original.equipo_id)
        self.assertEqual(nueva.prioridad_id, self.original.prioridad_id)
        self.assertEqual(nueva.subcampana_id, self.original.subcampana_id)
        self.assertEqual(nueva.tipo_solicitud_id, self.original.tipo_solicitud_id)
        self.assertEqual(
            nueva.detalle_tipo_solicitud,
            self.original.detalle_tipo_solicitud,
        )
        self.assertEqual(nueva.solicitante_id, self.creador.id)
        self.assertEqual(nueva.estado, Tarea.Estado.EN_ESPERA_EQUIPO)
        self.assertEqual(nueva.paso_aprobacion, Tarea.PasoAprobacion.LIDER)
        self.assertIsNotNone(nueva.fecha_limite_aprobacion)
        self.assertEqual(nueva.horas_limite_aprobacion_snapshot, self.config.horas_limite)
        self.assertEqual(nueva.horas_confirmacion_snapshot, self.config.horas_confirmacion)
        self.assertEqual(
            nueva.reaperturas_permitidas_snapshot,
            self.config.reaperturas_permitidas,
        )
        self.assertIsNone(nueva.confirmacion_cliente)
        self.assertEqual(nueva.reaperturas_cliente, 0)
        self.assertEqual(nueva.subtareas.count(), 0)
        self.assertEqual(nueva.progreso, 0)

        self.original.refresh_from_db()
        self.assertEqual(self.original.estado, antes["estado"])
        self.assertEqual(self.original.progreso, antes["progreso"])
        self.assertEqual(self.original.fecha_inicio, antes["fecha_inicio"])
        self.assertEqual(
            self.original.fecha_entrega_aproximada,
            antes["fecha_entrega_aproximada"],
        )
        self.assertEqual(self.original.fecha_entrega_base, antes["fecha_entrega_base"])
        self.assertEqual(
            self.original.extension_reapertura_segundos,
            antes["extension_reapertura_segundos"],
        )
        self.assertEqual(self.original.fecha_solucion, antes["fecha_solucion"])
        self.assertEqual(self.original.subtareas.count(), 1)

        self.assertTrue(
            TareaLog.objects.filter(
                tarea=self.original,
                tipo_evento=TareaLog.TipoEvento.CREACION_REAPERTURA,
                usuario=self.creador,
            ).exists()
        )
        self.assertTrue(
            TareaLog.objects.filter(
                tarea=nueva,
                tipo_evento=TareaLog.TipoEvento.CREACION,
            ).exists()
        )

    def test_rechaza_si_original_no_esta_solucionada(self):
        self.original.estado = Tarea.Estado.EN_DESARROLLO
        self.original.save(update_fields=["estado"])
        self._auth()

        res = self._crear()

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Reapertura.objects.count(), 0)

    def test_rechaza_motivo_vacio(self):
        self._auth()

        res = self._crear(motivo="   ")

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Reapertura.objects.count(), 0)

    def test_rechaza_lider_del_equipo_receptor(self):
        self._auth(self.lider)

        res = self._crear()

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Reapertura.objects.count(), 0)

    def test_rechaza_miembro_del_equipo_receptor(self):
        self._auth(self.miembro)

        res = self._crear()

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Reapertura.objects.count(), 0)

    def test_limite_configurado_de_reaperturas(self):
        self.config.reaperturas_permitidas = 1
        self.config.save()
        self._auth()

        primera = self._crear(motivo="Primera reapertura")
        self.assertEqual(primera.status_code, status.HTTP_201_CREATED)

        segunda = self._crear(motivo="Segunda reapertura")
        self.assertEqual(segunda.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Reapertura.objects.count(), 1)

        res = self.client.get("/api/tasks/tasks/?mis_solicitudes=1")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        item = next(t for t in res.data if t["id"] == self.original.id)
        self.assertFalse(item["puede_crear_reapertura"])
        self.assertEqual(item["reaperturas_restantes"], 0)

    def test_flags_de_reapertura_en_serializer(self):
        self._auth()
        res = self.client.get("/api/tasks/tasks/?mis_solicitudes=1")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        item = next(t for t in res.data if t["id"] == self.original.id)
        self.assertTrue(item["puede_crear_reapertura"])
        self.assertEqual(item["reaperturas_restantes"], 2)

    def test_imagen_adjunta_valida_y_descarga_autenticada(self):
        self._auth()
        imagen = SimpleUploadedFile(
            "evidencia.png",
            b"\x89PNG\r\n\x1a\n" + b"contenido",
            content_type="image/png",
        )

        res = self._crear(imagen=imagen)

        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertTrue(res.data["imagen_url"])
        reapertura = Reapertura.objects.get(pk=res.data["id"])
        self.assertTrue(reapertura.imagen_adjunto)

        descarga = self.client.get(res.data["imagen_url"])
        self.assertEqual(descarga.status_code, status.HTTP_200_OK)
        contenido = b"".join(descarga.streaming_content)
        self.assertTrue(contenido.startswith(b"\x89PNG\r\n\x1a\n"))

        self._auth(self.otro_usuario)
        denegada = self.client.get(res.data["imagen_url"])
        self.assertEqual(denegada.status_code, status.HTTP_403_FORBIDDEN)

    def test_rechaza_imagen_con_formato_no_permitido(self):
        self._auth()
        archivo = SimpleUploadedFile(
            "malware.exe",
            b"MZ...",
            content_type="application/octet-stream",
        )

        res = self._crear(imagen=archivo)

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Reapertura.objects.count(), 0)

    def test_rechaza_imagen_con_contenido_invalido(self):
        self._auth()
        archivo = SimpleUploadedFile(
            "falsa.png",
            b"no-es-png",
            content_type="image/png",
        )

        res = self._crear(imagen=archivo)

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Reapertura.objects.count(), 0)

    def test_listar_reaperturas_de_original(self):
        self._auth()
        creacion = self._crear(motivo="Motivo listado")
        self.assertEqual(creacion.status_code, status.HTTP_201_CREATED)

        res = self.client.get(
            f"/api/tasks/tasks/{self.original.id}/reaperturas/"
        )

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 1)
        item = res.data[0]
        self.assertEqual(item["id"], creacion.data["id"])
        self.assertEqual(item["motivo_reapertura"], "Motivo listado")
        self.assertEqual(item["creado_por_nombre"], "Usuario Prueba")
        self.assertEqual(item["tarea_ticket"], creacion.data["tarea_ticket"])
        self.assertEqual(item["tarea_estado"], Tarea.Estado.EN_ESPERA_EQUIPO)

    def test_no_expone_reaperturas_de_otra_solicitud(self):
        self._auth()
        creacion = self._crear()
        self.assertEqual(creacion.status_code, status.HTTP_201_CREATED)

        otra = Tarea.objects.create(
            asunto="Otra solicitud",
            descripcion="Desc",
            equipo=self.equipo,
            subcampana=self.subcampana,
            solicitante=self.cliente,
            estado=Tarea.Estado.SOLUCIONADO,
        )

        self._auth(self.otro_usuario)
        res = self.client.get(f"/api/tasks/tasks/{otra.id}/reaperturas/")
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_crear_varias_reaperturas_si_hay_cupo(self):
        self._auth()

        primera = self._crear(motivo="Primera")
        segunda = self._crear(motivo="Segunda")

        self.assertEqual(primera.status_code, status.HTTP_201_CREATED)
        self.assertEqual(segunda.status_code, status.HTTP_201_CREATED)
        self.assertEqual(self.original.reaperturas_creadas.count(), 2)
        self.assertEqual(
            self.original.reaperturas_creadas.values("tarea_id").distinct().count(),
            2,
        )
