import tempfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import Http404
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from .pruebas_calendario import CalendarioTestMixin

from entidades.models import Campana, SubCampana
from usuarios.models import (
    Equipo,
    EquipoMiembro,
    Nivel,
    TipoUsuario,
    User,
    UserNivel,
)

from .models import Subtarea, Tarea
from .services.cancelacion import cancelar_tarea
from .views import _cuota_imagenes_usuario


def _crear_usuario(email, nombres="X", apellidos="Y", **extra):
    return User.objects.create_user(
        email=email,
        nombres=nombres,
        apellidos=apellidos,
        password="segura-123",
        **extra,
    )


class _BaseTareas(CalendarioTestMixin, APITestCase):
    def setUp(self):
        self.admin = _crear_usuario(
            "admin-seg@empresa.com",
            tipo_usuario=TipoUsuario.ADMINISTRADOR,
        )
        self.lider = _crear_usuario("lider-seg@empresa.com", "Líder", "Seg")
        self.miembro = _crear_usuario(
            "miembro-seg@empresa.com", "Miembro", "Seg"
        )

        self.campana = Campana.objects.create(
            nombre="Campana Seg", codigo="CAMP_SEG"
        )
        self.sub = SubCampana.objects.create(
            campana=self.campana, nombre="Sub Seg", codigo="SUB_SEG"
        )
        self.equipo = Equipo.objects.create(
            nombre="Equipo Seg", lider=self.lider
        )
        EquipoMiembro.objects.create(
            equipo=self.equipo, usuario=self.miembro
        )

        self.tarea = Tarea.objects.create(
            asunto="Solicitud Seg",
            descripcion="d",
            subcampana=self.sub,
            estado=Tarea.Estado.EN_ESPERA_SUPERIORES,
            equipo=self.equipo,
            solicitante=self.lider,
        )


