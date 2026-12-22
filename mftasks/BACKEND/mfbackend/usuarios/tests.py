from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from entidades.models import Campana, SubCampana

from .azure import AzureTokenValidationError
from .disponibilidad import excluir_no_disponibles
from .models import (
    DisponibilidadUsuario,
    Equipo,
    EquipoMiembro,
    Nivel,
    User,
    UserNivel,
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


class UsuarioSSOTestCase(APITestCase):

    def setUp(self):

        self.usuario = User.objects.create_user(
            email="jose@empresa.com",
            nombres="José",
            apellidos="Pérez",
            cargo="Asistente",
            password="clave-segura-123",
        )

        self.rol_admin, _ = Nivel.objects.get_or_create(
            nombre="Administrador",
            defaults={"descripcion": "Administra el sistema", "es_sistema": True},
        )

        UserNivel.objects.create(
            usuario=self.usuario,
            nivel=self.rol_admin,
        )
        self.usuario.tipo_usuario = "ADMINISTRADOR"
        self.usuario.save(update_fields=["tipo_usuario"])

        self.claims_validos = {
            "azure_id": "08a3b2c1-0000-0000-0000-000000000001",
            "email": "jose@empresa.com",
            "nombres": "José Pérez",
        }

        self.url_login = reverse("microsoft-login")

    @patch(
        "usuarios.views.AzureTokenValidator.validar",
        return_value={
            "azure_id": "08a3b2c1-0000-0000-0000-000000000001",
            "email": "jose@empresa.com",
            "nombres": "José Pérez",
        },
    )
    def test_login_valido_retorna_tokens(self, mock_validar):

        respuesta = self.client.post(
            self.url_login,
            {"access_token": "token-azure-falso"},
            format="json",
        )

        self.assertEqual(respuesta.status_code, status.HTTP_200_OK)

        self.assertIn("access", respuesta.data)
        self.assertIn("refresh", respuesta.data)
        self.assertEqual(
            respuesta.data["user"]["email"],
            "jose@empresa.com",
        )
        self.assertEqual(
            respuesta.data["user"]["tipo_usuario"],
            "ADMINISTRADOR",
        )

        self.usuario.refresh_from_db()

        self.assertEqual(
            self.usuario.azure_id,
            "08a3b2c1-0000-0000-0000-000000000001",
        )

    @patch(
        "usuarios.views.AzureTokenValidator.validar",
        return_value={
            "azure_id": "08a3b2c1-0000-0000-0000-000000000002",
            "email": "jose@empresa.com",
            "nombres": "José Pérez",
        },
    )
    def test_login_ignora_sesion_django_autenticada(self, mock_validar):
        # Con una sesión Django activa (cookie sessionid) el login JWT no debe
        # fallar por CSRF: DRF ya no usa SessionAuthentication.
        self.assertTrue(
            self.client.login(
                email="jose@empresa.com",
                password="clave-segura-123",
            )
        )

        respuesta = self.client.post(
            self.url_login,
            {"access_token": "token-azure-falso"},
            format="json",
        )

        self.assertEqual(respuesta.status_code, status.HTTP_200_OK)
        self.assertIn("access", respuesta.data)

    @patch(
        "usuarios.views.AzureTokenValidator.validar",
        side_effect=AzureTokenValidationError("Token inválido."),
    )
    def test_login_token_invalido_rechazado(self, mock_validar):

        respuesta = self.client.post(
            self.url_login,
            {"access_token": "token-azure-invalido"},
            format="json",
        )

        self.assertEqual(
            respuesta.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_login_sin_token_devuelve_400(self):

        respuesta = self.client.post(self.url_login, {}, format="json")

        self.assertEqual(
            respuesta.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    @patch(
        "usuarios.views.AzureTokenValidator.validar",
        return_value={
            "azure_id": "08a3b2c1-0000-0000-0000-000000000003",
            "email": "jose@empresa.com",
            "nombres": "José Pérez",
        },
    )
    def test_login_acepta_id_token(self, mock_validar):

        respuesta = self.client.post(
            self.url_login,
            {"id_token": "id-token-azure-falso"},
            format="json",
        )

        self.assertEqual(respuesta.status_code, status.HTTP_200_OK)
        self.assertIn("access", respuesta.data)

    @patch(
        "usuarios.views.AzureTokenValidator.validar",
        return_value={
            "azure_id": "08a3b2c1-0000-0000-0000-000000000099",
            "email": "desconocido@otra.com",
            "nombres": "X",
        },
    )
    def test_login_usuario_no_registrado_rechazado(self, mock_validar):

        respuesta = self.client.post(
            self.url_login,
            {"access_token": "token-azure"},
            format="json",
        )

        self.assertEqual(
            respuesta.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    @patch(
        "usuarios.views.AzureTokenValidator.validar",
        return_value={
            "azure_id": "08a3b2c1-0000-0000-0000-000000000002",
            "email": "jose@empresa.com",
            "nombres": "José Pérez",
        },
    )
    def test_login_usuario_inactivo_rechazado(self, mock_validar):

        self.usuario.is_active = False
        self.usuario.save(update_fields=["is_active"])

        respuesta = self.client.post(
            self.url_login,
            {"access_token": "token-azure"},
            format="json",
        )

        self.assertEqual(
            respuesta.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_me_requiere_autenticacion(self):

        respuesta = self.client.get(reverse("me"))

        self.assertEqual(
            respuesta.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_me_devuelve_usuario_autenticado(self):

        self.client.force_authenticate(user=self.usuario)

        respuesta = self.client.get(reverse("me"))

        self.assertEqual(respuesta.status_code, status.HTTP_200_OK)
        self.assertEqual(
            respuesta.data["email"],
            "jose@empresa.com",
        )
        self.assertEqual(respuesta.data["tipo_usuario"], "ADMINISTRADOR")
        self.assertEqual(respuesta.data["nivel_nombre"], "Administrador")
        self.assertEqual(respuesta.data["cargo"], "Asistente")
        for campo in (
            "dni",
            "telefono",
            "descripcion_cargo",
            "disponibilidad",
            "is_active",
            "activo",
            "bloqueo_estado_rol",
        ):
            self.assertNotIn(campo, respuesta.data)


class EquipoVisibilidadTestCase(APITestCase):

    def setUp(self):
        self.lider_a = User.objects.create_user(
            email="lidera@empresa.com", nombres="Líder", apellidos="A", password="x"
        )
        self.lider_b = User.objects.create_user(
            email="liderb@empresa.com", nombres="Líder", apellidos="B", password="x"
        )
        self.miembro = User.objects.create_user(
            email="miembro@empresa.com", nombres="Miem", apellidos="Bro", password="x"
        )

        self.equipo_a = Equipo.objects.create(nombre="Equipo A", lider=self.lider_a)
        self.equipo_b = Equipo.objects.create(nombre="Equipo B", lider=self.lider_b)

        EquipoMiembro.objects.create(equipo=self.equipo_a, usuario=self.miembro)

    def test_miembro_ve_todos_los_equipos(self):
        self.client.force_authenticate(user=self.miembro)

        res = self.client.get(reverse("equipo-list"))

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.data if isinstance(res.data, list) else res.data.get("results", [])
        ids = {e["id"] for e in data}
        self.assertEqual(ids, {self.equipo_a.id, self.equipo_b.id})

    def test_solicitante_ve_conteo_y_miembros_activos(self):
        solicitante = _crear_usuario("cliente-count@empresa.com")
        _asignar_rol(solicitante, "CLIENTE")
        self.client.force_authenticate(user=solicitante)

        res = self.client.get(reverse("equipo-detail", args=[self.equipo_a.id]))

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["miembros_count"], 2)
        self.assertTrue(res.data["miembros"])

    def test_colaborador_no_recibe_campos_personales_no_usados(self):
        self.client.force_authenticate(user=self.miembro)

        res = self.client.get(reverse("equipo-detail", args=[self.equipo_a.id]))

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data["miembros"])
        for miembro in res.data["miembros"]:
            for campo in (
                "dni",
                "telefono",
                "descripcion_cargo",
                "codigo",
                "fecha_ingreso",
                "usuario",
            ):
                self.assertNotIn(campo, miembro)
            self.assertIn("email", miembro)
            self.assertIn("cargo", miembro)
            self.assertIn("disponibilidad", miembro)

        self.assertIsNotNone(res.data["lider"])
        for campo in (
            "dni",
            "telefono",
            "descripcion_cargo",
            "nivel",
            "nivel_nombre",
            "tipo_usuario",
            "is_active",
            "activo",
            "bloqueo_estado_rol",
            "puede_liderar",
        ):
            self.assertNotIn(campo, res.data["lider"])


class DirectorioUsuariosPrivadoTestCase(APITestCase):

    def test_colaborador_no_puede_listar_usuarios(self):
        colaborador = _crear_usuario("directorio-colab@empresa.com")
        self.client.force_authenticate(user=colaborador)

        res = self.client.get(reverse("user-list"))

        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_lista_usuarios_con_campos_de_administracion(self):
        admin = _crear_usuario("directorio-admin@empresa.com")
        admin.tipo_usuario = "ADMINISTRADOR"
        admin.save(update_fields=["tipo_usuario"])
        _crear_usuario("directorio-otro@empresa.com")

        self.client.force_authenticate(user=admin)
        res = self.client.get(reverse("user-list"))

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.data if isinstance(res.data, list) else res.data.get("results", [])
        self.assertTrue(data)
        for campo in ("dni", "cargo", "descripcion_cargo", "telefono", "nivel"):
            self.assertIn(campo, data[0])

class EquipoTipoTestCase(APITestCase):

    def test_rol_equipo_se_deriva_del_rol_efectivo(self):
        gerente = _crear_usuario("g@empresa.com")
        _asignar_rol(gerente, "GERENTE")
        jefe = _crear_usuario("j@empresa.com")
        _asignar_rol(jefe, "JEFE")
        gtr = _crear_usuario("t@empresa.com")
        _asignar_rol(gtr, "GTR")

        self.assertEqual(
            Equipo.objects.create(
                nombre="Eq G", lider=gerente
            ).nivel.nombre.upper(),
            "GERENTE",
        )
        self.assertEqual(
            Equipo.objects.create(
                nombre="Eq J", lider=jefe
            ).nivel.nombre.upper(),
            "JEFE",
        )
        self.assertEqual(
            Equipo.objects.create(
                nombre="Eq T", lider=gtr
            ).nivel.nombre.upper(),
            "GTR",
        )

    def test_lider_no_ve_equipos_de_sus_integrantes(self):
        """Se eliminó la visibilidad hacia abajo: el líder solo ve sus equipos."""
        from .permissions import ids_equipos_visibles

        jefe = _crear_usuario("jefe@empresa.com")
        _asignar_rol(jefe, "JEFE")
        gtr = _crear_usuario("gtr@empresa.com")
        _asignar_rol(gtr, "GTR")

        equipo_jefe = Equipo.objects.create(nombre="Eq Jefe", lider=jefe)
        equipo_gtr = Equipo.objects.create(nombre="Eq GTR", lider=gtr)

        EquipoMiembro.objects.create(equipo=equipo_jefe, usuario=gtr)

        visibles = ids_equipos_visibles(jefe)
        self.assertIn(equipo_jefe.id, visibles)
        self.assertNotIn(equipo_gtr.id, visibles)


class EquipoCreacionPermisosTestCase(APITestCase):

    def setUp(self):
        self.admin = _crear_usuario("adminc@empresa.com")
        _asignar_rol(self.admin, "Administrador")
        self.gtr = _crear_usuario("gtrc@empresa.com")
        _asignar_rol(self.gtr, "GTR")
        self.miembro = _crear_usuario("miembroc@empresa.com")
        _asignar_rol(self.miembro, "miembro")

    def test_no_admin_no_puede_crear_equipo(self):
        self.client.force_authenticate(user=self.gtr)

        res = self.client.post(
            reverse("equipo-list"),
            {"nombre": "Equipo propio", "lider": self.gtr.codigo},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_miembro_no_puede_crear_equipo(self):
        self.client.force_authenticate(user=self.miembro)

        res = self.client.post(
            reverse("equipo-list"),
            {"nombre": "No permitido", "lider": self.miembro.codigo},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_crea_con_lider_elegible(self):
        self.client.force_authenticate(user=self.admin)

        res = self.client.post(
            reverse("equipo-list"),
            {"nombre": "Equipo admin", "lider": self.gtr.codigo},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        equipo = Equipo.objects.get(nombre="Equipo admin")
        self.assertEqual(equipo.lider_id, self.gtr.id)

    def test_admin_crea_equipo_con_alcance(self):
        self.client.force_authenticate(user=self.admin)

        res = self.client.post(
            reverse("equipo-list"),
            {
                "nombre": "Equipo cualquier nivel",
                "lider": self.gtr.codigo,
                "incluye_inferiores": True,
                "solo_inferiores_directos": False,
            },
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        equipo = Equipo.objects.get(nombre="Equipo cualquier nivel")
        self.assertTrue(equipo.incluye_inferiores)
        self.assertFalse(equipo.solo_inferiores_directos)
        self.assertTrue(res.data["incluye_inferiores"])
        self.assertFalse(res.data["solo_inferiores_directos"])

    def test_admin_requiere_lider(self):
        self.client.force_authenticate(user=self.admin)

        res = self.client.post(
            reverse("equipo-list"),
            {"nombre": "Sin lider"},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_admin_rechaza_lider_no_elegible(self):
        self.client.force_authenticate(user=self.admin)

        res = self.client.post(
            reverse("equipo-list"),
            {"nombre": "Equipo invalido", "lider": self.miembro.codigo},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_administrador_no_puede_ser_lider(self):
        self.admin.tipo_usuario = "ADMINISTRADOR"
        self.admin.save(update_fields=["tipo_usuario"])
        _asignar_rol(self.admin, "GTR")

        self.client.force_authenticate(user=self.admin)

        res = self.client.post(
            reverse("equipo-list"),
            {"nombre": "Equipo admin lider", "lider": self.admin.codigo},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)


class EquipoAdminAccionesTestCase(APITestCase):

    def setUp(self):
        from tasks.models import Tarea

        self.admin = _crear_usuario("adminacc@empresa.com")
        _asignar_rol(self.admin, "Administrador")
        self.lider = _crear_usuario("lideracc@empresa.com")
        _asignar_rol(self.lider, "GTR")
        self.equipo = Equipo.objects.create(
            nombre="Equipo acciones",
            lider=self.lider,
        )
        self.Tarea = Tarea

    def test_admin_renombra_equipo(self):
        self.client.force_authenticate(user=self.admin)

        res = self.client.patch(
            reverse("equipo-detail", args=[self.equipo.id]),
            {"nombre": "Equipo renombrado"},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.equipo.refresh_from_db()
        self.assertEqual(self.equipo.nombre, "Equipo renombrado")

    def test_admin_edita_alcance_integrantes(self):
        self.client.force_authenticate(user=self.admin)

        res = self.client.patch(
            reverse("equipo-detail", args=[self.equipo.id]),
            {"incluye_inferiores": True, "solo_inferiores_directos": False},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.equipo.refresh_from_db()
        self.assertTrue(self.equipo.incluye_inferiores)
        self.assertFalse(self.equipo.solo_inferiores_directos)

    def test_admin_rechaza_alcance_sin_opciones(self):
        self.client.force_authenticate(user=self.admin)

        res = self.client.patch(
            reverse("equipo-detail", args=[self.equipo.id]),
            {
                "incluye_superiores": False,
                "incluye_inferiores": False,
                "incluye_mismo_nivel": False,
                "solo_inferiores_directos": False,
            },
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_admin_rechaza_alcance_exclusivo_combinado(self):
        self.client.force_authenticate(user=self.admin)

        res = self.client.patch(
            reverse("equipo-detail", args=[self.equipo.id]),
            {
                "incluye_inferiores": True,
                "solo_inferiores_directos": True,
            },
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_admin_elimina_equipo_sin_solicitudes_abiertas(self):
        self.client.force_authenticate(user=self.admin)

        res = self.client.delete(
            reverse("equipo-detail", args=[self.equipo.id]),
        )

        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.equipo.refresh_from_db()
        self.assertFalse(self.equipo.activo)

    def test_admin_no_elimina_equipo_con_solicitud_abierta(self):
        self.Tarea.objects.create(
            asunto="Solicitud abierta",
            descripcion="d",
            estado=self.Tarea.Estado.EN_ESPERA_SUPERIORES,
            equipo=self.equipo,
            solicitante=self.lider,
        )
        self.client.force_authenticate(user=self.admin)

        res = self.client.delete(
            reverse("equipo-detail", args=[self.equipo.id]),
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.equipo.refresh_from_db()
        self.assertTrue(self.equipo.activo)

    def test_admin_reactiva_equipo(self):
        self.equipo.activo = False
        self.equipo.save(update_fields=["activo"])
        self.client.force_authenticate(user=self.admin)

        res = self.client.patch(
            reverse("equipo-detail", args=[self.equipo.id]),
            {"activo": True},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.equipo.refresh_from_db()
        self.assertTrue(self.equipo.activo)


class EquipoCambiarLiderTestCase(APITestCase):

    def setUp(self):
        self.admin = _crear_usuario("adminlider@empresa.com")
        _asignar_rol(self.admin, "Administrador")

        self.lider = _crear_usuario("lideractual@empresa.com")
        _asignar_rol(self.lider, "GTR")

        self.candidato = _crear_usuario("nuevolider@empresa.com")
        _asignar_rol(self.candidato, "GTR")

        self.otro_rol = _crear_usuario("otrorol@empresa.com")
        _asignar_rol(self.otro_rol, "miembro")

        self.equipo = Equipo.objects.create(
            nombre="Equipo cambio líder",
            lider=self.lider,
        )

    def _url(self):
        return reverse("equipo-cambiar-lider", args=[self.equipo.id])

    def test_admin_cambia_lider_por_mismo_rol(self):
        self.client.force_authenticate(user=self.admin)

        res = self.client.post(
            self._url(),
            {"codigo": self.candidato.codigo},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.equipo.refresh_from_db()
        self.assertEqual(self.equipo.lider_id, self.candidato.id)

        # El líder anterior sale del grupo (no queda como miembro).
        self.assertFalse(
            EquipoMiembro.objects.filter(
                equipo=self.equipo,
                usuario=self.lider,
            ).exists()
        )
        nuevo = EquipoMiembro.objects.get(
            equipo=self.equipo,
            usuario=self.candidato,
        )
        self.assertEqual(nuevo.rol_en_equipo, EquipoMiembro.RolEnEquipo.LIDER)

    def test_traspasa_subtareas_pendientes_al_nuevo_lider(self):
        from tasks.models import Subtarea, Tarea

        campana = Campana.objects.create(
            nombre="Camp Cambio Lider",
            codigo="CAMP_CAMBIO_LIDER",
        )
        sub = SubCampana.objects.create(
            campana=campana,
            nombre="Sub Cambio Lider",
            codigo="SUB_CAMBIO_LIDER",
        )
        tarea = Tarea.objects.create(
            asunto="Tarea del equipo",
            descripcion="d",
            subcampana=sub,
            estado=Tarea.Estado.EN_DESARROLLO,
            equipo=self.equipo,
        )
        pendiente = Subtarea.objects.create(
            tarea=tarea,
            descripcion="pendiente",
            estado=Subtarea.Estado.EN_ESPERA,
            peso=1,
        )
        pendiente.asignados.set([self.lider])

        otro_equipo = Equipo.objects.create(
            nombre="Equipo ajeno",
            lider=self.candidato,
        )
        otra_tarea = Tarea.objects.create(
            asunto="Tarea ajena",
            descripcion="d",
            subcampana=sub,
            estado=Tarea.Estado.EN_DESARROLLO,
            equipo=otro_equipo,
        )
        ajena = Subtarea.objects.create(
            tarea=otra_tarea,
            descripcion="ajena",
            estado=Subtarea.Estado.EN_ESPERA,
            peso=1,
        )
        ajena.asignados.set([self.lider])

        self.client.force_authenticate(user=self.admin)
        res = self.client.post(
            self._url(),
            {"usuario_id": self.candidato.id},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        pendiente.refresh_from_db()
        ajena.refresh_from_db()
        self.assertTrue(pendiente.asignados.filter(pk=self.candidato.id).exists())
        # Las subtareas de otros equipos no se traspasan.
        self.assertTrue(ajena.asignados.filter(pk=self.lider.id).exists())

    def test_alcance_flexible_acepta_nivel_distinto(self):
        subgerente = _crear_usuario("subgerente-lider@empresa.com")
        _asignar_rol(subgerente, "SUBGERENTE")
        jefe_candidato = _crear_usuario("jefe-candidato@empresa.com")
        _asignar_rol(jefe_candidato, "JEFE")

        equipo = Equipo.objects.create(
            nombre="Equipo alcance flexible",
            lider=subgerente,
            solo_inferiores_directos=False,
            incluye_inferiores=True,
        )

        self.client.force_authenticate(user=self.admin)
        res = self.client.post(
            reverse("equipo-cambiar-lider", args=[equipo.id]),
            {"usuario_id": jefe_candidato.id},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        equipo.refresh_from_db()
        self.assertEqual(equipo.lider_id, jefe_candidato.id)
        nivel_jefe = Nivel.objects.get(nombre__iexact="JEFE")
        self.assertEqual(equipo.nivel_id, nivel_jefe.id)

    def test_alcance_flexible_rechaza_nivel_fuera_de_alcance(self):
        subgerente = _crear_usuario("subgerente-lider2@empresa.com")
        _asignar_rol(subgerente, "SUBGERENTE")
        jefe_candidato = _crear_usuario("jefe-candidato2@empresa.com")
        _asignar_rol(jefe_candidato, "JEFE")

        equipo = Equipo.objects.create(
            nombre="Equipo alcance mismo nivel",
            lider=subgerente,
            solo_inferiores_directos=False,
            incluye_mismo_nivel=True,
        )

        self.client.force_authenticate(user=self.admin)
        res = self.client.post(
            reverse("equipo-cambiar-lider", args=[equipo.id]),
            {"usuario_id": jefe_candidato.id},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.data)
        equipo.refresh_from_db()
        self.assertEqual(equipo.lider_id, subgerente.id)

    def test_solo_inferiores_directos_rechaza_nivel_distinto(self):
        jefe = _crear_usuario("jefe-solo@empresa.com")
        _asignar_rol(jefe, "JEFE")
        self.client.force_authenticate(user=self.admin)

        res = self.client.post(
            self._url(),
            {"usuario_id": jefe.id},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.equipo.refresh_from_db()
        self.assertEqual(self.equipo.lider_id, self.lider.id)

    def test_solo_admin_puede_cambiar_lider(self):
        self.client.force_authenticate(user=self.lider)

        res = self.client.post(
            self._url(),
            {"codigo": self.candidato.codigo},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.equipo.refresh_from_db()
        self.assertEqual(self.equipo.lider_id, self.lider.id)

    def test_rechaza_candidato_con_rol_distinto(self):
        self.client.force_authenticate(user=self.admin)

        res = self.client.post(
            self._url(),
            {"usuario_id": self.otro_rol.id},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.equipo.refresh_from_db()
        self.assertEqual(self.equipo.lider_id, self.lider.id)

    def test_rechaza_candidato_inactivo(self):
        self.candidato.is_active = False
        self.candidato.save(update_fields=["is_active"])
        self.client.force_authenticate(user=self.admin)

        res = self.client.post(
            self._url(),
            {"usuario_id": self.candidato.id},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.equipo.refresh_from_db()
        self.assertEqual(self.equipo.lider_id, self.lider.id)


class EquipoBajaMiembroTestCase(APITestCase):

    def setUp(self):
        from tasks.models import Tarea

        self.lider = _crear_usuario("liderbaja@empresa.com")
        _asignar_rol(self.lider, "GTR")
        self.miembro = _crear_usuario("miembrobaja@empresa.com")
        _asignar_rol(self.miembro, "miembro")

        self.equipo = Equipo.objects.create(nombre="Equipo Baja", lider=self.lider)
        self.membresia = EquipoMiembro.objects.create(
            equipo=self.equipo,
            usuario=self.miembro,
            rol_en_equipo=EquipoMiembro.RolEnEquipo.MIEMBRO,
            estado=EquipoMiembro.EstadoMiembro.ACTIVO,
        )

        self.campana = Campana.objects.create(nombre="Camp Baja", codigo="CAMP_BAJA")
        self.sub = SubCampana.objects.create(campana=self.campana, nombre="Sub Baja", codigo="SUB_BAJA")
        self.tarea = Tarea.objects.create(
            asunto="Tarea baja",
            descripcion="d",
            subcampana=self.sub,
            estado=Tarea.Estado.EN_DESARROLLO,
            equipo=self.equipo,
        )

    def _url_estado(self):
        return reverse("equipo-gestionar-estado", args=[self.equipo.id, self.miembro.id])

    def test_baja_elimina_la_membresia(self):
        self.client.force_authenticate(user=self.lider)

        res = self.client.post(self._url_estado(), {"estado": "INACTIVO"}, format="json")

        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertTrue(res.data.get("deleted"))
        self.assertFalse(
            EquipoMiembro.objects.filter(equipo=self.equipo, usuario=self.miembro).exists()
        )

    def test_baja_con_subtareas_pendientes_no_elimina(self):
        from tasks.models import Subtarea

        subtarea = Subtarea.objects.create(
            tarea=self.tarea,
            descripcion="pendiente",
            peso=1,
            estado=Subtarea.Estado.EN_ESPERA,
        )
        subtarea.asignados.set([self.miembro])

        self.client.force_authenticate(user=self.lider)
        res = self.client.post(self._url_estado(), {"estado": "INACTIVO"}, format="json")

        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        self.assertTrue(
            EquipoMiembro.objects.filter(equipo=self.equipo, usuario=self.miembro).exists()
        )


class AgregarMiembroRolesTestCase(APITestCase):

    def setUp(self):
        self.jefe = _crear_usuario("jefeeq@empresa.com")
        _asignar_rol(self.jefe, "JEFE")
        self.equipo = Equipo.objects.create(nombre="Equipo Jefe", lider=self.jefe)

        self.gtr = _crear_usuario("gtrmiembro@empresa.com")
        _asignar_rol(self.gtr, "GTR")
        self.equipo_gtr = Equipo.objects.create(nombre="Equipo GTR X", lider=self.gtr)

        self.miembro = _crear_usuario("miembroeq@empresa.com")
        _asignar_rol(self.miembro, "miembro")

        self.cliente = _crear_usuario("clienteeq@empresa.com")
        _asignar_rol(self.cliente, "CLIENTE")

    def test_agregar_gtr_como_miembro(self):
        self.client.force_authenticate(user=self.jefe)

        res = self.client.post(
            reverse("equipo-agregar-miembro", args=[self.equipo.id]),
            {"codigo": self.gtr.codigo},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertTrue(
            EquipoMiembro.objects.filter(equipo=self.equipo, usuario=self.gtr).exists()
        )

    def test_no_agregar_cliente(self):
        self.client.force_authenticate(user=self.jefe)

        res = self.client.post(
            reverse("equipo-agregar-miembro", args=[self.equipo.id]),
            {"codigo": self.cliente.codigo},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_no_agregar_miembro_a_equipo_de_jefe(self):
        self.client.force_authenticate(user=self.jefe)

        res = self.client.post(
            reverse("equipo-agregar-miembro", args=[self.equipo.id]),
            {"codigo": self.miembro.codigo},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_agregar_nieto_cuando_alcance_cualquiera(self):
        self.equipo.incluye_inferiores = True
        self.equipo.solo_inferiores_directos = False
        self.equipo.save(
            update_fields=["incluye_inferiores", "solo_inferiores_directos"]
        )

        self.client.force_authenticate(user=self.jefe)

        res = self.client.post(
            reverse("equipo-agregar-miembro", args=[self.equipo.id]),
            {"codigo": self.miembro.codigo},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)

    def test_candidatos_incluyen_nieto_cuando_alcance_cualquiera(self):
        self.equipo.incluye_inferiores = True
        self.equipo.solo_inferiores_directos = False
        self.equipo.save(
            update_fields=["incluye_inferiores", "solo_inferiores_directos"]
        )

        self.client.force_authenticate(user=self.jefe)

        res = self.client.get(
            reverse("equipo-candidatos", args=[self.equipo.id])
        )

        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        ids = {candidato["id"] for candidato in res.data}
        self.assertIn(self.miembro.id, ids)

    def test_agregar_mismo_nivel_cuando_configurado(self):
        self.equipo.incluye_mismo_nivel = True
        self.equipo.solo_inferiores_directos = False
        self.equipo.save(
            update_fields=["incluye_mismo_nivel", "solo_inferiores_directos"]
        )

        par = _crear_usuario("parjefe@empresa.com")
        _asignar_rol(par, "JEFE")

        self.client.force_authenticate(user=self.jefe)
        res = self.client.post(
            reverse("equipo-agregar-miembro", args=[self.equipo.id]),
            {"codigo": par.codigo},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)

    def test_agregar_superior_cuando_configurado(self):
        self.equipo.incluye_superiores = True
        self.equipo.solo_inferiores_directos = False
        self.equipo.save(
            update_fields=["incluye_superiores", "solo_inferiores_directos"]
        )

        subgerente = _crear_usuario("subgerente@empresa.com")
        _asignar_rol(subgerente, "SUBGERENTE")

        self.client.force_authenticate(user=self.jefe)
        res = self.client.post(
            reverse("equipo-agregar-miembro", args=[self.equipo.id]),
            {"codigo": subgerente.codigo},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)

    def test_solo_directos_rechaza_mismo_y_superior(self):
        par = _crear_usuario("parjefe2@empresa.com")
        _asignar_rol(par, "JEFE")
        subgerente = _crear_usuario("subgerente2@empresa.com")
        _asignar_rol(subgerente, "SUBGERENTE")

        self.client.force_authenticate(user=self.jefe)

        res_par = self.client.post(
            reverse("equipo-agregar-miembro", args=[self.equipo.id]),
            {"codigo": par.codigo},
            format="json",
        )
        self.assertEqual(res_par.status_code, status.HTTP_400_BAD_REQUEST)

        res_sup = self.client.post(
            reverse("equipo-agregar-miembro", args=[self.equipo.id]),
            {"codigo": subgerente.codigo},
            format="json",
        )
        self.assertEqual(res_sup.status_code, status.HTTP_400_BAD_REQUEST)

    def test_alcance_es_independiente_por_equipo(self):
        equipo_cualquiera = Equipo.objects.create(
            nombre="Equipo Jefe Cualquiera",
            lider=self.jefe,
            incluye_inferiores=True,
            solo_inferiores_directos=False,
        )
        self.client.force_authenticate(user=self.jefe)

        res_directo = self.client.post(
            reverse("equipo-agregar-miembro", args=[self.equipo.id]),
            {"codigo": self.miembro.codigo},
            format="json",
        )
        self.assertEqual(
            res_directo.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        res_cualquiera = self.client.post(
            reverse("equipo-agregar-miembro", args=[equipo_cualquiera.id]),
            {"codigo": self.miembro.codigo},
            format="json",
        )
        self.assertEqual(
            res_cualquiera.status_code,
            status.HTTP_201_CREATED,
            res_cualquiera.data,
        )

    def test_agregar_miembro_a_equipo_gtr(self):
        self.client.force_authenticate(user=self.gtr)

        res = self.client.post(
            reverse("equipo-agregar-miembro", args=[self.equipo_gtr.id]),
            {"codigo": self.miembro.codigo},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)

    def test_no_agregar_jefe_a_equipo_gtr(self):
        self.client.force_authenticate(user=self.gtr)

        res = self.client.post(
            reverse("equipo-agregar-miembro", args=[self.equipo_gtr.id]),
            {"codigo": self.jefe.codigo},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_no_agregar_usuario_no_colaborador(self):
        self.cliente.tipo_usuario = "ADMINISTRADOR"
        self.cliente.save(update_fields=["tipo_usuario"])
        UserNivel.objects.filter(usuario=self.cliente).delete()
        _asignar_rol(self.cliente, "GTR")

        self.client.force_authenticate(user=self.jefe)

        res = self.client.post(
            reverse("equipo-agregar-miembro", args=[self.equipo.id]),
            {"codigo": self.cliente.codigo},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_candidatos_solo_hijos_directos_y_sin_datos_personales(self):
        self.client.force_authenticate(user=self.jefe)

        res = self.client.get(
            reverse("equipo-candidatos", args=[self.equipo.id])
        )

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        ids = {candidato["id"] for candidato in res.data}
        self.assertIn(self.gtr.id, ids)
        self.assertNotIn(self.miembro.id, ids)
        self.assertNotIn(self.jefe.id, ids)
        for candidato in res.data:
            for campo in (
                "dni",
                "telefono",
                "cargo",
                "descripcion_cargo",
                "disponibilidad",
            ):
                self.assertNotIn(campo, candidato)
            self.assertIn("email", candidato)
            self.assertIn("nivel", candidato)

    def test_candidatos_requiere_lider_o_admin(self):
        self.client.force_authenticate(user=self.gtr)

        res = self.client.get(
            reverse("equipo-candidatos", args=[self.equipo.id])
        )

        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)


class JerarquiaDinamicaTestCase(TestCase):
    """La jerarquía se deriva de Nivel.superior, sin nombres editables."""

    @classmethod
    def setUpTestData(cls):
        cls.gerente = Nivel.objects.create(
            nombre="Gerente",
            puede_liderar=True,
        )
        cls.subgerente = Nivel.objects.create(
            nombre="SUBGERENTE",
            superior=cls.gerente,
            puede_liderar=True,
        )
        cls.jefe = Nivel.objects.create(
            nombre="Jefe",
            superior=cls.subgerente,
            puede_liderar=True,
        )
        cls.coordinador = Nivel.objects.create(
            nombre="Coordinador",
            superior=cls.jefe,
            puede_liderar=True,
        )
        cls.gtr = Nivel.objects.create(
            nombre="GTR",
            superior=cls.jefe,
            puede_liderar=True,
        )
        cls.miembro_nivel = Nivel.objects.create(
            nombre="miembro",
            superior=cls.gtr,
        )

    def _rol(self, nombre):
        return Nivel.objects.get(nombre__iexact=nombre)

    def test_cadena_aprobacion_gtr(self):
        from .jerarquia import cadena_aprobacion

        cadena = [r.nombre.upper() for r in cadena_aprobacion(self._rol("GTR"))]
        self.assertEqual(cadena, ["JEFE", "SUBGERENTE", "GERENTE"])

    def test_cadena_no_persiste_herencia(self):
        # La herencia se calcula; solo se almacena la relación directa.
        gtr = self._rol("GTR")
        self.assertEqual(gtr.superior.nombre.upper(), "JEFE")
        self.assertEqual(gtr.subordinados.count(), 1)
        self.assertEqual(gtr.subordinados.first().nombre.upper(), "MIEMBRO")

    def test_roles_al_mismo_nivel_heredan_misma_cadena(self):
        from .jerarquia import cadena_aprobacion

        jefe_chain = [r.nombre.upper() for r in cadena_aprobacion(self._rol("Jefe"))]
        coordinador_chain = [
            r.nombre.upper() for r in cadena_aprobacion(self._rol("Coordinador"))
        ]
        self.assertEqual(coordinador_chain, ["JEFE"] + jefe_chain)

    def test_rol_no_puede_ser_su_propio_superior(self):
        rol = self._rol("Jefe")
        rol.superior = rol
        with self.assertRaises(ValidationError):
            rol.full_clean()

    def test_no_se_permiten_ciclos(self):
        gerente = self._rol("Gerente")
        gerente.superior = self._rol("Jefe")
        with self.assertRaises(ValidationError):
            gerente.full_clean()

    def test_nivel_efectivo_y_liderazgo(self):
        from .jerarquia import nivel_efectivo, puede_ser_lider

        usuario = _crear_usuario("liderdin@empresa.com")
        _asignar_rol(usuario, "GTR")
        _asignar_rol(usuario, "Gerente")
        # El nivel de mayor rango (menor profundidad) es Gerente.
        self.assertEqual(nivel_efectivo(usuario).nombre.upper(), "GERENTE")
        self.assertTrue(puede_ser_lider(usuario))

        solicitante = _crear_usuario("clientedin@empresa.com")
        _asignar_rol(solicitante, "CLIENTE")
        self.assertFalse(puede_ser_lider(solicitante))

    def test_equipo_deriva_rol_equipo_del_lider(self):
        lider = _crear_usuario("liderrol@empresa.com")
        _asignar_rol(lider, "GTR")
        equipo = Equipo.objects.create(nombre="Equipo Dinamico", lider=lider)
        self.assertIsNotNone(equipo.nivel)
        self.assertEqual(equipo.nivel.nombre.upper(), "GTR")

    def test_aprobadores_de_equipo_desde_cadena(self):
        from .jerarquia import niveles_aprobador_de_equipo

        lider = _crear_usuario("lidercad@empresa.com")
        _asignar_rol(lider, "GTR")
        equipo = Equipo.objects.create(nombre="Equipo Cadena", lider=lider)
        nombres = {n.nombre.upper() for n in niveles_aprobador_de_equipo(equipo)}
        self.assertEqual(nombres, {"JEFE", "SUBGERENTE", "GERENTE"})

class DisponibilidadUsuarioTestCase(APITestCase):

    def setUp(self):
        self.usuario = _crear_usuario("disponibilidad@empresa.com")
        self.url = reverse("mi-disponibilidad")

    def _crear_equipo(self, nombre):
        return Equipo.objects.create(nombre=nombre, lider=self.usuario)

    def _crear_sublider(
        self,
        equipo,
        email,
        estado=EquipoMiembro.EstadoMiembro.ACTIVO,
        disponible=True,
    ):
        usuario = _crear_usuario(email)
        EquipoMiembro.objects.create(
            equipo=equipo,
            usuario=usuario,
            rol_en_equipo=EquipoMiembro.RolEnEquipo.SUB_LIDER,
            estado=estado,
        )
        if not disponible:
            DisponibilidadUsuario.objects.create(
                usuario=usuario,
                estado=DisponibilidadUsuario.Estado.INDISPONIBLE,
                motivo="Ausencia",
            )
        return usuario

    def _marcar_indisponible(self, motivo="Trámite"):
        return self.client.patch(
            self.url,
            {"estado": "INDISPONIBLE", "motivo": motivo},
            format="json",
        )

    def test_get_crea_disponibilidad_disponible(self):
        self.client.force_authenticate(user=self.usuario)
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["estado"], "DISPONIBLE")
        self.assertTrue(
            DisponibilidadUsuario.objects.filter(usuario=self.usuario).exists()
        )

    def test_indisponible_exige_motivo(self):
        self.client.force_authenticate(user=self.usuario)
        res = self.client.patch(
            self.url,
            {"estado": "INDISPONIBLE"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("motivo", res.data)

    def test_cambia_indisponible_y_vuelve_a_disponible(self):
        self.client.force_authenticate(user=self.usuario)
        res = self.client.patch(
            self.url,
            {
                "estado": "INDISPONIBLE",
                "fecha_inicio": "2026-10-21",
                "fecha_fin": "2026-10-25",
                "motivo": "Vacaciones",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        disponibilidad = DisponibilidadUsuario.objects.get(usuario=self.usuario)
        self.assertEqual(disponibilidad.estado, "INDISPONIBLE")
        self.assertEqual(disponibilidad.motivo, "Vacaciones")
        self.assertEqual(disponibilidad.actualizado_por, self.usuario)

        res = self.client.patch(
            self.url,
            {"estado": "DISPONIBLE"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        disponibilidad.refresh_from_db()
        self.assertEqual(disponibilidad.estado, "DISPONIBLE")
        self.assertEqual(disponibilidad.motivo, "")
        self.assertIsNone(disponibilidad.fecha_inicio)
        self.assertIsNone(disponibilidad.fecha_fin)

    def test_rechaza_fechas_invertidas(self):
        self.client.force_authenticate(user=self.usuario)
        res = self.client.patch(
            self.url,
            {
                "estado": "INDISPONIBLE",
                "fecha_inicio": "2026-10-25",
                "fecha_fin": "2026-10-21",
                "motivo": "Licencia",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("fecha_fin", res.data)

    def test_requiere_autenticacion(self):
        res = self.client.get(self.url)
        self.assertIn(
            res.status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )

    def _crear_tarea_con_subtarea(self, estado):
        from tasks.models import Subtarea, Tarea

        campana = Campana.objects.create(
            nombre=f"Entidad Disp {estado}", codigo=f"CAMP_DISP_{estado}"
        )
        subcampana = SubCampana.objects.create(
            campana=campana,
            nombre=f"Sub Disp {estado}",
            codigo=f"SUB_DISP_{estado}",
        )
        equipo = Equipo.objects.create(
            nombre=f"Equipo Disp {estado}", lider=self.usuario
        )
        tarea = Tarea.objects.create(
            asunto=f"Pendiente {estado}",
            descripcion="d",
            subcampana=subcampana,
            equipo=equipo,
            estado=Tarea.Estado.EN_DESARROLLO,
        )
        extra = {"motivo_standby": "Pausa"} if estado == "STAND_BY" else {}
        subtarea = Subtarea.objects.create(
            tarea=tarea,
            descripcion=f"Pendiente {estado}",
            peso=1,
            estado=estado,
            **extra,
        )
        subtarea.asignados.set([self.usuario])
        return subtarea

    def test_bloquea_indisponible_si_tiene_subtareas_pendientes(self):
        from tasks.models import Subtarea

        for estado in (
            Subtarea.Estado.EN_ESPERA,
            Subtarea.Estado.EN_DESARROLLO,
            Subtarea.Estado.STAND_BY,
        ):
            with self.subTest(estado=estado):
                self._crear_tarea_con_subtarea(estado)

        self.client.force_authenticate(user=self.usuario)
        res = self.client.patch(
            self.url,
            {"estado": "INDISPONIBLE", "motivo": "Trámite"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.data)
        self.assertIn("detail", res.data)
        self.assertEqual(len(res.data["subtareas_pendientes"]), 3)
        self.assertEqual(
            DisponibilidadUsuario.objects.get(usuario=self.usuario).estado,
            DisponibilidadUsuario.Estado.DISPONIBLE,
        )

    def test_get_incluye_subtareas_pendientes(self):
        from tasks.models import Subtarea

        self._crear_tarea_con_subtarea(Subtarea.Estado.EN_ESPERA)
        self.client.force_authenticate(user=self.usuario)
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data["subtareas_pendientes"]), 1)
        self.assertEqual(
            res.data["subtareas_pendientes"][0]["tarea_asunto"],
            "Pendiente EN_ESPERA",
        )

    def test_permite_indisponible_sin_subtareas_pendientes(self):
        from tasks.models import Subtarea

        subtarea = self._crear_tarea_con_subtarea(Subtarea.Estado.SOLUCIONADO)
        self.assertEqual(subtarea.estado, Subtarea.Estado.SOLUCIONADO)
        self._crear_sublider(
            subtarea.tarea.equipo,
            "sublider-permite@empresa.com",
        )

        self.client.force_authenticate(user=self.usuario)
        res = self._marcar_indisponible()
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data["estado"], "INDISPONIBLE")
        self.assertEqual(res.data["subtareas_pendientes"], [])

    def test_get_incluye_equipos_sin_sublider(self):
        equipo = self._crear_equipo("Equipo Sin Sub Get")

        self.client.force_authenticate(user=self.usuario)
        res = self.client.get(self.url)

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(
            res.data["equipos_sin_sublider"],
            [{"id": equipo.id, "nombre": equipo.nombre}],
        )

    def test_lider_sin_sublider_no_puede_marcarse_indisponible(self):
        equipo = self._crear_equipo("Equipo Sin Sub Bloqueo")

        self.client.force_authenticate(user=self.usuario)
        res = self._marcar_indisponible()

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("sub-líder", res.data["detail"])
        self.assertEqual(
            res.data["equipos_sin_sublider"],
            [{"id": equipo.id, "nombre": equipo.nombre}],
        )
        self.assertEqual(
            DisponibilidadUsuario.objects.get(usuario=self.usuario).estado,
            DisponibilidadUsuario.Estado.DISPONIBLE,
        )

    def test_lider_con_sublider_disponible_puede_marcarse_indisponible(self):
        equipo = self._crear_equipo("Equipo Con Sub")
        self._crear_sublider(equipo, "sublider-ok@empresa.com")

        self.client.force_authenticate(user=self.usuario)
        res = self._marcar_indisponible()

        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data["estado"], "INDISPONIBLE")
        self.assertEqual(res.data["equipos_sin_sublider"], [])

    def test_sublider_inactivo_o_indisponible_no_cuenta(self):
        self.client.force_authenticate(user=self.usuario)

        for indice, (estado, disponible) in enumerate(
            (
                (EquipoMiembro.EstadoMiembro.INACTIVO, True),
                (EquipoMiembro.EstadoMiembro.ACTIVO, False),
            )
        ):
            equipo = self._crear_equipo(f"Equipo Sub No Cuenta {indice}")
            self._crear_sublider(
                equipo,
                f"sublider-nocuenta-{indice}@empresa.com",
                estado=estado,
                disponible=disponible,
            )

            with self.subTest(estado=estado, disponible=disponible):
                res = self._marcar_indisponible()

                self.assertEqual(
                    res.status_code,
                    status.HTTP_400_BAD_REQUEST,
                    res.data,
                )
                self.assertIn(
                    {"id": equipo.id, "nombre": equipo.nombre},
                    res.data["equipos_sin_sublider"],
                )

    def test_exige_sublider_en_cada_equipo_liderado(self):
        equipo_ok = self._crear_equipo("Equipo A Con Sub")
        equipo_falta = self._crear_equipo("Equipo B Sin Sub")
        self._crear_sublider(equipo_ok, "sublider-a@empresa.com")

        self.client.force_authenticate(user=self.usuario)
        res = self._marcar_indisponible()

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            res.data["equipos_sin_sublider"],
            [{"id": equipo_falta.id, "nombre": equipo_falta.nombre}],
        )

    def test_equipo_inactivo_no_exige_sublider(self):
        Equipo.objects.create(
            nombre="Equipo Inactivo",
            lider=self.usuario,
            activo=False,
        )

        self.client.force_authenticate(user=self.usuario)
        res = self._marcar_indisponible()

        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

    def test_no_puede_revocar_ultimo_sublider_si_lider_indisponible(self):
        equipo = self._crear_equipo("Equipo Revocar Sub")
        sublider = self._crear_sublider(equipo, "sublider-revocar@empresa.com")

        self.client.force_authenticate(user=self.usuario)
        res = self._marcar_indisponible()
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

        res = self.client.post(
            reverse("equipo-gestionar-rol", args=[equipo.id, sublider.id]),
            {"rol_en_equipo": "MIEMBRO"},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(
            EquipoMiembro.objects.filter(
                equipo=equipo,
                usuario=sublider,
                rol_en_equipo=EquipoMiembro.RolEnEquipo.SUB_LIDER,
            ).exists()
        )

    def test_puede_revocar_sublider_si_hay_otro_disponible(self):
        equipo = self._crear_equipo("Equipo Revocar Con Respaldo")
        sublider = self._crear_sublider(equipo, "sublider-1@empresa.com")
        self._crear_sublider(equipo, "sublider-2@empresa.com")

        self.client.force_authenticate(user=self.usuario)
        res = self._marcar_indisponible()
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

        res = self.client.post(
            reverse("equipo-gestionar-rol", args=[equipo.id, sublider.id]),
            {"rol_en_equipo": "MIEMBRO"},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

    def test_ultimo_sublider_no_puede_marcarse_indisponible(self):
        equipo = self._crear_equipo("Equipo Ultimo Sub")
        sublider = self._crear_sublider(equipo, "sublider-ultimo@empresa.com")

        self.client.force_authenticate(user=self.usuario)
        res = self._marcar_indisponible()
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

        self.client.force_authenticate(user=sublider)
        res = self.client.get(self.url)
        self.assertEqual(
            res.data["equipos_sin_cobertura"],
            [{"id": equipo.id, "nombre": equipo.nombre}],
        )

        res = self._marcar_indisponible()

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            res.data["equipos_sin_cobertura"],
            [{"id": equipo.id, "nombre": equipo.nombre}],
        )
        self.assertEqual(
            DisponibilidadUsuario.objects.get(usuario=sublider).estado,
            DisponibilidadUsuario.Estado.DISPONIBLE,
        )


class DisponibilidadAsignacionTestCase(TestCase):

    def test_excluye_usuarios_indisponibles(self):
        lider = _crear_usuario("liderdisp@empresa.com")
        disponible = _crear_usuario("disponible@empresa.com")
        ausente = _crear_usuario("ausente@empresa.com")

        equipo = Equipo.objects.create(nombre="Equipo Asig", lider=lider)
        EquipoMiembro.objects.create(equipo=equipo, usuario=disponible)
        EquipoMiembro.objects.create(equipo=equipo, usuario=ausente)

        DisponibilidadUsuario.objects.create(
            usuario=ausente,
            estado=DisponibilidadUsuario.Estado.INDISPONIBLE,
            motivo="Vacaciones",
        )

        ids = set(
            excluir_no_disponibles(
                EquipoMiembro.objects.filter(equipo=equipo),
                prefix="usuario",
            ).values_list("usuario_id", flat=True)
        )

        self.assertIn(disponible.id, ids)
        self.assertNotIn(ausente.id, ids)


class LogoutBlacklistTestCase(APITestCase):
    """El logout debe invalidar el refresh token."""

    def test_logout_invalida_refresh(self):
        from rest_framework_simplejwt.tokens import RefreshToken

        usuario = _crear_usuario("logout@empresa.com")
        refresh = str(RefreshToken.for_user(usuario))

        self.client.force_authenticate(user=usuario)
        respuesta = self.client.post(
            reverse("logout"),
            {"refresh": refresh},
            format="json",
        )
        self.assertEqual(respuesta.status_code, status.HTTP_205_RESET_CONTENT)

        self.client.force_authenticate(user=None)
        respuesta = self.client.post(
            reverse("token-refresh"),
            {"refresh": refresh},
            format="json",
        )
        self.assertEqual(respuesta.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_rechaza_refresh_de_otro_usuario(self):
        from rest_framework_simplejwt.tokens import RefreshToken

        usuario = _crear_usuario("logout-a@empresa.com")
        otro = _crear_usuario("logout-b@empresa.com")
        refresh_ajeno = str(RefreshToken.for_user(otro))

        self.client.force_authenticate(user=usuario)
        respuesta = self.client.post(
            reverse("logout"),
            {"refresh": refresh_ajeno},
            format="json",
        )
        self.assertEqual(respuesta.status_code, status.HTTP_400_BAD_REQUEST)

    def test_logout_es_idempotente(self):
        from rest_framework_simplejwt.tokens import RefreshToken

        usuario = _crear_usuario("logout-idempotente@empresa.com")
        refresh = str(RefreshToken.for_user(usuario))

        self.client.force_authenticate(user=usuario)
        primera = self.client.post(
            reverse("logout"),
            {"refresh": refresh},
            format="json",
        )
        segunda = self.client.post(
            reverse("logout"),
            {"refresh": refresh},
            format="json",
        )

        self.assertEqual(primera.status_code, status.HTTP_205_RESET_CONTENT)
        self.assertEqual(segunda.status_code, status.HTTP_205_RESET_CONTENT)


class NivelCreacionJerarquiaTestCase(APITestCase):
    """Los niveles nuevos se crean siempre sobre el nivel de mayor número."""

    def setUp(self):
        self.admin = _crear_usuario("admin-niveles@empresa.com")
        self.admin.tipo_usuario = "ADMINISTRADOR"
        self.admin.save(update_fields=["tipo_usuario"])

        self.nivel_a = Nivel.objects.create(nombre="A", puede_liderar=True)
        self.nivel_b = Nivel.objects.create(
            nombre="B",
            superior=self.nivel_a,
            puede_liderar=True,
        )

        from .jerarquia import renumerar_niveles

        renumerar_niveles()
        self.client.force_authenticate(user=self.admin)

    def test_nuevo_nivel_queda_sobre_el_tope(self):
        from .jerarquia import niveles_ordenados

        res = self.client.post(
            reverse("nivel-list"),
            {"descripcion": "Nuevo tope"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)

        nuevo = Nivel.objects.get(pk=res.data["id"])
        self.nivel_a.refresh_from_db()

        ordenados = niveles_ordenados()
        self.assertEqual(ordenados[0].pk, nuevo.pk)
        self.assertIsNone(nuevo.superior_id)
        self.assertEqual(self.nivel_a.superior_id, nuevo.pk)
        self.assertEqual(nuevo.nombre, f"NIVEL {len(ordenados)}")

    def test_nivel_minimo_no_puede_liderar_ni_aprobar_como_superior(self):
        hoja = Nivel.objects.create(
            nombre="Hoja",
            superior=self.nivel_b,
            puede_liderar=False,
        )

        for campo in ("puede_liderar", "puede_aprobar_superior"):
            res = self.client.patch(
                reverse("nivel-detail", args=[hoja.pk]),
                {campo: True},
                format="json",
            )
            self.assertEqual(
                res.status_code, status.HTTP_400_BAD_REQUEST, res.data
            )
            self.assertIn(campo, res.data)

    def test_nuevo_nivel_puede_aprobar_como_superior(self):
        res = self.client.post(
            reverse("nivel-list"),
            {"descripcion": "Con permiso", "puede_aprobar_superior": True},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertTrue(res.data["puede_aprobar_superior"])
        self.assertTrue(res.data["tiene_subordinados"])


class NivelEliminacionTestCase(APITestCase):
    """Eliminación de niveles con reasignación y vista previa."""

    def setUp(self):
        from .jerarquia import renumerar_niveles

        self.admin = _crear_usuario("admin-elimina-nivel@empresa.com")
        self.admin.tipo_usuario = "ADMINISTRADOR"
        self.admin.save(update_fields=["tipo_usuario"])

        self.nivel6 = Nivel.objects.create(nombre="tmp6")
        self.nivel5 = Nivel.objects.create(nombre="tmp5", superior=self.nivel6)
        self.nivel4 = Nivel.objects.create(nombre="tmp4", superior=self.nivel5)
        self.nivel3 = Nivel.objects.create(nombre="tmp3", superior=self.nivel4)
        self.nivel2 = Nivel.objects.create(nombre="tmp2", superior=self.nivel3)
        self.nivel1 = Nivel.objects.create(nombre="tmp1", superior=self.nivel2)

        renumerar_niveles()
        self.client.force_authenticate(user=self.admin)

    def test_previsualiza_reasignacion_y_renumeracion(self):
        total = Nivel.objects.filter(es_sistema=False).count()

        res = self.client.get(
            reverse("nivel-previsualizar-eliminacion", args=[self.nivel5.pk])
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertTrue(res.data["puede_eliminar"])

        afectados = {item["id"]: item for item in res.data["niveles_afectados"]}
        self.assertIn(self.nivel6.pk, afectados)
        self.assertIn(self.nivel4.pk, afectados)

        self.assertEqual(
            afectados[self.nivel6.pk]["nombre_nuevo"], f"NIVEL {total - 1}"
        )
        self.assertEqual(
            afectados[self.nivel4.pk]["superior_nuevo"], self.nivel6.pk
        )

    def test_elimina_nivel_intermedio_y_renumera(self):
        preview = self.client.get(
            reverse("nivel-previsualizar-eliminacion", args=[self.nivel5.pk])
        )
        self.assertEqual(preview.status_code, status.HTTP_200_OK, preview.data)
        esperados = {
            item["id"]: item for item in preview.data["niveles_finales"]
        }

        res = self.client.delete(
            reverse("nivel-detail", args=[self.nivel5.pk])
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

        self.assertFalse(Nivel.objects.filter(pk=self.nivel5.pk).exists())
        self.nivel6.refresh_from_db()
        self.nivel4.refresh_from_db()
        self.nivel3.refresh_from_db()

        self.assertEqual(self.nivel6.nombre, esperados[self.nivel6.pk]["nombre_nuevo"])
        self.assertIsNone(self.nivel6.superior_id)
        self.assertEqual(self.nivel4.superior_id, self.nivel6.pk)
        self.assertEqual(self.nivel4.nombre, esperados[self.nivel4.pk]["nombre_nuevo"])
        self.assertEqual(self.nivel3.nombre, esperados[self.nivel3.pk]["nombre_nuevo"])

    def test_no_elimina_si_hay_usuarios(self):
        usuario = _crear_usuario("con-nivel@empresa.com")
        UserNivel.objects.create(usuario=usuario, nivel=self.nivel5)

        preview = self.client.get(
            reverse("nivel-previsualizar-eliminacion", args=[self.nivel5.pk])
        )
        self.assertEqual(preview.status_code, status.HTTP_200_OK, preview.data)
        self.assertFalse(preview.data["puede_eliminar"])
        self.assertEqual(preview.data["usuarios_count"], 1)

        res = self.client.delete(
            reverse("nivel-detail", args=[self.nivel5.pk])
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(Nivel.objects.filter(pk=self.nivel5.pk).exists())

class NivelUsuariosActivosTestCase(APITestCase):

    def setUp(self):
        self.admin = _crear_usuario("admin-nivel-activos@empresa.com")
        self.admin.tipo_usuario = "ADMINISTRADOR"
        self.admin.save(update_fields=["tipo_usuario"])
        self.nivel = Nivel.objects.create(nombre="Nivel Activos", activo=True)
        self.activo = _crear_usuario("activo-nivel@empresa.com")
        self.inactivo = _crear_usuario("inactivo-nivel@empresa.com")
        self.inactivo.is_active = False
        self.inactivo.save(update_fields=["is_active"])
        UserNivel.objects.create(usuario=self.activo, nivel=self.nivel)
        UserNivel.objects.create(usuario=self.inactivo, nivel=self.nivel)
        self.client.force_authenticate(user=self.admin)

    def test_usuarios_count_solo_cuenta_activos(self):
        res = self.client.get(
            reverse("nivel-detail", args=[self.nivel.pk])
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data["usuarios_count"], 1)

    def test_previsualizacion_ignora_usuarios_inactivos(self):
        self.activo.is_active = False
        self.activo.save(update_fields=["is_active"])

        res = self.client.get(
            reverse(
                "nivel-previsualizar-eliminacion", args=[self.nivel.pk]
            )
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertTrue(res.data["puede_eliminar"])
        self.assertEqual(res.data["usuarios_count"], 0)

class EliminarUsuarioLogicoTestCase(APITestCase):

    def setUp(self):
        self.admin = _crear_usuario("admin-elimina-usuario@empresa.com")
        _asignar_rol(self.admin, "Administrador")
        self.usuario = _crear_usuario("usuario-eliminar@empresa.com")
        _asignar_rol(self.usuario, "MIEMBRO")
        self.client.force_authenticate(user=self.admin)

    def test_eliminar_inactiva_sin_borrar_registro(self):
        res = self.client.patch(
            reverse("user-detail", args=[self.usuario.id]),
            {"is_active": False},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.usuario.refresh_from_db()
        self.assertFalse(self.usuario.is_active)
        self.assertTrue(User.objects.filter(pk=self.usuario.pk).exists())

        listado = self.client.get(reverse("user-list"))
        ids = {u["id"] for u in listado.data}
        self.assertNotIn(self.usuario.id, ids)

    def test_respeta_bloqueo_por_equipo(self):
        Equipo.objects.create(
            nombre="Equipo Bloqueo Baja", lider=self.usuario
        )
        res = self.client.patch(
            reverse("user-detail", args=[self.usuario.id]),
            {"is_active": False},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.data)
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.is_active)
