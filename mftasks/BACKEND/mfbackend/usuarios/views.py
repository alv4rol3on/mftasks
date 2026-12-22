import logging

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework.viewsets import ModelViewSet
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework.generics import RetrieveUpdateAPIView

from .azure import AzureTokenValidationError, AzureTokenValidator
from .disponibilidad import (
    equipos_donde_es_ultimo_sublider_disponible,
    equipos_liderados_sin_sublider,
    esta_disponible,
    excluir_no_disponibles,
    serializar_equipos,
    serializar_subtareas_pendientes,
    sublideres_disponibles_de_equipo,
    subtareas_pendientes_usuario,
)

from .models import (
    DisponibilidadUsuario,
    Equipo,
    EquipoMiembro,
    Nivel,
    PreferenciaNotificacion,
    User,
)
from .jerarquia import (
    eliminar_nivel,
    nivel_efectivo,
    nivel_tope,
    niveles_integrantes_requeridos,
    previsualizar_eliminacion_nivel,
    puede_ser_lider,
    renumerar_niveles,
)
from .permissions import (
    EsAdministrador,
    IsAuthenticatedActivo,
    es_administrador,
    puede_gestionar_miembros,
)
from .serializers import (
    DisponibilidadUsuarioSerializer,
    EquipoDetailSerializer,
    NivelSerializer,
    PreferenciaNotificacionSerializer,
    UsuarioCandidatoSerializer,
    UserCreateSerializer,
    UserMeSerializer,
    UserSerializer,
    EquipoCreateSerializer
)

logger = logging.getLogger(__name__)


