from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from usuarios.models import Equipo, EquipoMiembro, Nivel, User, UserNivel

from .models import Campana, Entidad, SubCampana, PermisoCampana


def _crear_usuario(email, tipo=None):
    user = User.objects.create_user(
        email=email,
        nombres="X",
        apellidos="Y",
        password="segura-123",
    )
    if tipo:
        user.tipo_usuario = tipo
        user.save(update_fields=["tipo_usuario"])
    return user


class MisPermisosTestCase(APITestCase):
    """GET /api/campanas/campanas/mis-permisos/ (campañas permitidas del usuario)."""

    def setUp(self):
        self.campana = Campana.objects.create(nombre="Camp", codigo="CAMP")
        self.sub1 = SubCampana.objects.create(campana=self.campana, nombre="Sub1", codigo="SUB1")
        self.sub2 = SubCampana.objects.create(campana=self.campana, nombre="Sub2", codigo="SUB2")
        self.usuario = _crear_usuario("user@empresa.com")
        PermisoCampana.objects.create(usuario=self.usuario, subcampana=self.sub1)

    def _get(self):
        return self.client.get(reverse("campana-mis-permisos"))

    def test_devuelve_solo_subcampanas_permitidas(self):
        self.client.force_authenticate(user=self.usuario)
        res = self._get()
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(len(res.data), 1)
        self.assertEqual(res.data[0]["id"], self.campana.id)
        self.assertEqual([s["id"] for s in res.data[0]["subcampanas"]], [self.sub1.id])

    def test_permiso_de_campana_completa_incluye_subcampanas(self):
        user2 = _crear_usuario("user2@empresa.com")
        PermisoCampana.objects.create(usuario=user2, campana=self.campana)
        self.client.force_authenticate(user=user2)
        res = self._get()
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(
            {s["id"] for s in res.data[0]["subcampanas"]},
            {self.sub1.id, self.sub2.id},
        )

    def test_admin_ve_todas_las_subcampanas_activas(self):
        admin = _crear_usuario("admin@empresa.com", tipo="ADMINISTRADOR")
        self.client.force_authenticate(user=admin)
        res = self._get()
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        entrada = next(c for c in res.data if c["id"] == self.campana.id)
        self.assertEqual(
            {s["id"] for s in entrada["subcampanas"]},
            {self.sub1.id, self.sub2.id},
        )

    def test_sin_permisos_devuelve_lista_vacia(self):
        user3 = _crear_usuario("user3@empresa.com")
        self.client.force_authenticate(user=user3)
        res = self._get()
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data, [])

    def test_mis_permisos_incluye_entidad(self):
        self.client.force_authenticate(user=self.usuario)
        res = self._get()
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertIn("entidad_nombre", res.data[0])
        self.assertTrue(res.data[0]["entidad_nombre"])

    def test_mis_permisos_hereda_del_lider_del_equipo(self):
        lider = _crear_usuario("lider-equipo@empresa.com")
        PermisoCampana.objects.create(usuario=lider, subcampana=self.sub2)
        equipo = Equipo.objects.create(nombre="Equipo herencia", lider=lider)
        EquipoMiembro.objects.create(
            equipo=equipo,
            usuario=self.usuario,
            rol_en_equipo=EquipoMiembro.RolEnEquipo.MIEMBRO,
            estado=EquipoMiembro.EstadoMiembro.ACTIVO,
        )

        self.client.force_authenticate(user=self.usuario)
        res = self._get()
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(len(res.data), 1)
        self.assertEqual(
            {s["id"] for s in res.data[0]["subcampanas"]},
            {self.sub1.id, self.sub2.id},
        )