class GuardsEstadoTestCase(_BaseTareas):
    def test_aprobar_cancelada_no_muta_estado(self):
        cancelar_tarea(self.tarea, self.admin, "cancelada")

        self.client.force_authenticate(user=self.admin)
        res = self.client.post(
            reverse("task-aprobar", args=[self.tarea.id])
        )

        self.assertIn(
            res.status_code,
            (status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN),
        )
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, Tarea.Estado.CANCELADO)

    def test_iniciar_cancelada_no_muta_estado(self):
        cancelar_tarea(self.tarea, self.admin, "cancelada")

        self.client.force_authenticate(user=self.admin)
        res = self.client.post(
            reverse("task-iniciar", args=[self.tarea.id]), {}
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, Tarea.Estado.CANCELADO)

    def test_aprobar_con_plazo_vencido_rechaza_automaticamente(self):
        Tarea.objects.filter(pk=self.tarea.pk).update(
            fecha_limite_aprobacion=timezone.now() - timedelta(hours=1)
        )

        self.client.force_authenticate(user=self.admin)
        res = self.client.post(
            reverse("task-aprobar", args=[self.tarea.id])
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, Tarea.Estado.RECHAZADO)

    def test_agregar_subtarea_en_espera_rechazado(self):
        self.client.force_authenticate(user=self.admin)
        res = self.client.post(
            reverse("task-agregar-subtarea", args=[self.tarea.id]),
            {"descripcion": "Subtarea", "asignado": self.miembro.id},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(
            Subtarea.objects.filter(tarea=self.tarea).exists()
        )

    def test_empezar_subtarea_en_espera_rechazado(self):
        subtarea = Subtarea.objects.create(
            tarea=self.tarea,
            descripcion="Subtarea",
            peso=1,
        )
        subtarea.asignados.set([self.miembro])

        self.client.force_authenticate(user=self.miembro)
        res = self.client.post(
            reverse(
                "task-empezar-subtarea",
                args=[self.tarea.id, subtarea.id],
            )
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, Tarea.Estado.EN_ESPERA_EQUIPO)

    def test_completar_subtarea_de_cancelada_rechazado(self):
        self.tarea.estado = Tarea.Estado.EN_DESARROLLO
        self.tarea.save(update_fields=["estado"])

        subtarea = Subtarea.objects.create(
            tarea=self.tarea,
            descripcion="Subtarea",
            peso=1,
            estado=Subtarea.Estado.EN_DESARROLLO,
            fecha_inicio=timezone.now(),
        )
        subtarea.asignados.set([self.miembro])

        cancelar_tarea(self.tarea, self.admin, "cancelada")

        self.client.force_authenticate(user=self.miembro)
        res = self.client.post(
            reverse(
                "task-completar-subtarea",
                args=[self.tarea.id, subtarea.id],
            )
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, Tarea.Estado.CANCELADO)

    def test_reactivar_subtarea_de_cancelada_rechazado(self):
        self.tarea.estado = Tarea.Estado.EN_DESARROLLO
        self.tarea.save(update_fields=["estado"])

        subtarea = Subtarea.objects.create(
            tarea=self.tarea,
            descripcion="Subtarea",
            peso=1,
            estado=Subtarea.Estado.EN_DESARROLLO,
        )
        subtarea.asignados.set([self.miembro])
        subtarea.activo = False
        subtarea.save(update_fields=["activo"])

        cancelar_tarea(self.tarea, self.admin, "cancelada")

        self.client.force_authenticate(user=self.admin)
        res = self.client.post(
            reverse(
                "task-reactivar-subtarea",
                args=[self.tarea.id, subtarea.id],
            )
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        subtarea.refresh_from_db()
        self.assertFalse(subtarea.activo)


class MediaDescripcionesTestCase(TestCase):
    def test_traversal_a_tareas_es_rechazado(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "descripciones").mkdir()
            Path(tmp, "tareas").mkdir()
            Path(tmp, "tareas", "privado.txt").write_text(
                "contenido-privado", encoding="utf-8"
            )
            Path(tmp, "descripciones", "publica.txt").write_text(
                "contenido-publico", encoding="utf-8"
            )

            with override_settings(MEDIA_ROOT=tmp):
                from mfbackend.urls import servir_descripcion

                request = RequestFactory().get("/media/x")

                for path in (
                    "descripciones/../tareas/privado.txt",
                    "descripciones\\..\\tareas\\privado.txt",
                    "tareas/privado.txt",
                    "descripciones/../../privado.txt",
                ):
                    with self.assertRaises(Http404):
                        servir_descripcion(request, path)

                respuesta = servir_descripcion(
                    request, "descripciones/publica.txt"
                )
                self.assertEqual(respuesta.status_code, 200)
                respuesta.close()


class CuotaImagenesTestCase(_BaseTareas):
    def test_cuota_detecta_archivos_del_usuario(self):
        with tempfile.TemporaryDirectory() as tmp:
            directorio = Path(tmp, "descripciones", str(self.admin.id))
            directorio.mkdir(parents=True)
            (directorio / "a.png").write_bytes(b"1234")
            (directorio / "b.png").write_bytes(b"12")

            with override_settings(MEDIA_ROOT=tmp):
                cantidad, total = _cuota_imagenes_usuario(self.admin)

            self.assertEqual(cantidad, 2)
            self.assertEqual(total, 6)

    def test_subida_rechazada_al_exceder_cantidad(self):
        with tempfile.TemporaryDirectory() as tmp:
            with override_settings(
                MEDIA_ROOT=tmp,
                DESCRIPCION_MAX_IMAGENES_POR_USUARIO=1,
            ), patch(
                "tasks.views.default_storage",
                FileSystemStorage(location=tmp),
            ):
                nivel, _ = Nivel.objects.get_or_create(
                    nombre="NIVEL_SOLICITANTE_SEG",
                    defaults={"puede_crear_solicitudes": True},
                )
                UserNivel.objects.get_or_create(
                    usuario=self.lider,
                    nivel=nivel,
                )
                self.client.force_authenticate(user=self.lider)

                def subir(nombre):
                    return self.client.post(
                        reverse("task-subir-imagen"),
                        {
                            "imagen": SimpleUploadedFile(
                                nombre,
                                b"\x89PNG\r\n\x1a\n" + b"contenido",
                                content_type="image/png",
                            )
                        },
                        format="multipart",
                    )

                primera = subir("uno.png")
                segunda = subir("dos.png")

        self.assertEqual(
            primera.status_code, status.HTTP_201_CREATED, primera.data
        )
        self.assertEqual(
            segunda.status_code, status.HTTP_400_BAD_REQUEST, segunda.data
        )

class DetalleTareaSoloEquipoTestCase(CalendarioTestMixin, APITestCase):

    def setUp(self):
        self.admin = _crear_usuario(
            "admin-detalle@empresa.com",
            tipo_usuario=TipoUsuario.ADMINISTRADOR,
        )
        self.lider = _crear_usuario("lider-detalle@empresa.com")
        self.miembro = _crear_usuario("miembro-detalle@empresa.com")
        self.solicitante = _crear_usuario("solicitante-detalle@empresa.com")
        self.ajeno = _crear_usuario("ajeno-detalle@empresa.com")

        campana = Campana.objects.create(
            nombre="Campana Detalle", codigo="CAMP_DETALLE"
        )
        self.sub = SubCampana.objects.create(
            campana=campana, nombre="Sub Detalle", codigo="SUB_DETALLE"
        )
        self.equipo = Equipo.objects.create(
            nombre="Equipo Detalle", lider=self.lider
        )
        EquipoMiembro.objects.create(
            equipo=self.equipo,
            usuario=self.miembro,
            estado=EquipoMiembro.EstadoMiembro.ACTIVO,
        )
        self.tarea = Tarea.objects.create(
            asunto="Solicitud Detalle",
            descripcion="d",
            subcampana=self.sub,
            estado=Tarea.Estado.EN_DESARROLLO,
            equipo=self.equipo,
            solicitante=self.solicitante,
        )

    def _detalle(self, usuario):
        self.client.force_authenticate(user=usuario)
        return self.client.get(
            reverse("task-detail", args=[self.tarea.id])
        )

    def test_admin_lider_y_miembro_acceden_al_detalle(self):
        for usuario in (self.admin, self.lider, self.miembro):
            res = self._detalle(usuario)
            self.assertEqual(res.status_code, status.HTTP_200_OK, usuario.email)

    def test_solicitante_no_miembro_no_accede_al_detalle(self):
        res = self._detalle(self.solicitante)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_usuario_ajeno_no_accede_al_detalle(self):
        res = self._detalle(self.ajeno)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_solicitante_mantiene_acceso_al_historial_del_modal(self):
        self.client.force_authenticate(user=self.solicitante)
        res = self.client.get(reverse("task-logs", args=[self.tarea.id]))
        self.assertEqual(res.status_code, status.HTTP_200_OK)

class TareasSoloEquipoPropioTestCase(CalendarioTestMixin, APITestCase):

    def setUp(self):
        self.campana = Campana.objects.create(
            nombre="Campana Tareas Equipo", codigo="CAMP_TAREAS_EQ"
        )
        self.sub = SubCampana.objects.create(
            campana=self.campana,
            nombre="Sub Tareas Equipo",
            codigo="SUB_TAREAS_EQ",
        )
        self.lider = _crear_usuario("lider-tareas-eq@empresa.com")
        self.miembro = _crear_usuario("miembro-tareas-eq@empresa.com")
        self.ajeno = _crear_usuario("ajeno-tareas-eq@empresa.com")
        self.otro_equipo = Equipo.objects.create(
            nombre="Equipo Tareas Ajeno", lider=self.ajeno
        )
        self.equipo = Equipo.objects.create(
            nombre="Equipo Tareas Propio", lider=self.lider
        )
        EquipoMiembro.objects.create(
            equipo=self.equipo,
            usuario=self.miembro,
            estado=EquipoMiembro.EstadoMiembro.ACTIVO,
        )
        self.tareas = [
            Tarea.objects.create(
                asunto=f"Solicitud {estado}",
                descripcion="d",
                subcampana=self.sub,
                estado=estado,
                equipo=self.equipo,
                solicitante=self.lider,
            )
            for estado in (
                Tarea.Estado.APROBADO,
                Tarea.Estado.EN_DESARROLLO,
                Tarea.Estado.SOLUCIONADO,
            )
        ]
        self.tarea_ajena = Tarea.objects.create(
            asunto="Solicitud ajena",
            descripcion="d",
            subcampana=self.sub,
            estado=Tarea.Estado.EN_DESARROLLO,
            equipo=self.otro_equipo,
            solicitante=self.ajeno,
        )
        self.params = {
            "estado": [
                Tarea.Estado.APROBADO,
                Tarea.Estado.EN_DESARROLLO,
                Tarea.Estado.SOLUCIONADO,
            ],
            "excluir_espera": "1",
        }

    def test_miembro_solo_ve_solicitudes_de_su_equipo_y_puede_abrir_detalle(self):
        self.client.force_authenticate(user=self.miembro)
        res = self.client.get(reverse("task-list"), self.params)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        ids = {t["id"] for t in res.data}
        self.assertEqual(ids, {t.id for t in self.tareas})
        self.assertNotIn(self.tarea_ajena.id, ids)

        for tarea in self.tareas:
            detalle = self.client.get(
                reverse("task-detail", args=[tarea.id])
            )
            self.assertEqual(detalle.status_code, status.HTTP_200_OK)

    def test_usuario_ajeno_no_ve_ni_accede_a_solicitudes_de_otro_equipo(self):
        self.client.force_authenticate(user=self.ajeno)
        res = self.client.get(reverse("task-list"), self.params)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        ids = {t["id"] for t in res.data}
        self.assertEqual(ids, {self.tarea_ajena.id})
        self.assertTrue(ids.isdisjoint({t.id for t in self.tareas}))
        for tarea in self.tareas:
            detalle = self.client.get(
                reverse("task-detail", args=[tarea.id])
            )
            self.assertEqual(detalle.status_code, status.HTTP_404_NOT_FOUND)
        detalle_propio = self.client.get(
            reverse("task-detail", args=[self.tarea_ajena.id])
        )
        self.assertEqual(detalle_propio.status_code, status.HTTP_200_OK)