class MicrosoftLoginView(APIView):

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):

        access_token = (
            request.data.get("id_token")
            or request.data.get("access_token")
        )

        if not access_token:
            return Response(
                {"detail": "El token de acceso es obligatorio."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            claims = AzureTokenValidator.validar(access_token)
        except AzureTokenValidationError as e:
            logger.warning("Login SSO rechazado: %s", e)
            return Response(
                {"detail": str(e)},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        email = claims.get("email")
        azure_id = claims.get("azure_id")

        usuario = None

        if azure_id:
            try:
                usuario = User.objects.get(azure_id=azure_id)
            except User.DoesNotExist:
                usuario = None

        if usuario is None and email:
            try:
                usuario = User.objects.get(email__iexact=email)
            except User.DoesNotExist:
                usuario = None

        if usuario is None:
            logger.warning(
                "Login SSO: usuario no registrado (%s)", email
            )
            return Response(
                {
                    "detail": (
                        "Acceso denegado: tu cuenta no está registrada "
                        "en el sistema."
                    )
                },
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if not usuario.is_active:
            logger.warning(
                "Login SSO: usuario inactivo (%s)", usuario.email
            )
            return Response(
                {"detail": "Acceso denegado: usuario inactivo."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Proteger la vinculación de la cuenta Microsoft.
        if usuario.azure_id and usuario.azure_id != azure_id:
            logger.warning(
                "Login SSO rechazado: el usuario %s ya tiene otro azure_id vinculado.",
                usuario.email,
            )
            return Response(
                {
                    "detail": (
                        "Tu cuenta ya está vinculada a otra cuenta de Microsoft. "
                        "Contacta con el administrador."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        # Vinculación inicial: solo si todavía no tiene azure_id.
        if not usuario.azure_id:
            usuario.azure_id = azure_id

        usuario.last_login = timezone.now()
        usuario.save(update_fields=["azure_id", "last_login"])

        refresh = RefreshToken.for_user(usuario)

        return Response(
            {
                "access": str(refresh.access_token),
                "refresh": str(refresh),
                "user": UserMeSerializer(usuario).data,
            },
            status=status.HTTP_200_OK,
        )


class LogoutView(APIView):
    """Invalida el refresh token (blacklist) al cerrar sesión."""

    permission_classes = [IsAuthenticatedActivo]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "refresh"

    def post(self, request):
        refresh = request.data.get("refresh")

        if not refresh:
            return Response(
                {"detail": "El token de refresco es obligatorio."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            token = RefreshToken(refresh)
        except TokenError:
            # Logout idempotente: un token expirado o ya invalidado no impide
            # cerrar la sesión del cliente.
            return Response(status=status.HTTP_205_RESET_CONTENT)

        if str(token.payload.get("user_id")) != str(request.user.id):
            return Response(
                {"detail": "El token no pertenece al usuario autenticado."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            token.blacklist()
        except Exception:
            # No bloqueamos el cierre de sesión del cliente por un fallo
            # interno al invalidar el token.
            logger.exception("No se pudo invalidar el refresh token en logout.")

        return Response(status=status.HTTP_205_RESET_CONTENT)


class MeView(APIView):

    permission_classes = [IsAuthenticatedActivo]

    def get(self, request):

        return Response(
            UserMeSerializer(request.user).data,
            status=status.HTTP_200_OK,
        )


class PreferenciaNotificacionView(APIView):
    """Preferencias de correo del usuario autenticado (solo las propias)."""

    permission_classes = [IsAuthenticatedActivo]

    def _obtener_preferencias(self, user):
        preferencias, _ = PreferenciaNotificacion.objects.get_or_create(
            usuario=user
        )
        return preferencias

    def get(self, request):
        preferencias = self._obtener_preferencias(request.user)
        return Response(
            PreferenciaNotificacionSerializer(preferencias).data,
            status=status.HTTP_200_OK,
        )

    def patch(self, request):
        preferencias = self._obtener_preferencias(request.user)
        serializer = PreferenciaNotificacionSerializer(
            preferencias,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)


class MiDisponibilidadView(RetrieveUpdateAPIView):
    serializer_class = DisponibilidadUsuarioSerializer
    permission_classes = (IsAuthenticatedActivo,)

    def get_object(self):
        disponibilidad, _ = DisponibilidadUsuario.objects.get_or_create(
            usuario=self.request.user
        )
        return disponibilidad

    def perform_update(self, serializer):
        serializer.save(actualizado_por=self.request.user)

    def _datos_disponibilidad(self, request, data):
        data = dict(data)
        data["subtareas_pendientes"] = serializar_subtareas_pendientes(
            subtareas_pendientes_usuario(request.user)
        )
        data["equipos_sin_sublider"] = serializar_equipos(
            equipos_liderados_sin_sublider(request.user)
        )
        data["equipos_sin_cobertura"] = serializar_equipos(
            equipos_donde_es_ultimo_sublider_disponible(request.user)
        )
        return data

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance)
        return Response(
            self._datos_disponibilidad(request, serializer.data)
        )

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        serializer = self.get_serializer(
            instance, data=request.data, partial=partial
        )
        serializer.is_valid(raise_exception=True)

        nuevo_estado = serializer.validated_data.get("estado", instance.estado)
        transicion_indisponible = (
            nuevo_estado == DisponibilidadUsuario.Estado.INDISPONIBLE
            and instance.estado != DisponibilidadUsuario.Estado.INDISPONIBLE
        )

        if transicion_indisponible:
            pendientes = list(subtareas_pendientes_usuario(request.user))
            equipos_sin_sublider = equipos_liderados_sin_sublider(
                request.user
            )
            equipos_sin_cobertura = (
                equipos_donde_es_ultimo_sublider_disponible(request.user)
            )

            if pendientes or equipos_sin_sublider or equipos_sin_cobertura:
                motivos = []

                if pendientes:
                    motivos.append(
                        "Tienes subtareas pendientes; coordina con tu líder "
                        "para reasignarlas."
                    )

                if equipos_sin_sublider:
                    nombres = ", ".join(
                        equipo.nombre for equipo in equipos_sin_sublider
                    )
                    motivos.append(
                        "Debes asignar un sub-líder activo y disponible en: "
                        f"{nombres}."
                    )

                if equipos_sin_cobertura:
                    nombres = ", ".join(
                        equipo.nombre for equipo in equipos_sin_cobertura
                    )
                    motivos.append(
                        "Eres el último sub-líder disponible de: "
                        f"{nombres}; primero asigna otro sub-líder."
                    )

                return Response(
                    {
                        "detail": (
                            "No puedes marcarte como indisponible. "
                            + " ".join(motivos)
                        ),
                        "subtareas_pendientes": (
                            serializar_subtareas_pendientes(pendientes)
                        ),
                        "equipos_sin_sublider": serializar_equipos(
                            equipos_sin_sublider
                        ),
                        "equipos_sin_cobertura": serializar_equipos(
                            equipos_sin_cobertura
                        ),
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        self.perform_update(serializer)

        return Response(
            self._datos_disponibilidad(request, serializer.data)
        )


class UserViewSet(ModelViewSet):

    queryset = User.objects.all()

    serializer_class = UserSerializer

    permission_classes = [IsAuthenticatedActivo, EsAdministrador]

    def get_queryset(self):
        from django.db.models import Exists, OuterRef
        from tasks.models import Subtarea, Tarea

        base = User.objects.filter(is_active=True)

        if self.action in ("list", "retrieve"):
            pendientes = Subtarea.objects.filter(
                asignados=OuterRef("pk"),
                activo=True,
            ).exclude(estado=Subtarea.Estado.SOLUCIONADO)
            proceso = Tarea.objects.filter(
                solicitante=OuterRef("pk"),
                activo=True,
            ).exclude(
                estado__in=[
                    Tarea.Estado.EN_REVISION_FINAL,
                    Tarea.Estado.SOLUCIONADO,
                    Tarea.Estado.RECHAZADO,
                ],
            )
            miembro = EquipoMiembro.objects.filter(usuario=OuterRef("pk"))
            lidera = Equipo.objects.filter(lider=OuterRef("pk"))
            base = base.annotate(
                _tiene_pendientes=Exists(pendientes),
                _tiene_solicitudes_proceso=Exists(proceso),
                _es_miembro=Exists(miembro),
                _es_lider=Exists(lidera),
            )

        return base

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return UserCreateSerializer
        return UserSerializer

    def get_object(self):
        obj = super().get_object()
        # Bloquear modificación de administradores
        if self.action in ("update", "partial_update", "destroy"):
            if es_administrador(obj):
                # permitir ver pero no modificar administradores
                from rest_framework.exceptions import PermissionDenied
                raise PermissionDenied("No se puede modificar usuarios administradores.")
        return obj

    from django.db import transaction

    @transaction.atomic
    def perform_update(self, serializer):
        serializer.save()


class NivelViewSet(ModelViewSet):

    queryset = Nivel.objects.filter(
        es_sistema=False,
        activo=True,
    ).select_related("superior")

    serializer_class = NivelSerializer

    permission_classes = [IsAuthenticatedActivo]

    def get_permissions(self):

        permisos = super().get_permissions()

        if self.action in (
            "create",
            "update",
            "partial_update",
            "destroy",
            "previsualizar_eliminacion",
        ):
            permisos += [EsAdministrador()]

        return permisos

    def perform_create(self, serializer):
        # El nuevo nivel se inserta por encima del nivel de mayor número:
        # queda como su superior y hereda el lugar de la raíz.
        with transaction.atomic():
            tope = nivel_tope()
            nivel = serializer.save(superior=tope.superior if tope else None)
            if tope is not None:
                tope.superior = nivel
                tope.save(update_fields=["superior"])
            renumerar_niveles()
        nivel.refresh_from_db()
        serializer.instance = nivel

    def perform_update(self, serializer):
        # El orden jerárquico no se modifica desde la API.
        nivel = serializer.save()
        renumerar_niveles()
        nivel.refresh_from_db()
        serializer.instance = nivel

    def update(self, request, *args, **kwargs):
        # No se puede inactivar un nivel que aún tiene usuarios asignados.
        if request.data.get("activo") is False:
            nivel = self.get_object()
            cantidad = nivel.usuarios.filter(usuario__is_active=True).count()
            if cantidad:
                return Response(
                    {"detail": f"Hay {cantidad} usuario(s) con este nivel."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        return super().update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        kwargs["partial"] = True
        return self.update(request, *args, **kwargs)

    @action(
        detail=True,
        methods=["get"],
        url_path="previsualizar-eliminacion",
    )
    def previsualizar_eliminacion(self, request, pk=None):
        nivel = self.get_object()
        return Response(previsualizar_eliminacion_nivel(nivel))

    def destroy(self, request, *args, **kwargs):
        from django.db.models import ProtectedError

        nivel = self.get_object()
        try:
            resultado = eliminar_nivel(nivel)
        except ValueError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except ProtectedError:
            return Response(
                {
                    "detail": (
                        "El nivel está en uso (como superior, en equipos o como "
                        "aprobador). Desactívelo o reasigne sus dependencias."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(resultado, status=status.HTTP_200_OK)


class EquipoViewSet(ModelViewSet):

    queryset = Equipo.objects.all()

    serializer_class = EquipoDetailSerializer

    permission_classes = [IsAuthenticatedActivo]

    def get_permissions(self):

        permisos = super().get_permissions()

        if self.action in (
            "create",
            "update",
            "partial_update",
            "destroy",
            "cambiar_lider",
        ):
            # Solo el Administrador crea/gestiona equipos.
            permisos += [EsAdministrador()]

        return permisos

    def get_queryset(self):
        user = self.request.user
        if not user or not user.is_authenticated:
            return Equipo.objects.none()

        base = (
            Equipo.objects
            .select_related("lider", "nivel")
            .prefetch_related("miembros__usuario")
        )

        # Filtro opcional: equipos cuyo líder tenga permiso a la subcampaña.
        subcampana_id = (
            self.request.query_params.get("subcampana")
            or self.request.query_params.get("subcampana_id")
        )
        if subcampana_id:
            base = self._filtrar_por_permiso_lider(base, subcampana_id)

        # Un solicitante no puede elegir sus propios equipos como destino.
        excluir_propios = self.request.query_params.get("excluir_propios") in (
            "1",
            "true",
            "yes",
        )
        if excluir_propios and not es_administrador(user):
            propios_ids = set(
                Equipo.objects.filter(lider=user).values_list("id", flat=True)
            )
            propios_ids |= set(
                EquipoMiembro.objects.filter(
                    usuario=user,
                    estado=EquipoMiembro.EstadoMiembro.ACTIVO,
                ).values_list("equipo_id", flat=True)
            )
            base = base.exclude(id__in=propios_ids)

        # El listado solo muestra equipos activos; los inactivos/eliminados
        # quedan únicamente accesibles desde la base de datos o el Django admin.
        if self.action == "list":
            return base.filter(activo=True)
        if es_administrador(user):
            return base
        return base.filter(activo=True)

    @staticmethod
    def _filtrar_por_permiso_lider(queryset, subcampana_id):
        """Limita los equipos a aquellos cuyo líder tenga permiso a la subcampaña."""
        from entidades.models import PermisoCampana
        from .models import TipoUsuario

        ids_lideres = set(
            PermisoCampana.objects.filter(
                subcampana_id=subcampana_id,
                subcampana__activo=True,
                subcampana__eliminado=False,
                subcampana__campana__activo=True,
                subcampana__campana__eliminado=False,
                subcampana__campana__entidad__activo=True,
                subcampana__campana__entidad__eliminado=False,
            ).values_list("usuario_id", flat=True)
        )
        # Los administradores tienen bypass de permisos.
        ids_lideres |= set(
            User.objects.filter(
                tipo_usuario=TipoUsuario.ADMINISTRADOR
            ).values_list("id", flat=True)
        )
        return queryset.filter(lider_id__in=ids_lideres)

    def get_serializer_class(self):
        if self.action == "create":
            return EquipoCreateSerializer

        return EquipoDetailSerializer

    def destroy(self, request, *args, **kwargs):
        from tasks.models import Tarea

        equipo = self.get_object()
        estados_abiertos = [
            *Tarea.ESTADOS_EN_ESPERA,
            Tarea.Estado.APROBADO,
            Tarea.Estado.EN_DESARROLLO,
            Tarea.Estado.STAND_BY,
            Tarea.Estado.REAPERTURA_PENDIENTE,
        ]

        if equipo.tareas.filter(
            estado__in=estados_abiertos,
            activo=True,
        ).exists():
            return Response(
                {
                    "detail": (
                        "No se puede eliminar el equipo porque tiene "
                        "solicitudes abiertas. Finaliza o cancela esas "
                        "solicitudes primero."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        equipo.activo = False
        equipo.save(update_fields=["activo"])

        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"], url_path="cambiar-lider")
    def cambiar_lider(self, request, pk=None):
        """Cambia el líder del equipo por otro usuario con el mismo nivel."""
        equipo = self.get_object()

        if not es_administrador(request.user):
            return Response(
                {"detail": "Solo un administrador puede cambiar el líder."},
                status=status.HTTP_403_FORBIDDEN,
            )

        codigo = (request.data.get("codigo") or "").strip()
        usuario_id = request.data.get("usuario_id") or request.data.get("usuario")

        candidato = None
        if codigo:
            try:
                candidato = User.objects.get(codigo__iexact=codigo)
            except User.DoesNotExist:
                return Response(
                    {"detail": f"Usuario con código {codigo} no encontrado."},
                    status=status.HTTP_404_NOT_FOUND,
                )
        elif usuario_id:
            try:
                usuario_id = int(usuario_id)
            except (TypeError, ValueError):
                return Response(
                    {"detail": "usuario_id inválido."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                candidato = User.objects.get(id=usuario_id)
            except User.DoesNotExist:
                return Response(
                    {"detail": "Usuario no encontrado."},
                    status=status.HTTP_404_NOT_FOUND,
                )
        else:
            return Response(
                {"detail": "Debe indicar codigo o usuario_id."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if candidato.id == equipo.lider_id:
            return Response(
                {"detail": "El usuario ya es el líder del equipo."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not candidato.is_active:
            return Response(
                {
                    "detail": (
                        "No se puede asignar como líder a un usuario inactivo."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not puede_ser_lider(candidato):
            return Response(
                {"detail": "El usuario no puede ser líder de un equipo."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        nivel_candidato = nivel_efectivo(candidato)

        if equipo.solo_inferiores_directos:
            # Con «Solo inferiores directos» el nivel del equipo es la
            # referencia: el nuevo líder debe mantener el mismo nivel.
            if (
                equipo.nivel_id is None
                or nivel_candidato is None
                or nivel_candidato.pk != equipo.nivel_id
            ):
                nombre_nivel = (
                    equipo.nivel.nombre if equipo.nivel_id else "—"
                )
                return Response(
                    {
                        "detail": (
                            "El nuevo líder debe tener el mismo nivel que el "
                            f"líder actual ({nombre_nivel})."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            # Equipo con alcance flexible: el nuevo líder puede tener
            # cualquiera de los niveles admitidos por la configuración del
            # equipo (superiores / inferiores / mismo nivel).
            niveles_permitidos = niveles_integrantes_requeridos(equipo)
            ids_permitidos = {nivel.pk for nivel in niveles_permitidos}
            if (
                nivel_candidato is None
                or nivel_candidato.pk not in ids_permitidos
            ):
                if niveles_permitidos:
                    etiqueta = ", ".join(
                        sorted(nivel.nombre for nivel in niveles_permitidos)
                    )
                    detalle = (
                        "Este equipo solo admite como líder niveles: "
                        f"{etiqueta}."
                    )
                else:
                    detalle = (
                        "El nivel del líder actual no tiene niveles admitidos "
                        "según la configuración de integrantes de este equipo."
                    )
                return Response(
                    {"detail": detalle},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        anterior_lider = equipo.lider

        with transaction.atomic():
            # Traspasar al nuevo líder las subtareas pendientes que el líder
            # anterior tenía en las tareas de este equipo.
            from tasks.models import Subtarea, Tarea, TareaLog

            pendientes = (
                Subtarea.objects
                .filter(
                    asignados=anterior_lider,
                    activo=True,
                    tarea__equipo=equipo,
                    tarea__estado=Tarea.Estado.EN_DESARROLLO,
                )
                .exclude(estado=Subtarea.Estado.SOLUCIONADO)
                .select_related("tarea")
                .distinct()
            )
            for subtarea in pendientes:
                subtarea.asignados.remove(anterior_lider)
                subtarea.asignados.add(candidato)
                TareaLog.objects.create(
                    tarea=subtarea.tarea,
                    subtarea=subtarea,
                    usuario=request.user,
                    tipo_evento=TareaLog.TipoEvento.CAMBIO_ASIGNADO,
                    detalle=(
                        "Subtarea traspasada al nuevo líder del equipo "
                        f"({candidato.nombres} {candidato.apellidos})."
                    ),
                )

            equipo.lider = candidato
            equipo.save()

            # Si el candidato ya existía como miembro inactivo, reactivarlo.
            EquipoMiembro.objects.filter(
                equipo=equipo,
                usuario=candidato,
            ).update(estado=EquipoMiembro.EstadoMiembro.ACTIVO)

        return Response(
            EquipoDetailSerializer(
                equipo,
                context=self.get_serializer_context(),
            ).data,
            status=status.HTTP_200_OK,
        )

    @staticmethod
    def _validar_estado(payload):
        estado = (payload.get("estado") or "").upper().strip()
        if estado not in [
            EquipoMiembro.EstadoMiembro.ACTIVO,
            EquipoMiembro.EstadoMiembro.INACTIVO,
        ]:
            return None, "Estado inválido. Use ACTIVO o INACTIVO."
        return estado, None

    @action(detail=True, methods=["post"], url_path="miembros/(?P<usuario_id>[^/.]+)/rol")
    def gestionar_rol(self, request, pk=None, usuario_id=None):
        equipo = self.get_object()
        if not puede_gestionar_miembros(request.user, equipo):
            return Response({"detail": "Solo el líder del equipo puede administrar roles."}, status=status.HTTP_403_FORBIDDEN)
        try:
            miembro = EquipoMiembro.objects.get(equipo=equipo, usuario_id=usuario_id)
        except EquipoMiembro.DoesNotExist:
            return Response({"detail": "El usuario no es miembro del equipo."}, status=status.HTTP_404_NOT_FOUND)
        if str(miembro.usuario_id) == str(equipo.lider_id):
            return Response({"detail": "No se puede modificar el rol del líder."}, status=status.HTTP_400_BAD_REQUEST)
        nuevo_rol = (request.data.get("rol_en_equipo") or request.data.get("rol") or "").upper().strip()
        if nuevo_rol not in [EquipoMiembro.RolEnEquipo.MIEMBRO, EquipoMiembro.RolEnEquipo.SUB_LIDER]:
            return Response({"detail": "Rol inválido. Use MIEMBRO o SUB_LIDER."}, status=status.HTTP_400_BAD_REQUEST)
        if miembro.estado == EquipoMiembro.EstadoMiembro.INACTIVO and nuevo_rol == EquipoMiembro.RolEnEquipo.SUB_LIDER:
            return Response({"detail": "No se puede otorgar SUB_LIDER a un miembro inactivo."}, status=status.HTTP_400_BAD_REQUEST)
        if (
            miembro.rol_en_equipo == EquipoMiembro.RolEnEquipo.SUB_LIDER
            and nuevo_rol != EquipoMiembro.RolEnEquipo.SUB_LIDER
            and not esta_disponible(equipo.lider)
            and not sublideres_disponibles_de_equipo(
                equipo,
                excluir_usuario_id=miembro.usuario_id,
            )
        ):
            return Response(
                {
                    "detail": (
                        "No puedes revocar al último sub-líder disponible "
                        "mientras el líder del equipo está indisponible."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        miembro.rol_en_equipo = nuevo_rol
        miembro.save(update_fields=["rol_en_equipo"])
        return Response({"detail": "Rol actualizado.", "rol_en_equipo": miembro.rol_en_equipo}, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="miembros/(?P<usuario_id>[^/.]+)/estado")
    def gestionar_estado(self, request, pk=None, usuario_id=None):
        equipo = self.get_object()
        if not puede_gestionar_miembros(request.user, equipo):
            return Response({"detail": "Solo el líder del equipo puede administrar estados."}, status=status.HTTP_403_FORBIDDEN)
        try:
            miembro = EquipoMiembro.objects.select_related("usuario").get(equipo=equipo, usuario_id=usuario_id)
        except EquipoMiembro.DoesNotExist:
            return Response({"detail": "El usuario no es miembro del equipo."}, status=status.HTTP_404_NOT_FOUND)
        es_lider_objetivo = str(miembro.usuario_id) == str(equipo.lider_id) or miembro.rol_en_equipo == EquipoMiembro.RolEnEquipo.LIDER
        estado, err = self._validar_estado(request.data)
        if err:
            return Response({"detail": err}, status=status.HTTP_400_BAD_REQUEST)

        # INACTIVO = baja definitiva: se elimina la membresía (hard delete)
        if estado == EquipoMiembro.EstadoMiembro.INACTIVO:
            if es_lider_objetivo:
                return Response({"detail": "No se puede inactivar al líder del equipo. Transfiera el liderazgo primero."}, status=status.HTTP_400_BAD_REQUEST)
            if (
                miembro.rol_en_equipo == EquipoMiembro.RolEnEquipo.SUB_LIDER
                and not esta_disponible(equipo.lider)
                and not sublideres_disponibles_de_equipo(
                    equipo,
                    excluir_usuario_id=miembro.usuario_id,
                )
            ):
                return Response(
                    {
                        "detail": (
                            "No puedes dar de baja al último sub-líder "
                            "disponible mientras el líder del equipo está "
                            "indisponible."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            from tasks.models import Subtarea as _SubTarea, Tarea as _Tarea
            pendientes_qs = _SubTarea.objects.filter(
                asignados=miembro.usuario_id,
                estado__in=[_SubTarea.Estado.EN_ESPERA, _SubTarea.Estado.EN_DESARROLLO],
                tarea__equipo=equipo,
                tarea__estado=_Tarea.Estado.EN_DESARROLLO,
            ).select_related("tarea").distinct()
            pendientes = list(pendientes_qs)
            if pendientes:
                reassignments = request.data.get("reassignments") or request.data.get("reasignaciones") or None
                reassign_all_to = request.data.get("reassign_all_to") or request.data.get("reassignAllTo") or None
                if reassign_all_to:
                    try:
                        reassign_all_to = int(reassign_all_to)
                    except (TypeError, ValueError):
                        return Response({"detail": "reassign_all_to debe ser un id válido."}, status=status.HTTP_400_BAD_REQUEST)
                    reassignments = [{"subtarea_id": p.id, "nuevo_asignado": reassign_all_to} for p in pendientes]
                if reassignments:
                    miembros_activos_ids = set(
                        excluir_no_disponibles(
                            EquipoMiembro.objects.filter(
                                equipo=equipo,
                                estado=EquipoMiembro.EstadoMiembro.ACTIVO,
                            ),
                            prefix="usuario",
                        ).values_list("usuario_id", flat=True)
                    )
                    if esta_disponible(equipo.lider):
                        miembros_activos_ids.add(equipo.lider_id)
                    pendientes_ids = {p.id for p in pendientes}
                    reassign_map = {}
                    for item in reassignments:
                        sid = item.get("subtarea_id") or item.get("subtarea") or item.get("id")
                        nid = item.get("nuevo_asignado") or item.get("nuevo_asignado_id") or item.get("destino")
                        try:
                            sid = int(sid); nid = int(nid)
                        except (TypeError, ValueError):
                            return Response({"detail": f"Reasignación inválida: {item}"}, status=status.HTTP_400_BAD_REQUEST)
                        if sid not in pendientes_ids:
                            return Response({"detail": f"La subtarea {sid} no está entre las pendientes del usuario."}, status=status.HTTP_400_BAD_REQUEST)
                        if nid == int(miembro.usuario_id):
                            return Response({"detail": "No puedes reasignar al mismo usuario que será dado de baja."}, status=status.HTTP_400_BAD_REQUEST)
                        if nid not in miembros_activos_ids:
                            return Response({"detail": f"El usuario {nid} no es miembro activo del equipo."}, status=status.HTTP_400_BAD_REQUEST)
                        try:
                            dest = EquipoMiembro.objects.get(equipo=equipo, usuario_id=nid)
                            if dest.estado != EquipoMiembro.EstadoMiembro.ACTIVO:
                                return Response({"detail": f"El usuario {nid} no está activo (estado {dest.estado})."}, status=status.HTTP_400_BAD_REQUEST)
                        except EquipoMiembro.DoesNotExist:
                            if nid != equipo.lider_id:
                                return Response({"detail": f"El usuario {nid} no es miembro del equipo."}, status=status.HTTP_400_BAD_REQUEST)
                        reassign_map[sid] = nid
                    with transaction.atomic():
                        for sid, nid in reassign_map.items():
                            subtarea = _SubTarea.objects.filter(id=sid).first()
                            if not subtarea:
                                continue
                            subtarea.asignados.remove(miembro.usuario_id)
                            subtarea.asignados.add(nid)
                    restantes = _SubTarea.objects.filter(
                        asignados=miembro.usuario_id,
                        estado__in=[_SubTarea.Estado.EN_ESPERA, _SubTarea.Estado.EN_DESARROLLO],
                        tarea__equipo=equipo,
                        tarea__estado=_Tarea.Estado.EN_DESARROLLO,
                    ).select_related("tarea").distinct()
                    if restantes.exists():
                        detalle = [{"subtarea_id": p.id, "descripcion": p.descripcion, "tarea_id": p.tarea_id, "tarea_asunto": p.tarea.asunto, "estado": p.estado} for p in restantes]
                        return Response({"detail": "el siguiente usuario tiene subtareas pendientes, estas deben completarse o re-asignarse", "usuario": {"id": miembro.usuario_id, "nombre": f"{miembro.usuario.nombres} {miembro.usuario.apellidos}"}, "pendientes": detalle, "restantes": len(detalle)}, status=status.HTTP_409_CONFLICT)
                else:
                    detalle = [{"subtarea_id": p.id, "descripcion": p.descripcion, "tarea_id": p.tarea_id, "tarea_asunto": p.tarea.asunto, "estado": p.estado} for p in pendientes]
                    return Response({"detail": "el siguiente usuario tiene subtareas pendientes, estas deben completarse o re-asignarse", "usuario": {"id": miembro.usuario_id, "nombre": f"{miembro.usuario.nombres} {miembro.usuario.apellidos}"}, "pendientes": detalle}, status=status.HTTP_409_CONFLICT)
            # Baja definitiva: eliminar la fila de membresía.
            nombre = f"{miembro.usuario.nombres} {miembro.usuario.apellidos}"
            miembro.delete()
            return Response(
                {"detail": f"Miembro {nombre} eliminado del equipo.", "deleted": True},
                status=status.HTTP_200_OK,
            )

        if estado != EquipoMiembro.EstadoMiembro.ACTIVO:
            return Response(
                {"detail": "La disponibilidad se gestiona desde el perfil del usuario."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        miembro.estado = estado
        miembro.save(update_fields=["estado"])
        return Response(
            {"detail": f"Estado actualizado a {estado}.", "estado": miembro.estado},
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="miembros")
    def agregar_miembro(self, request, pk=None):
        equipo = self.get_object()
        if not puede_gestionar_miembros(request.user, equipo):
            return Response({"detail": "Solo el líder (o administrador) puede agregar miembros."}, status=status.HTTP_403_FORBIDDEN)
        # Acepta codigo (MFS-YYYYMMDD-XXXXX) o usuario_id numérico
        codigo = (request.data.get("codigo") or "").strip()
        usuario_id = request.data.get("usuario_id") or request.data.get("usuario") or request.data.get("id_usuario") or request.data.get("id")
        user_obj = None
        if codigo:
            # formato MFS-YYYYMMDD-XXXXX
            try:
                user_obj = User.objects.get(codigo__iexact=codigo)
                usuario_id = user_obj.id
            except User.DoesNotExist:
                return Response({"detail": f"Usuario con código {codigo} no encontrado."}, status=status.HTTP_404_NOT_FOUND)
        else:
            if not usuario_id:
                return Response({"detail": "Debe indicar codigo o usuario_id."}, status=status.HTTP_400_BAD_REQUEST)
            # permitir codigo si viene como string MFS-
            if isinstance(usuario_id, str) and usuario_id.upper().startswith("MFS-"):
                try:
                    user_obj = User.objects.get(codigo__iexact=usuario_id.strip())
                    usuario_id = user_obj.id
                except User.DoesNotExist:
                    return Response({"detail": f"Usuario con código {usuario_id} no encontrado."}, status=status.HTTP_404_NOT_FOUND)
            else:
                try:
                    usuario_id = int(usuario_id)
                except (TypeError, ValueError):
                    return Response({"detail": "usuario_id/codigo inválido."}, status=status.HTTP_400_BAD_REQUEST)
                try:
                    user_obj = User.objects.get(id=usuario_id)
                except User.DoesNotExist:
                    return Response({"detail": "Usuario no encontrado."}, status=status.HTTP_404_NOT_FOUND)
        if str(usuario_id) == str(equipo.lider_id):
            return Response({"detail": "El líder ya pertenece al equipo."}, status=status.HTTP_400_BAD_REQUEST)
        if not user_obj.is_active:
            return Response({"detail": "No se puede agregar un usuario inactivo del sistema."}, status=status.HTTP_400_BAD_REQUEST)
        from .models import TipoUsuario

        if user_obj.tipo_usuario != TipoUsuario.COLABORADOR:
            return Response(
                {
                    "detail": (
                        "Solo usuarios colaboradores pueden ser integrantes "
                        "de un equipo."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if equipo.nivel_id is None:
            return Response(
                {
                    "detail": (
                        "El equipo no tiene un nivel de líder definido. "
                        "Asigne primero un líder válido."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        # Los niveles admitidos dependen de la configuración de este equipo.
        niveles_requeridos = niveles_integrantes_requeridos(equipo)
        if not niveles_requeridos:
            return Response(
                {
                    "detail": (
                        "El nivel del líder no tiene niveles admitidos "
                        "disponibles según la configuración de integrantes de "
                        "este equipo. Ajuste la jerarquía o las opciones de "
                        "integrantes del equipo."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        nivel_usuario = nivel_efectivo(user_obj)
        if nivel_usuario is None or nivel_usuario.pk not in {
            n.pk for n in niveles_requeridos
        }:
            etiqueta = ", ".join(sorted(n.nombre for n in niveles_requeridos))
            return Response(
                {
                    "detail": (
                        f"Este equipo solo admite integrantes con nivel: {etiqueta}."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if EquipoMiembro.objects.filter(equipo=equipo, usuario_id=usuario_id).exists():
            return Response({"detail": "El usuario ya es miembro del equipo."}, status=status.HTTP_400_BAD_REQUEST)
        # Forzar MIEMBRO (requisito 4)
        miembro = EquipoMiembro.objects.create(
            equipo=equipo,
            usuario_id=usuario_id,
            rol_en_equipo=EquipoMiembro.RolEnEquipo.MIEMBRO,
            estado=EquipoMiembro.EstadoMiembro.ACTIVO,
        )
        from .serializers import EquipoMiembroDetailSerializer
        return Response(
            EquipoMiembroDetailSerializer(
                miembro,
                context={"request": request},
            ).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["get"], url_path="candidatos")
    def candidatos(self, request, pk=None):
        """Usuarios colaboradores elegibles para integrar este equipo."""
        from .models import TipoUsuario

        equipo = self.get_object()
        if not puede_gestionar_miembros(request.user, equipo):
            return Response(
                {"detail": "Solo el líder del equipo puede consultar candidatos."},
                status=status.HTTP_403_FORBIDDEN,
            )

        niveles_requeridos = niveles_integrantes_requeridos(equipo)
        ids_niveles = {nivel.pk for nivel in niveles_requeridos}
        if not ids_niveles:
            return Response([])

        excluidos = set(
            EquipoMiembro.objects.filter(equipo=equipo).values_list(
                "usuario_id", flat=True
            )
        )
        if equipo.lider_id:
            excluidos.add(equipo.lider_id)

        candidatos_qs = (
            User.objects.filter(
                tipo_usuario=TipoUsuario.COLABORADOR,
                is_active=True,
                niveles__nivel_id__in=ids_niveles,
            )
            .exclude(id__in=excluidos)
            .distinct()
            .prefetch_related("niveles__nivel")
        )

        candidatos = []
        for usuario in candidatos_qs:
            nivel = nivel_efectivo(usuario)
            if nivel is not None and nivel.pk in ids_niveles:
                candidatos.append(usuario)

        candidatos.sort(
            key=lambda usuario: (
                (usuario.nombres or "").upper(),
                (usuario.apellidos or "").upper(),
            )
        )
        return Response(UsuarioCandidatoSerializer(candidatos, many=True).data)

    @action(
        detail=True,
        methods=["get"],
        url_path="miembros/(?P<usuario_id>[^/.]+)/subtareas-pendientes"
    )
    def subtareas_pendientes(self, request, pk=None, usuario_id=None):
        from tasks.models import Subtarea, Tarea
        from tasks.permissions import es_asignador_del_equipo

        equipo = self.get_object()

        # 1. Verificar permisos sobre el equipo
        if not es_asignador_del_equipo(request.user, equipo):
            return Response(
                {
                    "detail": (
                        "No tienes autorización para consultar "
                        "las subtareas pendientes de este equipo."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        # 2. Verificar que el integrante pertenece al equipo
        try:
            miembro = EquipoMiembro.objects.select_related("usuario").get(
                equipo=equipo,
                usuario_id=usuario_id,
                estado=EquipoMiembro.EstadoMiembro.ACTIVO,
            )
        except EquipoMiembro.DoesNotExist:
            return Response(
                {
                    "detail": (
                        "El usuario no es miembro activo del equipo."
                    )
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        # 3. Obtener las subtareas pendientes del integrante
        pendientes = Subtarea.objects.filter(
            asignados=miembro.usuario_id,
            estado__in=[
                Subtarea.Estado.EN_ESPERA,
                Subtarea.Estado.EN_DESARROLLO,
            ],
            tarea__equipo=equipo,
            tarea__estado=Tarea.Estado.EN_DESARROLLO,
        ).select_related("tarea").distinct()

        # 4. Preparar la respuesta
        data = [
            {
                "subtarea_id": p.id,
                "descripcion": p.descripcion,
                "tarea_id": p.tarea_id,
                "tarea_asunto": p.tarea.asunto,
                "estado": p.estado,
                "peso": p.peso,
            }
            for p in pendientes
        ]

        # 5. Devolver las subtareas
        return Response(
            {
                "usuario": {
                    "id": miembro.usuario_id,
                    "nombre": (
                        f"{miembro.usuario.nombres} "
                        f"{miembro.usuario.apellidos}"
                    ).strip(),
                },
                "pendientes": data,
                "total": len(data),
            },
            status=status.HTTP_200_OK,
        )
    @action(detail=True, methods=["post"], url_path="miembros/(?P<usuario_id>[^/.]+)/reasignar-subtareas")
    def reasignar_subtareas(self, request, pk=None, usuario_id=None):
        from tasks.models import Subtarea, Tarea
        from tasks.permissions import es_asignador_del_equipo
        equipo = self.get_object()
        if not es_asignador_del_equipo(request.user, equipo):
            return Response({"detail": "Solo líder/sub-líder/asignador puede reasignar."}, status=status.HTTP_403_FORBIDDEN)
        try:
            miembro = EquipoMiembro.objects.get(equipo=equipo, usuario_id=usuario_id)
        except EquipoMiembro.DoesNotExist:
            return Response({"detail": "El usuario no es miembro del equipo."}, status=status.HTTP_404_NOT_FOUND)
        pendientes_ids = set(
            Subtarea.objects.filter(
                asignados=miembro.usuario_id,
                estado__in=[Subtarea.Estado.EN_ESPERA, Subtarea.Estado.EN_DESARROLLO],
                tarea__equipo=equipo,
                tarea__estado=Tarea.Estado.EN_DESARROLLO,
            ).values_list("id", flat=True)
        )
        reassignments = request.data.get("reassignments") or request.data.get("reasignaciones") or []
        reassign_all_to = request.data.get("reassign_all_to") or request.data.get("reassignAllTo")
        if reassign_all_to and not reassignments:
            try:
                reassign_all_to = int(reassign_all_to)
            except (TypeError, ValueError):
                return Response({"detail": "reassign_all_to inválido."}, status=status.HTTP_400_BAD_REQUEST)
            reassignments = [{"subtarea_id": sid, "nuevo_asignado": reassign_all_to} for sid in pendientes_ids]
        if not reassignments:
            return Response({"detail": "Debe enviar reassignments o reassign_all_to."}, status=status.HTTP_400_BAD_REQUEST)
        miembros_activos_ids = set(
            excluir_no_disponibles(
                EquipoMiembro.objects.filter(
                    equipo=equipo,
                    estado=EquipoMiembro.EstadoMiembro.ACTIVO,
                ),
                prefix="usuario",
            ).values_list("usuario_id", flat=True)
        )
        if esta_disponible(equipo.lider):
            miembros_activos_ids.add(equipo.lider_id)
        reassign_map = {}
        for item in reassignments:
            sid = item.get("subtarea_id") or item.get("subtarea") or item.get("id")
            nid = item.get("nuevo_asignado") or item.get("nuevo_asignado_id") or item.get("destino")
            try:
                sid = int(sid); nid = int(nid)
            except (TypeError, ValueError):
                return Response({"detail": f"Reasignación inválida {item}"}, status=status.HTTP_400_BAD_REQUEST)
            if sid not in pendientes_ids:
                return Response({"detail": f"Subtarea {sid} no pendiente del usuario."}, status=status.HTTP_400_BAD_REQUEST)
            if nid not in miembros_activos_ids:
                return Response({"detail": f"Usuario {nid} no activo del equipo."}, status=status.HTTP_400_BAD_REQUEST)
            if nid == int(usuario_id):
                return Response({"detail": "No puedes reasignar al mismo usuario."}, status=status.HTTP_400_BAD_REQUEST)
            reassign_map[sid] = nid
        with transaction.atomic():
            for sid, nid in reassign_map.items():
                subtarea = Subtarea.objects.filter(id=sid).first()
                if not subtarea:
                    continue
                subtarea.asignados.remove(miembro.usuario_id)
                subtarea.asignados.add(nid)
        return Response({"detail": f"Se reasignaron {len(reassign_map)} subtareas.", "reasignadas": len(reassign_map)}, status=status.HTTP_200_OK)

class MisPreferenciasNotificacionView(RetrieveUpdateAPIView):
    serializer_class = PreferenciaNotificacionSerializer
    permission_classes = (IsAuthenticated,)

    def get_object(self):
        preferencias, _ = PreferenciaNotificacion.objects.get_or_create(
            usuario=self.request.user,
        )

        return preferencias