class CampanaJerarquiaTestCase(APITestCase):

    def setUp(self):
        self.admin = _crear_usuario("admin-entidad@empresa.com", tipo="ADMINISTRADOR")
        self.entidad = Entidad.objects.create(
            nombre="Entidad API", razon_social="Entidad API SAC"
        )
        self.client.force_authenticate(user=self.admin)

    def test_crear_campana_requiere_entidad(self):
        res = self.client.post(
            reverse("campana-list"),
            {"nombre": "Campa?a sin entidad"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_crear_campana_con_entidad(self):
        res = self.client.post(
            reverse("campana-list"),
            {"entidad": self.entidad.id, "nombre": "Campa?a API"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        campana = Campana.objects.get(id=res.data["id"])
        self.assertEqual(campana.entidad_id, self.entidad.id)
        self.assertEqual(res.data["entidad_nombre"], self.entidad.nombre)

    def test_no_permite_mismo_nombre_en_entidad(self):
        Campana.objects.create(entidad=self.entidad, nombre="Repetida")
        res = self.client.post(
            reverse("campana-list"),
            {"entidad": self.entidad.id, "nombre": "repetida"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)


class BorradoLogicoTestCase(APITestCase):

    def setUp(self):
        self.admin = _crear_usuario("admin-borrado@empresa.com", tipo="ADMINISTRADOR")
        self.entidad = Entidad.objects.create(nombre="Entidad Soft")
        self.campana = Campana.objects.create(
            entidad=self.entidad,
            nombre="Campana Soft",
        )
        self.sub = SubCampana.objects.create(
            campana=self.campana,
            nombre="Sub Soft",
        )
        self.client.force_authenticate(user=self.admin)

    def test_eliminar_campana_es_logico_y_en_cascada(self):
        res = self.client.delete(
            reverse("campana-detail", args=[self.campana.id])
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

        self.campana.refresh_from_db()
        self.sub.refresh_from_db()
        self.assertTrue(self.campana.eliminado)
        self.assertFalse(self.campana.activo)
        self.assertTrue(self.sub.eliminado)
        self.assertFalse(self.sub.activo)
        self.assertTrue(Campana.objects.filter(pk=self.campana.pk).exists())
        self.assertTrue(SubCampana.objects.filter(pk=self.sub.pk).exists())

    def test_lista_excluye_eliminados_por_defecto(self):
        self.client.delete(reverse("campana-detail", args=[self.campana.id]))

        res = self.client.get(reverse("campana-list"))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertNotIn(self.campana.id, [c["id"] for c in res.data])

        res = self.client.get(
            reverse("campana-list"),
            {"incluir_eliminados": "1"},
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn(self.campana.id, [c["id"] for c in res.data])


    def test_permite_reutilizar_nombre_tras_eliminar(self):
        self.client.delete(reverse("campana-detail", args=[self.campana.id]))

        res = self.client.post(
            reverse("campana-list"),
            {"entidad": self.entidad.id, "nombre": "Campana Soft"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertNotEqual(res.data["id"], self.campana.id)

    def test_eliminar_entidad_elimina_campanas_y_subcampanas(self):
        res = self.client.delete(
            reverse("entidad-detail", args=[self.entidad.id])
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

        self.entidad.refresh_from_db()
        self.campana.refresh_from_db()
        self.sub.refresh_from_db()
        self.assertTrue(self.entidad.eliminado)
        self.assertTrue(self.campana.eliminado)
        self.assertTrue(self.sub.eliminado)


class EntidadApiTestCase(APITestCase):

    def setUp(self):
        self.admin = User.objects.create_user(
            email="admin-entidades@empresa.com",
            nombres="Admin",
            apellidos="Entidades",
            password="segura-123",
        )
        self.admin.tipo_usuario = "ADMINISTRADOR"
        self.admin.save(update_fields=["tipo_usuario"])
        self.client.force_authenticate(user=self.admin)

    def test_admin_crea_y_lista_entidad(self):
        res = self.client.post(
            reverse("entidad-list"),
            {
                "nombre": "Entidad Nueva",
                "razon_social": "Entidad Nueva SAC",
                "ruc": "20123456789",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertTrue(Entidad.objects.filter(nombre="Entidad Nueva").exists())

        res = self.client.get(reverse("entidad-list"))
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_colaborador_no_puede_listar_entidades(self):
        colaborador = User.objects.create_user(
            email="colaborador-entidades@empresa.com",
            nombres="Colaborador",
            apellidos="Entidades",
            password="segura-123",
        )
        self.client.force_authenticate(user=colaborador)

        res = self.client.get(reverse("entidad-list"))

        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)


class PermisoCampanaRestriccionTestCase(APITestCase):
    """Un permiso de subcampaña exige un aprobador superior que la cubra."""

    def setUp(self):
        self.admin = _crear_usuario("admin-perm@empresa.com", tipo="ADMINISTRADOR")

        self.campana = Campana.objects.create(nombre="Camp Perm", codigo="CAMP_PERM")
        self.sub1 = SubCampana.objects.create(
            campana=self.campana, nombre="Sub1", codigo="SUB1"
        )
        self.sub2 = SubCampana.objects.create(
            campana=self.campana, nombre="Sub2", codigo="SUB2"
        )

        # Jerarquía: Alto -> Bajo.
        self.nivel_alto = Nivel.objects.create(
            nombre="Alto",
            puede_liderar=True,
            puede_aprobar_superior=True,
        )
        self.nivel_bajo = Nivel.objects.create(
            nombre="Bajo",
            superior=self.nivel_alto,
            puede_liderar=False,
        )

        self.user1 = _crear_usuario("user1-perm@empresa.com")
        UserNivel.objects.create(usuario=self.user1, nivel=self.nivel_bajo)

        self.superior = _crear_usuario("superior-perm@empresa.com")
        UserNivel.objects.create(usuario=self.superior, nivel=self.nivel_alto)
        PermisoCampana.objects.create(usuario=self.superior, subcampana=self.sub1)

        self.client.force_authenticate(user=self.admin)

    def _post(self, subcampana):
        return self.client.post(
            reverse("permiso-campana-list"),
            {"usuario": self.user1.id, "subcampana": subcampana.id},
            format="json",
        )

    def test_permite_subcampana_con_aprobador_superior(self):
        res = self._post(self.sub1)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertTrue(
            PermisoCampana.objects.filter(
                usuario=self.user1, subcampana=self.sub1
            ).exists()
        )

    def test_bloquea_subcampana_sin_aprobador_superior(self):
        res = self._post(self.sub2)
        self.assertEqual(
            res.status_code, status.HTTP_400_BAD_REQUEST, res.data
        )
        self.assertIn("subcampana", res.data)

    def test_bloquea_si_superior_no_puede_aprobar_como_superior(self):
        self.nivel_alto.puede_aprobar_superior = False
        self.nivel_alto.save(update_fields=["puede_aprobar_superior"])

        res = self._post(self.sub1)
        self.assertEqual(
            res.status_code, status.HTTP_400_BAD_REQUEST, res.data
        )

    def test_autoaprobar_omite_la_restriccion(self):
        self.nivel_bajo.auto_aprobar = True
        self.nivel_bajo.save(update_fields=["auto_aprobar"])

        res = self._post(self.sub2)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)

    def test_endpoint_elegibles_restringe_subcampanas(self):
        res = self.client.get(
            reverse("permiso-campana-elegibles"),
            {"usuario": self.user1.id},
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertTrue(res.data["restringido"])
        self.assertEqual(res.data["permitidas"], [self.sub1.id])

    def test_endpoint_elegibles_sin_restriccion_por_autoaprobar(self):
        self.nivel_bajo.auto_aprobar = True
        self.nivel_bajo.save(update_fields=["auto_aprobar"])

        res = self.client.get(
            reverse("permiso-campana-elegibles"),
            {"usuario": self.user1.id},
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertFalse(res.data["restringido"])
        self.assertIsNone(res.data["permitidas"])

