from datetime import datetime, time, timedelta
import io
import os
import uuid
import zipfile

from django.conf import settings
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Q, Value
from django.db.models.functions import Coalesce, Concat
from django.http import FileResponse, HttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.shortcuts import get_object_or_404
from rest_framework import status, viewsets, mixins
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.exceptions import ValidationError



from tasks.tasks import enviar_correo_prueba
from tasks.services.notificaciones_email import (
    programar_correo_equipo,
    programar_correo_tarea,
)


from usuarios.permissions import (
    EsAdministrador,
    IsAuthenticatedActivo,
    es_administrador,
    puede_crear_solicitudes,
    ids_equipos_visibles,
    ids_equipos_aprobables,
    puede_ver_solicitudes_como_superior,
    ids_usuarios_niveles_subordinados,
    ids_subcampanas_permitidas,
)

from .models import (
    AprobacionTarea,
    ArchivoCierre,
    ArchivoTarea,
    CierreTarea,
    Reapertura,
    Subtarea,
    Tarea,
    TareaLog,
    CalendarioDia,
    Feriado,
    TipoDia,
    ConfiguracionAprobacion,
    ConfiguracionCorreo,
    Prioridad,
    TipoSolicitud,
    SolicitudOtorgamiento,
)

from .permissions import (
    EsAsignadorDeEquipoDeTarea,
    EsSolicitanteDeTarea,
    PuedeAprobarPasoDeTarea,
    PuedeCerrarTarea,
    es_aprobador_de_tarea,
    puede_resolver_reapertura,
    hay_aprobadores_con_permiso,
    puede_observar_tarea,
    tiene_permiso_subcampana,
)

from usuarios.jerarquia import lider_tiene_autoaprobacion

from .serializers import (
    SubtareaSerializer,
    TaskSerializer,
    CierreTareaSerializer,
    CrearReaperturaSerializer,
    ReaperturaSerializer,
    TipoDiaSerializer,
    CalendarioDiaSerializer,
    FeriadoSerializer,
    ConfiguracionAprobacionSerializer,
    ConfiguracionCorreoSerializer,
    TipoSolicitudSerializer,
    PrioridadSerializer,
    SolicitudOtorgamientoSerializer,
)
from .services.archivos import (
    guardar_archivos,
    nombre_seguro,
    validar_archivos,
)
from .services.cancelacion import CancelacionInvalida, cancelar_tarea
from .services.cliente_acciones import (
    InformacionInvalida,
    agregar_informacion,
)
from .services.confirmacion import (
    ConfirmacionInvalida,
    aprobar_reapertura,
    confirmar_solucion as confirmar_solucion_cliente,
    reabrir_tarea,
    rechazar_reapertura,
)
from .services.cierres import CierreInvalido, registrar_cierre
from .services.constancia_pdf import generar_constancia_pdf
from .services.logs import registrar_log
from .services.notificaciones import notificar_subtarea, notificar_tarea
from .services.reabrir_subtarea import (
    ReaperturaSubtareaInvalida,
    reabrir_subtarea as reabrir_subtarea_service,
)
from .services.aprobaciones import (
    aprobacion_vencida,
    rechazar_solicitud_vencida,
)
from .services.reaperturas import (
    ReaperturaInvalida,
    crear_reapertura,
    listar_reaperturas,
)
from .services.otorgamientos import (
    OtorgamientoInvalido,
    cancelar_otorgamientos_pendientes,
    crear_solicitud_otorgamiento,
    resolver_otorgamiento,
)

from usuarios.models import EquipoMiembro, Equipo
from usuarios.disponibilidad import esta_disponible, excluir_no_disponibles
from entidades.models import PermisoCampana, SubCampana

def _correos_aprobadores(tarea, evento):
    from .services.notificaciones_email import (
        obtener_correo_usuario,
        usuario_quiere_recibir,
    )
    from .permissions import usuarios_aprobadores_de_tarea

    if tarea is None:
        return []

    correos = []

    for usuario in usuarios_aprobadores_de_tarea(tarea):
        if not usuario_quiere_recibir(usuario, evento):
            continue

        correo = obtener_correo_usuario(usuario)

        if correo:
            correos.append(correo)

    return list(dict.fromkeys(correos))

def _correos_lider(equipo, evento):
    from .services.notificaciones_email import obtener_correo_usuario, usuario_quiere_recibir
    lider = getattr(equipo, "lider", None)
    if lider is None or not usuario_quiere_recibir(lider, evento):
        return []
    correo = obtener_correo_usuario(lider)
    return [correo] if correo else []


def _notificar_fase(tarea, fase):
    """Notifica a los responsables de la fase actual (APROBADORES o LIDER)."""
    if fase == Tarea.PasoAprobacion.APROBADORES:
        correos = _correos_aprobadores(
            tarea,
            "SOLICITUD_PENDIENTE_APROBADORES"
        )
        if not correos:
            return False
        return programar_correo_tarea(
            evento="SOLICITUD_PENDIENTE_APROBADORES",
            tarea=tarea,
            destinatarios=correos,
            mensaje=(
                f"La solicitud {tarea.ticket or tarea.id} está pendiente de "
                "aprobación. Cualquiera de los aprobadores del equipo puede resolverla."
            ),
            contexto_adicional={
                "nivel_nombre": "Aprobadores",
                "nivel": fase,
            },
        )

    if fase == Tarea.PasoAprobacion.LIDER:
        correos = _correos_lider(tarea.equipo, "EQUIPO_PENDIENTE_REVISION")

        if not correos:
            return False
        return programar_correo_tarea(
            evento="SOLICITUD_PENDIENTE_LIDER",
            tarea=tarea,
            destinatarios=correos,
            mensaje=(
                f"La solicitud {tarea.ticket or tarea.id} fue aprobada por "
                "los aprobadores y espera tu revisión como líder del equipo."
            ),
            contexto_adicional={
                "nivel_nombre": "Líder",
                "nivel": fase,
            },
        )

    return False


def _notificar_reanudacion(tarea, estado_anterior):
    """Notifica al solicitante cuando la solicitud sale del estado en pausa."""
    if (
        estado_anterior == Tarea.Estado.STAND_BY
        and tarea.estado == Tarea.Estado.EN_DESARROLLO
    ):
        programar_correo_tarea(
            evento="SOLICITUD_REANUDADA",
            tarea=tarea,
            usuario_destinatario=tarea.solicitante,
            mensaje="Tu solicitud fue reanudada.",
        )


def _parsear_fecha(valor):

    if not valor:
        return None

    if isinstance(valor, datetime):
        return valor

    return parse_datetime(valor)


def _cuota_imagenes_usuario(usuario):
    """Devuelve (cantidad, bytes) de imágenes de descripción del usuario."""
    directorio = os.path.join(
        settings.MEDIA_ROOT, "descripciones", str(usuario.id)
    )

    if not os.path.isdir(directorio):
        return 0, 0

    cantidad = 0
    total = 0

    for entrada in os.scandir(directorio):
        try:
            if not entrada.is_file(follow_symlinks=False):
                continue
            cantidad += 1
            total += entrada.stat(follow_symlinks=False).st_size
        except OSError:
            continue

    return cantidad, total


def _recalcular_progreso_tarea(tarea):
    """Recalcula progreso ignorando subtareas inactivas."""
    subtareas = Subtarea.objects.filter(tarea=tarea, activo=True)
    total_peso = sum(s.peso for s in subtareas)
    peso_solucionado = sum(s.peso for s in subtareas if s.estado == Subtarea.Estado.SOLUCIONADO)
    if total_peso > 0:
        tarea.progreso = round((peso_solucionado / total_peso) * 100, 2)
    else:
        tarea.progreso = 0


def _tiene_dependencias_pendientes_subtarea(subtarea):
    # retorna lista bloqueadoras no solucionadas y activas
    from .models import DependenciaSubtarea
    deps = DependenciaSubtarea.objects.filter(bloqueada=subtarea).select_related("bloqueadora")
    pendientes = [d.bloqueadora for d in deps if d.bloqueadora.estado != Subtarea.Estado.SOLUCIONADO and getattr(d.bloqueadora, "activo", True)]
    return pendientes


def _tiene_dependencias_pendientes_tarea(tarea):
    from .models import DependenciaTarea
    deps = DependenciaTarea.objects.filter(bloqueada=tarea).select_related("bloqueadora")
    pendientes = [d.bloqueadora for d in deps if d.bloqueadora.estado not in Tarea.ESTADOS_FINALIZADOS]
    return pendientes


def _detecta_ciclo_subtarea(bloqueada_id, bloqueadora_id):
    # DFS para evitar ciclo
    from .models import DependenciaSubtarea
    visitados = set()
    stack = [bloqueadora_id]
    while stack:
        cur = stack.pop()
        if cur == bloqueada_id:
            return True
        if cur in visitados:
            continue
        visitados.add(cur)
        for nxt in DependenciaSubtarea.objects.filter(bloqueada_id=cur).values_list("bloqueadora_id", flat=True):
            stack.append(nxt)
    return False


def _miembros_asignables_ids(equipo):
    miembros_qs = excluir_no_disponibles(
        equipo.miembros.filter(
            estado=EquipoMiembro.EstadoMiembro.ACTIVO,
            usuario__is_active=True,
        ),
        prefix="usuario",
    )
    miembros_ids = set(miembros_qs.values_list("usuario_id", flat=True))
    if esta_disponible(equipo.lider):
        miembros_ids.add(equipo.lider_id)
    return miembros_ids


def _nombres_asignados(subtarea):
    return [
        f"{u.nombres} {u.apellidos}".strip()
        for u in subtarea.asignados.all().order_by("id")
    ]


def _error_cambio_asignados(tarea, subtarea):
    if not tarea.activo:
        return Response(
            {"detail": "No se puede reasignar una subtarea de una solicitud inactiva."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if not subtarea.activo:
        return Response(
            {"detail": "No se puede reasignar una subtarea inactivada. Reactívala primero."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if subtarea.estado == Subtarea.Estado.SOLUCIONADO:
        return Response(
            {"detail": "No se puede reasignar una subtarea solucionada."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if tarea.estado not in [Tarea.Estado.EN_DESARROLLO, Tarea.Estado.STAND_BY]:
        return Response(
            {"detail": "Solo se pueden reasignar subtareas de tareas en desarrollo o en pausa."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return None


class TaskViewSet(viewsets.ModelViewSet):

    parser_classes = [
        MultiPartParser,
        FormParser,
        JSONParser,
    ]

    serializer_class = TaskSerializer

    permission_classes = [IsAuthenticatedActivo]

    def get_queryset(self):
        user = self.request.user

        base_qs = (
            Tarea.objects.all()
            .select_related(
                "subcampana",
                "subcampana__campana",
                "subcampana__campana__entidad",
                "tipo_solicitud",
                "prioridad",
            )
            .prefetch_related(
                "subtareas",
                "subtareas__asignados",
                "subtareas__solicitudes_otorgamiento",
                "subtareas__solicitudes_otorgamiento__solicitante",
                "subtareas__solicitudes_otorgamiento__destinatario",
                "subtareas__solicitudes_otorgamiento__resuelto_por",
                "subtareas__solicitudes_otorgamiento__asignado_final",
                "equipo",
                "solicitante",
                "aprobaciones",
                "cierres",
                "reaperturas_creadas",
            )
            .order_by("-fecha_creacion")
        )

        # El detalle navegable /tareas/<solicitud> es exclusivo del admin y
        # de los miembros/líder del equipo asignado. El solicitante y otros
        # usuarios consultan la solicitud desde sus respectivos modales.
        if self.action == "retrieve":
            if es_administrador(user):
                return base_qs
            return base_qs.filter(
                equipo_id__in=ids_equipos_visibles(user)
            ).distinct()

        # Pestaña "Mis solicitudes": requiere permiso del nivel efectivo.
        # Pestaña "Mis solicitudes": cualquier usuario activo
        # puede consultar sus propias solicitudes.
        if self.request.query_params.get("mis_solicitudes") in (
            "1",
            "true",
            "yes",
        ):
            return base_qs.filter(solicitante=user)

        # =========================================================
        # ADMINISTRADOR
        # =========================================================
        if es_administrador(user):
            return base_qs

        # =========================================================
        # VISTA DE SOLICITUDES COMO SUPERIOR
        # =========================================================
        if self.request.query_params.get("vista_superior") in (
            "1",
            "true",
            "yes",
        ):
            # El permiso depende exclusivamente del nivel efectivo.
            if not puede_ver_solicitudes_como_superior(user):
                return base_qs.none()

            # Obtener usuarios cuyo nivel efectivo sea subordinado
            # al nivel efectivo del usuario que consulta.
            ids_usuarios = ids_usuarios_niveles_subordinados(user)

            # Mostrar únicamente solicitudes creadas por esos usuarios y
            # limitadas a las subcampañas con permiso del usuario.
            ids_subcampanas = ids_subcampanas_permitidas(user)

            if not ids_usuarios or not ids_subcampanas:
                return base_qs.none()

            return base_qs.filter(
                solicitante_id__in=ids_usuarios,
                subcampana_id__in=ids_subcampanas,
            ).distinct()

        # En /tareas (listado normal) cada usuario solo ve las solicitudes
        # cuyo equipo está a su cargo: lidera o integra activamente.
        if (
            self.action == "list"
            and self.request.query_params.get("bandeja") not in (
                "1",
                "true",
                "yes",
            )
        ):
            return base_qs.filter(
                equipo_id__in=ids_equipos_visibles(user)
            ).distinct()

        # =========================================================
        # USUARIO CON NIVEL JERÁRQUICO
        #
        # Los niveles superiores pueden visualizar las solicitudes de los
        # equipos inferiores: las pendientes que les corresponde aprobar y,
        # para seguimiento, todas las tareas de esos equipos.
        #
        # NO se utiliza EquipoAprobador.
        # =========================================================
        ids_equipos = list(ids_equipos_visibles(user))
        equipos_aprobables = list(ids_equipos_aprobables(user))

        condicion = Q(equipo_id__in=ids_equipos)
        # En detalle/acciones el solicitante siempre puede acceder a su
        # solicitud; en listados solo aparece en "Mis solicitudes".
        if self.action != "list":
            condicion |= Q(solicitante=user)

            # Los superiores con el permiso habilitado pueden consultar en
            # solo lectura las solicitudes visibles en su Centro.
            if puede_ver_solicitudes_como_superior(user):
                ids_usuarios_superior = ids_usuarios_niveles_subordinados(user)
                ids_subcampanas_superior = ids_subcampanas_permitidas(user)
                if ids_usuarios_superior and ids_subcampanas_superior:
                    condicion |= Q(
                        solicitante_id__in=ids_usuarios_superior,
                        subcampana_id__in=ids_subcampanas_superior,
                    )

        if equipos_aprobables:
            ids_subcampanas = set(
                PermisoCampana.objects.filter(
                    usuario=user,
                    subcampana__activo=True,
                    subcampana__eliminado=False,
                    subcampana__campana__activo=True,
                    subcampana__campana__eliminado=False,
                    subcampana__campana__entidad__activo=True,
                    subcampana__campana__entidad__eliminado=False,
                ).values_list("subcampana_id", flat=True)
            )

            if ids_subcampanas:
                pendientes_aprobables = Q(
                    estado=Tarea.Estado.EN_ESPERA_SUPERIORES,
                    paso_aprobacion=Tarea.PasoAprobacion.APROBADORES,
                )

                condicion |= (
                    Q(equipo_id__in=equipos_aprobables)
                    & Q(subcampana_id__in=ids_subcampanas)
                    & (
                        pendientes_aprobables
                        | ~Q(estado__in=Tarea.ESTADOS_EN_ESPERA)
                    )
                )

        return base_qs.filter(condicion).distinct()

    def filter_queryset(self, queryset):
        """Filtros opcionales de listado: search, estado, fecha, exclusión de en espera y antigüedad."""
        params = self.request.query_params

        entidad = params.get("entidad") or params.get("entidad_id")
        if entidad:
            queryset = queryset.filter(
                subcampana__campana__entidad_id=entidad
            )

        campana = params.get("campana") or params.get("campana_id")
        if campana:
            queryset = queryset.filter(subcampana__campana_id=campana)

        subcampana = params.get("subcampana") or params.get("subcampana_id")
        if subcampana:
            queryset = queryset.filter(subcampana_id=subcampana)

        equipo = params.get("equipo") or params.get("equipo_id")
        if equipo:
            try:
                queryset = queryset.filter(equipo_id=int(equipo))
            except (TypeError, ValueError):
                queryset = queryset.none()

        if params.get("bandeja") in ("1", "true", "yes"):
            queryset = queryset.filter(
                estado__in=[
                    *Tarea.ESTADOS_EN_ESPERA,
                    Tarea.Estado.REAPERTURA_PENDIENTE,
                ]
            )

        search = params.get("search") or params.get("q")
        if search:
            queryset = queryset.annotate(
                _solicitante_nombre=Concat(
                    "solicitante__nombres",
                    Value(" "),
                    "solicitante__apellidos",
                )
            ).filter(
                Q(ticket__icontains=search)
                | Q(asunto__icontains=search)
                | Q(descripcion__icontains=search)
                | Q(subcampana__nombre__icontains=search)
                | Q(subcampana__campana__nombre__icontains=search)
                | Q(_solicitante_nombre__icontains=search)
                | Q(equipo__nombre__icontains=search)
            )

        # Estados: multi-selección. Se aceptan parámetros repetidos
        # (?estado=A&estado=B) y valores separados por coma (?estado=A,B).
        estados_param = []
        for valor in params.getlist("estado"):
            estados_param.extend(valor.split(","))

        estados = {
            valor.strip().upper()
            for valor in estados_param
            if valor and valor.strip()
        }
        estados.discard("TODOS")

        incluir_fuera_de_tiempo = "FUERA_DE_TIEMPO" in estados
        estados.discard("FUERA_DE_TIEMPO")

        estados_validos = [
            valor for valor in estados if valor in Tarea.Estado.values
        ]

        # Si el frontend solicita aplicar el filtro de estados,
        # una selección vacía debe devolver cero resultados.
        filtrar_estados = params.get("filtrar_estados") in (
            "1",
            "true",
            "yes",
        )

        if (
            filtrar_estados
            and not estados_validos
            and not incluir_fuera_de_tiempo
        ):
            return queryset.none()

        prioridad = (params.get("prioridad") or "").upper()
        if prioridad and Prioridad.objects.filter(codigo=prioridad).exists():
            queryset = queryset.filter(prioridad__codigo=prioridad)

        if params.get("excluir_espera") in ("1", "true", "yes"):
            queryset = queryset.exclude(
                estado__in=[
                    *Tarea.ESTADOS_EN_ESPERA,
                    Tarea.Estado.REAPERTURA_PENDIENTE,
                ]
            )

        
        campo_fecha = (params.get("campo_fecha") or "creacion").lower()
        desde = parse_date(params.get("desde") or "")
        hasta = parse_date(params.get("hasta") or "")

        if desde or hasta:
            tz = timezone.get_current_timezone()

            campos_fecha = {
                "creacion": "fecha_creacion",
                "entrega": "fecha_entrega_aproximada",
                "aprobacion": "fecha_inicio",
            }

            campo = campos_fecha.get(campo_fecha)

            if campo is None:
                raise ValidationError({
                    "campo_fecha": (
                        "Campo de fecha inválido. "
                        "Usa creacion, entrega o aprobacion."
                    )
                })

            if desde:
                inicio = timezone.make_aware(
                    datetime.combine(desde, time.min), tz
                )
                queryset = queryset.filter(**{f"{campo}__gte": inicio})

            if hasta:
                fin = timezone.make_aware(
                    datetime.combine(hasta + timedelta(days=1), time.min), tz
                )
                queryset = queryset.filter(**{f"{campo}__lt": fin})


        if params.get("solo_recientes") in ("1", "true", "yes"):
            limite = timezone.now() - timedelta(days=3)
            queryset = queryset.annotate(
                _fecha_ref=Coalesce("fecha_solucion", "fecha_creacion")
            ).exclude(
                Q(estado__in=Tarea.ESTADOS_FINALIZADOS) & Q(_fecha_ref__lt=limite)
            )

        # Estados (OR). FUERA_DE_TIEMPO es derivado (jornada + standby + logs),
        # por eso se resuelve al final, después de los demás filtros.
        estados_en_curso = (
            Tarea.Estado.APROBADO,
            Tarea.Estado.EN_DESARROLLO,
            Tarea.Estado.STAND_BY,
        )

        # Si ya se seleccionaron todos los estados que pueden estar fuera de
        # tiempo, el filtro derivado no aporta nada y se evita el cálculo.
        if incluir_fuera_de_tiempo and set(estados_en_curso).issubset(
            estados_validos
        ):
            incluir_fuera_de_tiempo = False

        if estados_validos or incluir_fuera_de_tiempo:
            if incluir_fuera_de_tiempo and self.action == "list":
                from .services.tiempo_laboral import esta_fuera_de_tiempo_tarea

                ids_fuera_de_tiempo = [
                    t.pk
                    for t in queryset.filter(estado__in=estados_en_curso)
                    if esta_fuera_de_tiempo_tarea(t)
                ]

                condicion = Q(pk__in=ids_fuera_de_tiempo)
                if estados_validos:
                    condicion |= Q(estado__in=estados_validos)

                queryset = queryset.filter(condicion).distinct()
            elif estados_validos:
                queryset = queryset.filter(estado__in=estados_validos)

        return queryset

    def get_permissions(self):

        permisos = super().get_permissions()

        if self.action == "create":
            # Puede crear solicitudes el admin o un colaborador cuyo nivel
            # efectivo tenga habilitado el permiso correspondiente.
            from rest_framework.permissions import BasePermission

            class PuedeCrearSolicitud(BasePermission):
                def has_permission(self, request, view):
                    if not request.user or not request.user.is_authenticated:
                        return False
                    return puede_crear_solicitudes(request.user)

            permisos = [IsAuthenticatedActivo(), PuedeCrearSolicitud()]

        elif self.action in (
            "update",
            "partial_update",
        ):
            permisos += [EsAdministrador()]
        elif self.action == "destroy":
            permisos = [IsAuthenticatedActivo(), EsSolicitanteDeTarea()]

        return permisos

    def destroy(self, request, *args, **kwargs):
        tarea = self.get_object()
        motivo = (
            request.data.get("motivo_cancelacion")
            or request.data.get("motivo")
            or ""
        )

        try:
            tarea = cancelar_tarea(
                tarea,
                request.user,
                motivo,
                solo_antes_de_iniciar=(not es_administrador(request.user)),
            )
        except CancelacionInvalida as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            TaskSerializer(tarea, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )


    def perform_create(self, serializer):
        user = self.request.user

        archivos = (
            self.request.FILES.getlist("archivos")
            or self.request.FILES.getlist("archivo")
        )

        if archivos:
            validar_archivos(archivos)

        # Obtener equipo y subcampaña antes de guardar.
        equipo = serializer.validated_data.get("equipo")
        subcampana = serializer.validated_data.get("subcampana")

        if not equipo or not subcampana:
            raise ValidationError({
                "detail": "Debes seleccionar un equipo y una subcampaña válidos."
            })

        # Validar que el líder tenga acceso a la subcampaña.
        if (
            equipo.lider is None
            or not tiene_permiso_subcampana(equipo.lider, subcampana)
        ):
            raise ValidationError({
                "detail": (
                    "El equipo seleccionado no está habilitado "
                    "para la subcampaña elegida."
                )
            })

        # Crear una instancia temporal para evaluar los aprobadores.
        tarea_validacion = Tarea(
            equipo=equipo,
            subcampana=subcampana,
        )

        tiene_aprobadores = hay_aprobadores_con_permiso(
            tarea_validacion
        )

        lider_autoaprueba = lider_tiene_autoaprobacion(equipo)

        # Permitir crear si existen aprobadores superiores o si el nivel
        # efectivo del líder tiene habilitados ambos permisos:
        # auto_aprobar y puede_aprobar_superior.
        if not tiene_aprobadores and not lider_autoaprueba:
            raise ValidationError({
                "detail": (
                    "No es posible crear esta solicitud, no existen "
                    "usuarios que sean aprobadores de esa subcampaña. "
                    "Contacta al administrador."
                )
            })

        # Determinar la fase inicial.
        if tiene_aprobadores:
            estado_inicial = Tarea.Estado.EN_ESPERA_SUPERIORES
            paso_inicial = Tarea.PasoAprobacion.APROBADORES
        else:
            estado_inicial = Tarea.Estado.EN_ESPERA_EQUIPO
            paso_inicial = Tarea.PasoAprobacion.LIDER

        with transaction.atomic():
            tarea = serializer.save(
                solicitante=user,
                estado=estado_inicial,
                paso_aprobacion=paso_inicial,
                progreso=0,
                activo=True,
            )

            guardar_archivos(tarea, archivos, user)

            registrar_log(
                tarea=tarea,
                usuario=user,
                tipo_evento=TareaLog.TipoEvento.CREACION,
                estado_nuevo=tarea.estado,
                detalle=(
                    f"Solicitud creada con {len(archivos)} archivo(s): "
                    f"{', '.join(a.name for a in archivos)}"
                    if archivos
                    else "Solicitud creada"
                ),
            )

            programar_correo_tarea(
                evento="SOLICITUD_CREADA",
                tarea=tarea,
                usuario_destinatario=user,
                mensaje="Tu solicitud fue registrada correctamente.",
            )

            programar_correo_equipo(
                evento="EQUIPO_NUEVA_SOLICITUD",
                tarea=tarea,
                mensaje="Se registró una nueva solicitud en tu equipo.",
            )

            _notificar_fase(tarea, tarea.paso_aprobacion)

    @action(
        detail=False,
        methods=["post"],
        url_path="validar-aprobacion",
        permission_classes=[IsAuthenticatedActivo],
    )
    def validar_aprobacion(self, request):
        """
        Comprueba si existen aprobadores superiores habilitados o si
        el nivel efectivo del líder puede autoaprobar.
        """

        user = request.user

        if not (
            es_administrador(user)
            or puede_crear_solicitudes(user)
        ):
            return Response(
                {"detail": "No tienes permiso para crear solicitudes."},
                status=status.HTTP_403_FORBIDDEN,
            )

        equipo_id = request.data.get("equipo")
        subcampana_id = request.data.get("subcampana")

        if not equipo_id or not subcampana_id:
            return Response(
                {
                    "detail": (
                        "Debes proporcionar el equipo y la subcampaña."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        equipo = get_object_or_404(
            Equipo.objects.select_related("lider", "nivel"),
            pk=equipo_id,
            activo=True,
        )

        subcampana = get_object_or_404(
            SubCampana.objects.select_related(
                "campana",
                "campana__entidad",
            ),
            pk=subcampana_id,
            activo=True,
            eliminado=False,
            campana__activo=True,
            campana__eliminado=False,
            campana__entidad__activo=True,
            campana__entidad__eliminado=False,
        )

        # El líder del equipo debe tener acceso a la subcampaña.
        if (
            equipo.lider is None
            or not tiene_permiso_subcampana(equipo.lider, subcampana)
        ):
            return Response(
                {
                    "puede_crear": False,
                    "tiene_aprobadores": False,
                    "lider_autoaprueba": False,
                    "mensaje": (
                        "El líder del equipo no tiene permiso "
                        "para la subcampaña seleccionada."
                    ),
                },
                status=status.HTTP_200_OK,
            )

        # Construimos una tarea temporal para evaluar los aprobadores.
        tarea_validacion = Tarea(
            equipo=equipo,
            subcampana=subcampana,
        )

        tiene_aprobadores = hay_aprobadores_con_permiso(
            tarea_validacion
        )

        lider_autoaprueba = lider_tiene_autoaprobacion(equipo)

        puede_crear = tiene_aprobadores or lider_autoaprueba
        
        if tiene_aprobadores:
            mensaje = (
                "El equipo cuenta con aprobadores superiores habilitados."
            )
        elif lider_autoaprueba:
            mensaje = (
                "El nivel efectivo del líder tiene habilitados los permisos "
                "de autoaprobación y aprobación como superior. "
                "La solicitud pasará directamente a la revisión del líder."
            )
        else:
            mensaje = (
                "No es posible crear esta solicitud, no existen "
                "usuarios que sean aprobadores de esa subcampaña."
            )

        return Response(
            {
                "puede_crear": puede_crear,
                "tiene_aprobadores": tiene_aprobadores,
                "lider_autoaprueba": lider_autoaprueba,
                "mensaje": mensaje,
            },
            status=status.HTTP_200_OK,
        )
    
    @action(
        detail=False,
        methods=["post"],
        url_path="imagenes",
        permission_classes=[IsAuthenticatedActivo],
    )
    def subir_imagen(self, request):
        """Sube una imagen usada dentro de la descripción enriquecida."""

        if not puede_crear_solicitudes(request.user):
            return Response(
                {"detail": "No tienes permiso para subir imágenes."},
                status=status.HTTP_403_FORBIDDEN,
            )

        imagen = request.FILES.get("imagen") or request.FILES.get("archivo")

        if imagen is None:
            return Response(
                {"detail": "Debes adjuntar una imagen."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if imagen.size > 5 * 1024 * 1024:
            return Response(
                {"detail": "La imagen no puede superar los 5 MB."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        extension = (
            imagen.name.rsplit(".", 1)[-1].lower()
            if "." in imagen.name
            else ""
        )

        if extension not in {"png", "jpg", "jpeg", "gif", "webp"}:
            return Response(
                {"detail": "El formato de la imagen no está permitido."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        content_type = (imagen.content_type or "").lower()

        if content_type and not content_type.startswith("image/"):
            return Response(
                {"detail": "El archivo enviado no es una imagen."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        cabecera = imagen.read(12)
        imagen.seek(0)

        firmas = {
            "png": (b"\x89PNG\r\n\x1a\n",),
            "jpg": (b"\xff\xd8\xff",),
            "jpeg": (b"\xff\xd8\xff",),
            "gif": (b"GIF87a", b"GIF89a"),
            "webp": (b"RIFF",),
        }

        if not any(cabecera.startswith(firma) for firma in firmas[extension]):
            return Response(
                {"detail": "El archivo no parece ser una imagen válida."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        cantidad_actual, bytes_actuales = _cuota_imagenes_usuario(request.user)
        max_imagenes = getattr(
            settings, "DESCRIPCION_MAX_IMAGENES_POR_USUARIO", 100
        )
        max_bytes = getattr(
            settings, "DESCRIPCION_MAX_BYTES_POR_USUARIO", 100 * 1024 * 1024
        )

        if (
            cantidad_actual >= max_imagenes
            or bytes_actuales + imagen.size > max_bytes
        ):
            return Response(
                {
                    "detail": (
                        "Has alcanzado el límite de almacenamiento de "
                        "imágenes. Elimina imágenes anteriores o contacta "
                        "al administrador."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        nombre = (
            f"descripciones/{request.user.id}/"
            f"{uuid.uuid4().hex}.{extension}"
        )
        guardado = default_storage.save(nombre, imagen)

        return Response(
            {"url": default_storage.url(guardado)},
            status=status.HTTP_201_CREATED,
        )

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo, PuedeAprobarPasoDeTarea],
    )
    def aprobar(self, request, pk=None):

        tarea = self.get_object()

        if not tarea.activo or tarea.estado not in Tarea.ESTADOS_EN_ESPERA:
            return Response(
                {
                    "detail": (
                        "Solo se pueden resolver solicitudes activas en espera."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if aprobacion_vencida(tarea):
            rechazar_solicitud_vencida(tarea.id)

            return Response(
                {
                    "detail": (
                        "El plazo de aprobación ha vencido. "
                        "La solicitud fue rechazada automáticamente."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        paso_actual = tarea.paso_aprobacion

        if paso_actual == Tarea.PasoAprobacion.COMPLETADO:
            return Response(
                {"detail": "La solicitud ya completó el flujo de aprobación."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not es_aprobador_de_tarea(request.user, tarea):
            return Response(
                {"detail": "No puedes aprobar esta solicitud en su fase actual."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Fase de aprobadores: el equipo debe tener al menos un aprobador de
        # los roles permitidos para su tipo de equipo.
        estado_anterior = tarea.estado

        with transaction.atomic():
            AprobacionTarea.objects.create(
                tarea=tarea,
                nivel=paso_actual,
                usuario=request.user,
                accion=AprobacionTarea.Accion.APROBADO,
            )

            if paso_actual == Tarea.PasoAprobacion.APROBADORES:
                tarea.paso_aprobacion = Tarea.PasoAprobacion.LIDER
                tarea.estado = Tarea.Estado.EN_ESPERA_EQUIPO
            else:
                tarea.paso_aprobacion = Tarea.PasoAprobacion.COMPLETADO
                tarea.estado = Tarea.Estado.APROBADO
                tarea.aprobador = request.user
                tarea.fecha_respuesta = timezone.localtime(timezone.now())

            tarea.save()

        notificar_tarea(tarea)

        registrar_log(
            tarea=tarea,
            usuario=request.user,
            tipo_evento=TareaLog.TipoEvento.CAMBIO_ESTADO,
            estado_anterior=estado_anterior,
            estado_nuevo=tarea.estado,
            detalle=(
                "Aprobado por superiores; pasa a revisión del líder."
                if paso_actual == Tarea.PasoAprobacion.APROBADORES
                else "Aprobación final por el líder del equipo."
            ),
        )

        if paso_actual == Tarea.PasoAprobacion.LIDER:
            programar_correo_tarea(
                evento="SOLICITUD_APROBADA",
                tarea=tarea,
                usuario_destinatario=tarea.solicitante,
                mensaje="Tu solicitud fue aprobada.",
            )
        else:
            _notificar_fase(tarea, tarea.paso_aprobacion)

        return Response(TaskSerializer(tarea, context={"request": request}).data)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo, PuedeAprobarPasoDeTarea],
    )
    def rechazar(self, request, pk=None):

        tarea = self.get_object()

        if not tarea.activo or tarea.estado not in Tarea.ESTADOS_EN_ESPERA:
            return Response(
                {
                    "detail": (
                        "Solo se pueden resolver solicitudes activas en espera."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if aprobacion_vencida(tarea):
            rechazar_solicitud_vencida(tarea.id)

            return Response(
                {
                    "detail": (
                        "El plazo de aprobación ha vencido. "
                        "La solicitud fue rechazada automáticamente."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        paso_actual = tarea.paso_aprobacion

        if paso_actual == Tarea.PasoAprobacion.COMPLETADO:
            return Response(
                {"detail": "La solicitud ya completó el flujo de aprobación."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not es_aprobador_de_tarea(request.user, tarea):
            return Response(
                {"detail": "No puedes rechazar esta solicitud en su fase actual."},
                status=status.HTTP_403_FORBIDDEN,
            )

        motivo = (request.data.get("motivo_rechazo") or "").strip()

        if not motivo:
            return Response(
                {"detail": "El motivo de rechazo es obligatorio."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        estado_anterior = tarea.estado

        with transaction.atomic():
            AprobacionTarea.objects.create(
                tarea=tarea,
                nivel=paso_actual,
                usuario=request.user,
                accion=AprobacionTarea.Accion.RECHAZADO,
                motivo=motivo,
            )

            tarea.estado = Tarea.Estado.RECHAZADO
            tarea.paso_aprobacion = Tarea.PasoAprobacion.COMPLETADO
            tarea.aprobador = request.user
            tarea.motivo_rechazo = motivo
            tarea.fecha_respuesta = timezone.localtime(timezone.now())
            tarea.save()

        notificar_tarea(tarea)

        registrar_log(
            tarea=tarea,
            usuario=request.user,
            tipo_evento=TareaLog.TipoEvento.CAMBIO_ESTADO,
            estado_anterior=estado_anterior,
            estado_nuevo=tarea.estado,
            detalle=f"Solicitud rechazada en fase {paso_actual}. Motivo: {motivo}",
        )

        programar_correo_tarea(
            evento="SOLICITUD_RECHAZADA",
            tarea=tarea,
            usuario_destinatario=tarea.solicitante,
            mensaje=("Tu solicitud fue rechazada. " f"Motivo: {motivo}"),
        )

        return Response(TaskSerializer(tarea, context={"request": request}).data)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo, EsAsignadorDeEquipoDeTarea],
    )
    def iniciar(self, request, pk=None):

        tarea = self.get_object()

        if not tarea.activo:
            return Response(
                {"detail": "La solicitud está inactiva y no puede iniciarse."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if tarea.estado != Tarea.Estado.APROBADO:
            return Response(
                {"detail": "La tarea debe estar aprobada para iniciarse."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Validar dependencias de tarea
        pendientes_t = _tiene_dependencias_pendientes_tarea(tarea)
        if pendientes_t:
            return Response(
                {"detail": "La tarea tiene dependencias no solucionadas.", "bloqueadoras": [{"id": t.id, "asunto": t.asunto, "estado": t.estado} for t in pendientes_t]},
                status=status.HTTP_409_CONFLICT,
            )

        fecha_inicio = _parsear_fecha(request.data.get("fecha_inicio"))
        fecha_entrega = _parsear_fecha(
            request.data.get("fecha_entrega_aproximada")
        )

        if not fecha_inicio:
            return Response(
                {"detail": "La fecha de inicio es obligatoria."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not fecha_entrega:
            return Response(
                {"detail": "La fecha de entrega aproximada es obligatoria."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Normalizar y validar rango de fechas (America/Lima = TIME_ZONE)
        tz = timezone.get_current_timezone()
        if timezone.is_naive(fecha_inicio):
            fecha_inicio = timezone.make_aware(fecha_inicio, tz)
        if timezone.is_naive(fecha_entrega):
            fecha_entrega = timezone.make_aware(fecha_entrega, tz)

        from .services.tiempo_laboral import validar_fecha_laboral

        error_inicio = validar_fecha_laboral(fecha_inicio)
        if error_inicio:
            return Response(
                {"detail": f"Fecha de inicio inválida. {error_inicio}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        error_entrega = validar_fecha_laboral(fecha_entrega, incluir_fin=True)
        if error_entrega:
            return Response(
                {"detail": f"Fecha de entrega inválida. {error_entrega}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ahora = timezone.localtime(timezone.now())
        inicio_min = timezone.make_aware(
            datetime.combine(ahora.date(), time.min), tz
        )
        inicio_max = timezone.make_aware(
            datetime.combine(ahora.date() + timedelta(days=5), time(23, 59, 59)), tz
        )
        if fecha_inicio < inicio_min or fecha_inicio > inicio_max:
            return Response(
                {"detail": "La fecha de inicio debe estar entre hoy y 5 días después."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if fecha_entrega <= fecha_inicio:
            return Response(
                {"detail": "La fecha de entrega aproximada debe ser posterior a la fecha de inicio."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        prioridad_codigo = (request.data.get("prioridad") or "").strip().upper()
        if not prioridad_codigo:
            return Response(
                {"detail": "La prioridad es obligatoria."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        prioridad_obj = Prioridad.objects.filter(
            codigo=prioridad_codigo, activo=True
        ).first()
        if prioridad_obj is None:
            return Response(
                {"detail": "La prioridad indicada no es válida."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        subtareas_data = request.data.get("subtareas") or []

        if not subtareas_data:
            return Response(
                {"detail": "Debe asignar al menos una subtarea."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        equipo = tarea.equipo

        miembros_qs = excluir_no_disponibles(
            equipo.miembros.filter(
                estado=EquipoMiembro.EstadoMiembro.ACTIVO,
                usuario__is_active=True,
            ),
            prefix="usuario",
        )
        miembros_ids = set(
            miembros_qs.values_list("usuario_id", flat=True)
        )
        # líder siempre asignable si está activo y disponible
        if esta_disponible(equipo.lider):
            miembros_ids.add(equipo.lider_id)
        # sub-líder activo también ya está en miembros ACTIVO

        subtareas_crear = []
        creadas_por_indice = {}
        asignados_por_indice = {}

        for indice, item in enumerate(subtareas_data):
            descripcion = (item.get("descripcion") or "").strip()
            asignados_raw = item.get("asignados")
            if asignados_raw is None:
                asignado_unico = item.get("asignado")
                asignados_raw = [asignado_unico] if asignado_unico else []
            peso = item.get("peso") or 0

            if not isinstance(asignados_raw, (list, tuple)):
                asignados_raw = [asignados_raw]

            asignados_ids = []
            for valor in asignados_raw:
                if valor in (None, ""):
                    continue
                try:
                    uid = int(valor)
                except (TypeError, ValueError):
                    return Response(
                        {"detail": f"El usuario {valor} no es válido."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                if uid not in asignados_ids:
                    asignados_ids.append(uid)

            if not descripcion or not asignados_ids:
                continue

            for asignado_id in asignados_ids:
                if asignado_id not in miembros_ids:
                    return Response(
                        {
                            "detail": (
                                f"El usuario {asignado_id} no es miembro "
                                "del equipo."
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

            nueva = Subtarea(
                tarea=tarea,
                descripcion=descripcion,
                peso=peso,
            )
            subtareas_crear.append(nueva)
            creadas_por_indice[indice] = nueva
            asignados_por_indice[indice] = asignados_ids

        if not subtareas_crear:
            return Response(
                {"detail": "Debe asignar al menos una subtarea válida."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Validar dependencias por índice antes de crear nada
        dependencias = []
        for dep in request.data.get("dependencias") or []:
            try:
                bi = int(dep.get("bloqueada"))
                bj = int(dep.get("bloqueadora"))
            except (TypeError, ValueError, AttributeError):
                return Response(
                    {"detail": "Dependencia inválida."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if bi == bj:
                return Response(
                    {"detail": "Una subtarea no puede depender de sí misma."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if bi not in creadas_por_indice or bj not in creadas_por_indice:
                return Response(
                    {"detail": "La dependencia referencia una subtarea inválida."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            dependencias.append((bi, bj))

        # Detectar ciclos en el grafo de dependencias (aristas: subtarea -> bloqueadora)
        adj = {}
        for bi, bj in dependencias:
            adj.setdefault(bi, set()).add(bj)

        def _hay_ciclo(nodo, visitando, visitado):
            if nodo in visitando:
                return True
            if nodo in visitado:
                return False
            visitando.add(nodo)
            for vecino in adj.get(nodo, ()):
                if _hay_ciclo(vecino, visitando, visitado):
                    return True
            visitando.discard(nodo)
            visitado.add(nodo)
            return False

        visitando, visitado = set(), set()
        for nodo in list(adj):
            if _hay_ciclo(nodo, visitando, visitado):
                return Response(
                    {"detail": "Las dependencias forman un ciclo."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # Asignar código secuencial YYYYMMDD00001-001 antes de bulk_create
        if tarea.ticket:
            base_ticket = tarea.ticket
        else:
            # tarea aún sin ticket (recién creada sin save previo): generar prefix
            from django.utils import timezone as _tz
            base_ticket = _tz.localtime(_tz.now()).strftime('%Y%m%d') + '00001'
        # obtener último seq existente por tarea
        try:
            ultimo = Subtarea.objects.filter(tarea=tarea).order_by('-codigo').values_list('codigo', flat=True).first()
            if ultimo and '-' in ultimo:
                try:
                    start_seq = int(ultimo.split('-')[-1]) + 1
                except ValueError:
                    start_seq = 1
            else:
                start_seq = Subtarea.objects.filter(tarea=tarea).count() + 1
        except Exception:
            start_seq = 1
        for idx, st in enumerate(subtareas_crear):
            st.codigo = f"{base_ticket}-{(start_seq + idx):03d}"

        Subtarea.objects.bulk_create(subtareas_crear)

        codigos = [s.codigo for s in subtareas_crear]
        creadas_db = {
            s.codigo: s
            for s in Subtarea.objects.filter(tarea=tarea, codigo__in=codigos)
        }

        AsignacionSubtarea = Subtarea.asignados.through
        asignaciones_crear = []
        for indice, nueva in creadas_por_indice.items():
            creada = creadas_db.get(nueva.codigo)
            if not creada:
                continue
            for usuario_id in asignados_por_indice.get(indice, []):
                asignaciones_crear.append(
                    AsignacionSubtarea(
                        subtarea_id=creada.id,
                        user_id=usuario_id,
                    )
                )
        if asignaciones_crear:
            AsignacionSubtarea.objects.bulk_create(asignaciones_crear)

        if dependencias:
            from .models import DependenciaSubtarea
            for bi, bj in dependencias:
                bloqueada = creadas_db.get(creadas_por_indice[bi].codigo)
                bloqueadora = creadas_db.get(creadas_por_indice[bj].codigo)
                if not bloqueada or not bloqueadora:
                    continue
                DependenciaSubtarea.objects.get_or_create(
                    bloqueada=bloqueada,
                    bloqueadora=bloqueadora,
                )

        prioridad_anterior = tarea.prioridad
        tarea.prioridad = prioridad_obj
        registrar_log(
            tarea=tarea,
            usuario=request.user,
            tipo_evento=TareaLog.TipoEvento.CAMBIO_PRIORIDAD,
            detalle=(
                f"Prioridad definida en iniciar tarea: "
                f"{getattr(prioridad_anterior, 'nombre', '-')} → "
                f"{prioridad_obj.nombre}."
            ),
        )

        estado_anterior = tarea.estado

        # Inicio programado: si fecha_inicio futura, queda en APROBADO hasta worker APScheduler
        ahora = timezone.localtime(timezone.now())
        if timezone.is_naive(fecha_inicio):
            fecha_inicio = timezone.make_aware(fecha_inicio, timezone.get_current_timezone())
        if timezone.is_naive(fecha_entrega):
            fecha_entrega = timezone.make_aware(fecha_entrega, timezone.get_current_timezone())
        if fecha_inicio > ahora:
            # validar que respete horario laboral para el disparo
            from .services.tiempo_laboral import esta_en_jornada
            # guarda programada y no activa todavía
            tarea.fecha_inicio = fecha_inicio
            tarea.fecha_entrega_aproximada = fecha_entrega
            # permanece APROBADO, worker la pasará a EN_DESARROLLO cuando llegue la hora y esté en jornada
            tarea.save(update_fields=["fecha_inicio", "fecha_entrega_aproximada", "prioridad"])
            registrar_log(
                tarea=tarea,
                usuario=request.user,
                tipo_evento=TareaLog.TipoEvento.INICIO,
                estado_anterior=estado_anterior,
                estado_nuevo=tarea.estado,
                detalle=(
                    f"Solicitud programada. Inicio programado: {fecha_inicio.isoformat()}. "
                    f"Entrega aproximada: {fecha_entrega.isoformat()}. "
                    f"Quedará en APROBADO hasta las {fecha_inicio.isoformat()} (solo en horario laboral)."
                ),
            )
            return Response(TaskSerializer(tarea, context={"request": request}).data)

        tarea.estado = Tarea.Estado.EN_DESARROLLO
        tarea.fecha_inicio = fecha_inicio
        tarea.fecha_entrega_aproximada = fecha_entrega
        tarea.save()

        notificar_tarea(tarea)

        registrar_log(
            tarea=tarea,
            usuario=request.user,
            tipo_evento=TareaLog.TipoEvento.INICIO,
            estado_anterior=estado_anterior,
            estado_nuevo=tarea.estado,
            detalle=(
                f"Tarea iniciada. "
                f"Inicio: {fecha_inicio.isoformat()}. "
                f"Entrega aproximada: {fecha_entrega.isoformat()}."
            ),
        )

        return Response(TaskSerializer(tarea, context={"request": request}).data)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo, EsAsignadorDeEquipoDeTarea],
        url_path="prioridad",
    )
    def cambiar_prioridad(self, request, pk=None):
        tarea = self.get_object()
        if not tarea.activo:
            return Response(
                {"detail": "No se puede cambiar la prioridad de una solicitud inactiva."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        codigo = (request.data.get("prioridad") or "").strip().upper()
        if not codigo:
            return Response(
                {"detail": "La prioridad es obligatoria."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        prioridad_obj = Prioridad.objects.filter(
            codigo=codigo, activo=True
        ).first()
        if prioridad_obj is None:
            return Response(
                {"detail": "La prioridad indicada no es válida."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        anterior = tarea.prioridad
        if anterior and anterior.pk == prioridad_obj.pk:
            return Response(
                {"detail": "La prioridad no presenta cambios."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        tarea.prioridad = prioridad_obj
        tarea.save(update_fields=["prioridad"])
        registrar_log(
            tarea=tarea,
            usuario=request.user,
            tipo_evento=TareaLog.TipoEvento.CAMBIO_PRIORIDAD,
            detalle=(
                f"Prioridad actualizada: "
                f"{getattr(anterior, 'nombre', '-')} → {prioridad_obj.nombre}."
            ),
        )
        notificar_tarea(tarea)
        return Response(
            TaskSerializer(tarea, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo, EsAsignadorDeEquipoDeTarea],
        url_path=r"subtareas/(?P<subtarea_id>[^/.]+)/reabrir",
    )
    def reabrir_subtarea(self, request, pk=None, subtarea_id=None):
        tarea = self.get_object()
        subtarea = get_object_or_404(Subtarea, id=subtarea_id, tarea=tarea)
        motivo = request.data.get("motivo") or request.data.get("motivo_reapertura") or ""

        try:
            subtarea = reabrir_subtarea_service(
                tarea,
                subtarea,
                request.user,
                motivo,
            )
        except ReaperturaSubtareaInvalida as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            SubtareaSerializer(subtarea).data,
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo, EsAsignadorDeEquipoDeTarea],
    )
    def agregar_subtarea(self, request, pk=None):

        tarea = self.get_object()

        if not tarea.activo or tarea.estado not in (
            Tarea.Estado.APROBADO,
            Tarea.Estado.EN_DESARROLLO,
            Tarea.Estado.STAND_BY,
        ):
            return Response(
                {
                    "detail": (
                        "Solo se pueden agregar subtareas a solicitudes "
                        "aprobadas, en desarrollo o en pausa."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        descripcion = (request.data.get("descripcion") or "").strip()
        asignados_raw = request.data.get("asignados")
        if asignados_raw is None:
            asignado_unico = request.data.get("asignado")
            asignados_raw = [asignado_unico] if asignado_unico else []
        if not isinstance(asignados_raw, (list, tuple)):
            asignados_raw = [asignados_raw]
        peso = request.data.get("peso") or 0

        if not descripcion:
            return Response(
                {"detail": "La descripción de la subtarea es obligatoria."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        asignados_ids = []
        for valor in asignados_raw:
            if valor in (None, ""):
                continue
            try:
                uid = int(valor)
            except (TypeError, ValueError):
                return Response(
                    {"detail": "El usuario asignado no es válido."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if uid not in asignados_ids:
                asignados_ids.append(uid)

        if not asignados_ids:
            return Response(
                {"detail": "Debe indicar al menos un usuario asignado."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        equipo = tarea.equipo

        miembros_qs = excluir_no_disponibles(
            equipo.miembros.filter(
                estado=EquipoMiembro.EstadoMiembro.ACTIVO,
                usuario__is_active=True,
            ),
            prefix="usuario",
        )
        miembros_ids = set(
            miembros_qs.values_list("usuario_id", flat=True)
        )
        if esta_disponible(equipo.lider):
            miembros_ids.add(equipo.lider_id)

        for asignado_id in asignados_ids:
            if asignado_id not in miembros_ids:
                return Response(
                    {"detail": f"El usuario {asignado_id} no es miembro activo del equipo."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        subtarea = Subtarea.objects.create(
            tarea=tarea,
            descripcion=descripcion,
            peso=peso,
        )
        subtarea.asignados.set(asignados_ids)
        _recalcular_progreso_tarea(tarea)
        tarea.save(update_fields=["progreso"])

        return Response(
            SubtareaSerializer(subtarea).data,
            status=status.HTTP_201_CREATED,
        )


    @action(
        detail=True,
        methods=["get"],
        permission_classes=[IsAuthenticatedActivo],
        url_path="contador",
    )
    def contador(self, request, pk=None):
        tarea = self.get_object()
        from .services.tiempo_laboral import obtener_contador_tarea
        resp = Response(obtener_contador_tarea(tarea))
        resp["Cache-Control"] = "no-store, max-age=0"
        return resp

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[IsAuthenticatedActivo],
        url_path="logs",
    )
    def logs(self, request, pk=None):
        tarea = self.get_object()

        # Todos los usuarios autorizados (incluido el cliente solicitante)
        # ven el mismo historial completo de la solicitud.
        qs = (
            TareaLog.objects
            .filter(tarea=tarea)
            .select_related("usuario", "subtarea")
            .order_by("-fecha", "-id")
        )

        # Filtro opcional por subtarea.
        subtarea_id = request.query_params.get("subtarea")

        if subtarea_id:
            try:
                qs = qs.filter(subtarea_id=int(subtarea_id))
            except ValueError:
                pass

        # Últimos 200 registros.
        logs = qs[:200]

        data = [
            {
                "id": l.id,
                "tipo_evento": l.tipo_evento,
                "estado_anterior": l.estado_anterior,
                "estado_nuevo": l.estado_nuevo,
                "fecha": l.fecha.isoformat() if l.fecha else None,
                "detalle": l.detalle,
                "usuario": (
                    f"{l.usuario.nombres} {l.usuario.apellidos}"
                    if l.usuario else None
                ),
                "usuario_id": l.usuario_id,
                "subtarea_id": l.subtarea_id,
                "subtarea_codigo": (
                    l.subtarea.codigo if l.subtarea else None
                ),
                "subtarea_descripcion": (
                    l.subtarea.descripcion if l.subtarea else None
                ),
            }
            for l in logs
        ]

        return Response(data)


    @action(
        detail=True,
        methods=["get"],
        permission_classes=[IsAuthenticatedActivo],
        url_path="archivos-zip",
    )
    def archivos_zip(self, request, pk=None):
        tarea = self.get_object()

        archivos = list(tarea.archivos.all())
        if not archivos:
            return Response(
                {"detail": "La tarea no tiene archivos adjuntos."},
                status=status.HTTP_404_NOT_FOUND,
            )

        buffer = io.BytesIO()
        usados = set()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            for a in archivos:
                if not a.archivo:
                    continue
                nombre = nombre_seguro(
                    a.nombre or os.path.basename(a.archivo.name)
                )
                base, ext = os.path.splitext(nombre)
                final = nombre
                i = 1
                while final in usados:
                    final = f"{base}_{i}{ext}"
                    i += 1
                usados.add(final)
                try:
                    with a.archivo.open("rb") as fh:
                        zf.writestr(final, fh.read())
                except (FileNotFoundError, OSError):
                    continue

        buffer.seek(0)
        respuesta = HttpResponse(buffer.getvalue(), content_type="application/zip")
        respuesta["Content-Disposition"] = (
            f'attachment; filename="adjuntos-{tarea.ticket or tarea.id}.zip"'
        )
        respuesta["X-Content-Type-Options"] = "nosniff"
        return respuesta

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[IsAuthenticatedActivo],
        url_path=r"archivos/(?P<archivo_id>[^/.]+)/descargar",
    )
    def descargar_archivo(self, request, pk=None, archivo_id=None):
        """Descarga autenticada de un adjunto, sin exponer /media."""
        tarea = self.get_object()
        archivo = get_object_or_404(
            ArchivoTarea,
            id=archivo_id,
            tarea=tarea,
        )

        if not archivo.archivo:
            return Response(
                {"detail": "El archivo no está disponible."},
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            manejador = archivo.archivo.open("rb")
        except (FileNotFoundError, OSError):
            return Response(
                {"detail": "El archivo no está disponible."},
                status=status.HTTP_404_NOT_FOUND,
            )

        nombre = nombre_seguro(
            archivo.nombre or os.path.basename(archivo.archivo.name)
        )
        respuesta = FileResponse(
            manejador,
            as_attachment=True,
            filename=nombre,
            content_type="application/octet-stream",
        )
        respuesta["X-Content-Type-Options"] = "nosniff"
        return respuesta

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[IsAuthenticatedActivo],
        url_path="cierres",
    )
    def cierres(self, request, pk=None):
        tarea = self.get_object()
        cierres = (
            tarea.cierres.select_related("autor")
            .prefetch_related("archivos")
            .order_by("fecha_creacion", "id")
        )
        return Response(CierreTareaSerializer(cierres, many=True).data)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo, PuedeCerrarTarea],
        url_path="cierre",
    )
    def cierre(self, request, pk=None):
        tarea = self.get_object()
        contenido = request.data.get("contenido") or request.data.get("texto") or ""
        archivos = (
            request.FILES.getlist("archivos")
            or request.FILES.getlist("archivo")
        )

        try:
            cierre = registrar_cierre(tarea, request.user, contenido, archivos)
        except CierreInvalido as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except ValidationError as exc:
            return Response(
                exc.detail,
                status=status.HTTP_400_BAD_REQUEST,
            )

        tarea.refresh_from_db()

        programar_correo_tarea(
            evento="SOLICITUD_FINALIZADA",
            tarea=tarea,
            usuario_destinatario=tarea.solicitante,
            mensaje=(
                "Tu solicitud fue solucionada. Puedes confirmarla o reabrirla "
                "desde el detalle de la solicitud."
            ),
        )

        return Response(
            {
                **TaskSerializer(tarea, context={"request": request}).data,
                "solicitud_resuelta": True,
                "cierre": CierreTareaSerializer(cierre).data,
            },
            status=status.HTTP_201_CREATED,
        )

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[IsAuthenticatedActivo],
        url_path=r"cierres/(?P<cierre_id>[^/.]+)/archivos/(?P<archivo_id>[^/.]+)/descargar",
    )
    def descargar_archivo_cierre(self, request, pk=None, cierre_id=None, archivo_id=None):
        tarea = self.get_object()
        cierre = get_object_or_404(CierreTarea, id=cierre_id, tarea=tarea)
        archivo = get_object_or_404(
            ArchivoCierre,
            id=archivo_id,
            cierre=cierre,
        )

        if not archivo.archivo:
            return Response(
                {"detail": "El archivo no está disponible."},
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            manejador = archivo.archivo.open("rb")
        except (FileNotFoundError, OSError):
            return Response(
                {"detail": "El archivo no está disponible."},
                status=status.HTTP_404_NOT_FOUND,
            )

        nombre = nombre_seguro(
            archivo.nombre or os.path.basename(archivo.archivo.name)
        )
        respuesta = FileResponse(
            manejador,
            as_attachment=True,
            filename=nombre,
            content_type="application/octet-stream",
        )
        respuesta["X-Content-Type-Options"] = "nosniff"
        return respuesta

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo, EsSolicitanteDeTarea],
        url_path="informacion-adicional",
    )
    def informacion_adicional(self, request, pk=None):
        tarea = self.get_object()
        detalle = request.data.get("detalle") or request.data.get("informacion") or ""
        archivos = (
            request.FILES.getlist("archivos")
            or request.FILES.getlist("archivo")
        )

        try:
            agregar_informacion(tarea, request.user, detalle, archivos)
        except InformacionInvalida as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        tarea.refresh_from_db()
        return Response(
            TaskSerializer(tarea, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[IsAuthenticatedActivo],
        url_path="informacion-cliente",
    )
    def informacion_cliente(self, request, pk=None):
        tarea = self.get_object()

        logs = (
            TareaLog.objects.filter(
                tarea=tarea,
                tipo_evento=TareaLog.TipoEvento.INFORMACION_ADICIONAL,
            )
            .select_related("usuario")
            .prefetch_related("archivos_informacion")
            .order_by("fecha", "id")
        )

        def archivo_data(archivo):
            return {
                "id": archivo.id,
                "nombre": archivo.nombre,
                "url": (
                    f"/api/tasks/tasks/{tarea.id}/archivos/"
                    f"{archivo.id}/descargar/"
                    if archivo.archivo
                    else None
                ),
                "fecha_subida": (
                    archivo.fecha_subida.isoformat()
                    if archivo.fecha_subida
                    else None
                ),
                "subido_por": (
                    f"{archivo.subido_por.nombres} {archivo.subido_por.apellidos}".strip()
                    if archivo.subido_por
                    else None
                ),
            }

        data = []
        for log in logs:
            archivos = list(log.archivos_informacion.all())

            # Compatibilidad con entradas antiguas que guardaban los nombres
            # de archivo dentro del texto del log.
            if not archivos and "Archivos adjuntos: " in (log.detalle or ""):
                nombres = [
                    nombre.strip()
                    for nombre in log.detalle.split("Archivos adjuntos: ", 1)[1].split(",")
                    if nombre.strip()
                ]
                archivos = list(
                    ArchivoTarea.objects.filter(
                        tarea=tarea,
                        subido_por=log.usuario,
                        nombre__in=nombres,
                    ).order_by("fecha_subida", "id")
                )

            data.append({
                "id": log.id,
                "fecha": log.fecha.isoformat() if log.fecha else None,
                "usuario": (
                    f"{log.usuario.nombres} {log.usuario.apellidos}".strip()
                    if log.usuario
                    else None
                ),
                "usuario_id": log.usuario_id,
                "detalle": log.detalle,
                "archivos": [archivo_data(archivo) for archivo in archivos],
            })

        return Response(data)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo, EsSolicitanteDeTarea],
        url_path="confirmar-solucion",
    )
    def confirmar_solucion(self, request, pk=None):
        tarea = self.get_object()

        try:
            tarea = confirmar_solucion_cliente(tarea, request.user)
        except ConfirmacionInvalida as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        programar_correo_equipo(
            evento="SOLICITUD_CONFIRMADA",
            tarea=tarea,
            mensaje="El cliente confirmó que la solución fue satisfactoria. SOLICITUD CERRADA",
        )

        return Response(
            TaskSerializer(tarea, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo, EsSolicitanteDeTarea],
        url_path="reabrir",
    )
    def reabrir(self, request, pk=None):
        tarea = self.get_object()
        motivo = request.data.get("motivo") or request.data.get("motivo_reapertura") or ""

        try:
            tarea = reabrir_tarea(tarea, request.user, motivo)
        except ConfirmacionInvalida as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        programar_correo_equipo(
            evento="EQUIPO_NUEVA_SOLICITUD",
            tarea=tarea,
            mensaje=(
                "El cliente solicitó reabrir la solicitud. "
                f"Motivo: {motivo}. Pendiente de aprobación del equipo."
            ),
        )

        return Response(
            TaskSerializer(tarea, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["get", "post"],
        permission_classes=[IsAuthenticatedActivo],
        url_path="reaperturas",
    )
    def reaperturas(self, request, pk=None):
        tarea = self.get_object()

        if request.method == "GET":
            reaperturas = listar_reaperturas(tarea)
            return Response(
                ReaperturaSerializer(
                    reaperturas,
                    many=True,
                    context={"request": request},
                ).data
            )

        serializer = CrearReaperturaSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            reapertura = crear_reapertura(
                tarea,
                request.user,
                serializer.validated_data.get("motivo_reapertura"),
                imagen=serializer.validated_data.get("imagen_adjunto"),
            )
        except ReaperturaInvalida as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            ReaperturaSerializer(
                reapertura,
                context={"request": request},
            ).data,
            status=status.HTTP_201_CREATED,
        )

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[IsAuthenticatedActivo],
        url_path=r"reaperturas/(?P<reapertura_id>[^/.]+)/imagen",
    )
    def imagen_reapertura(self, request, pk=None, reapertura_id=None):
        tarea = get_object_or_404(Tarea, pk=pk)
        reapertura = get_object_or_404(
            Reapertura.objects.select_related("tarea"),
            id=reapertura_id,
            tarea_original=tarea,
        )

        if not (
            puede_observar_tarea(request.user, tarea)
            or puede_observar_tarea(request.user, reapertura.tarea)
        ):
            return Response(
                {"detail": "No tienes permiso para ver esta imagen."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if not reapertura.imagen_adjunto:
            return Response(
                {"detail": "La reapertura no tiene imagen adjunta."},
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            manejador = reapertura.imagen_adjunto.open("rb")
        except (FileNotFoundError, OSError):
            return Response(
                {"detail": "La imagen no está disponible."},
                status=status.HTTP_404_NOT_FOUND,
            )

        nombre = nombre_seguro(
            os.path.basename(reapertura.imagen_adjunto.name),
            defecto="imagen",
        )
        respuesta = FileResponse(
            manejador,
            as_attachment=False,
            filename=nombre,
        )
        respuesta["X-Content-Type-Options"] = "nosniff"
        return respuesta

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo],
        url_path="aprobar-reapertura",
    )
    def aprobar_reapertura(self, request, pk=None):
        tarea = self.get_object()

        if not puede_resolver_reapertura(request.user, tarea):
            return Response(
                {"detail": "No puedes aprobar la reapertura de esta solicitud."},
                status=status.HTTP_403_FORBIDDEN,
            )

        fecha_entrega = _parsear_fecha(
            request.data.get("fecha_entrega_aproximada")
        )
        plazo_dias = request.data.get("plazo_dias")

        if fecha_entrega is not None:
            from .services.tiempo_laboral import (
                contar_dias_habiles,
                sumar_dias_habiles,
                validar_fecha_laboral,
            )

            tz = timezone.get_current_timezone()

            if timezone.is_naive(fecha_entrega):
                fecha_entrega = timezone.make_aware(fecha_entrega, tz)

            ahora = timezone.localtime(timezone.now())

            if fecha_entrega <= ahora:
                return Response(
                    {"detail": "La fecha de entrega debe ser futura."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            error_fecha = validar_fecha_laboral(
                fecha_entrega,
                incluir_fin=True,
            )
            if error_fecha:
                return Response(
                    {
                        "detail": (
                            f"Fecha de entrega inválida. {error_fecha}"
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            fecha_maxima = sumar_dias_habiles(ahora, 5).replace(
                hour=23,
                minute=59,
                second=59,
                microsecond=0,
            )
            if fecha_entrega > fecha_maxima:
                return Response(
                    {
                        "detail": (
                            "La fecha de entrega debe estar dentro de los "
                            "próximos 5 días hábiles."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            plazo_dias = contar_dias_habiles(ahora, fecha_entrega)

            if plazo_dias < 1:
                return Response(
                    {
                        "detail": (
                            "La fecha de entrega debe ser al menos 1 día "
                            "hábil posterior."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        try:
            tarea = aprobar_reapertura(
                tarea,
                request.user,
                plazo_dias,
                subtareas_nuevas=request.data.get("subtareas") or [],
                subtareas_reactivar=request.data.get("subtareas_reactivar") or [],
                fecha_entrega_aproximada=fecha_entrega,
            )
        except ConfirmacionInvalida as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        programar_correo_tarea(
            evento="SOLICITUD_REABIERTA",
            tarea=tarea,
            usuario_destinatario=tarea.solicitante,
            mensaje=(
                "El equipo aprobó la reapertura de tu solicitud. "
                f"Nuevo plazo: {tarea.plazo_reapertura_dias} día(s) hábil(es)."
            ),
        )

        return Response(
            TaskSerializer(tarea, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo],
        url_path="rechazar-reapertura",
    )
    def rechazar_reapertura(self, request, pk=None):
        tarea = self.get_object()

        if not puede_resolver_reapertura(request.user, tarea):
            return Response(
                {"detail": "No puedes rechazar la reapertura de esta solicitud."},
                status=status.HTTP_403_FORBIDDEN,
            )

        motivo = (
            request.data.get("motivo_rechazo")
            or request.data.get("motivo")
            or ""
        )

        try:
            tarea = rechazar_reapertura(tarea, request.user, motivo)
        except ConfirmacionInvalida as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        programar_correo_tarea(
            evento="SOLICITUD_RECHAZADA",
            tarea=tarea,
            usuario_destinatario=tarea.solicitante,
            mensaje=f"El equipo rechazó la reapertura. Motivo: {motivo}",
        )

        return Response(
            TaskSerializer(tarea, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[IsAuthenticatedActivo, EsSolicitanteDeTarea],
        url_path="constancia",
    )
    def constancia(self, request, pk=None):
        tarea = self.get_object()
        pdf = generar_constancia_pdf(tarea)
        respuesta = HttpResponse(pdf, content_type="application/pdf")
        respuesta["Content-Disposition"] = (
            f'attachment; filename="constancia-{tarea.ticket or tarea.id}.pdf"'
        )
        return respuesta


    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo],
        url_path=r"subtareas/(?P<subtarea_id>[^/.]+)/empezar",
    )
    def empezar_subtarea(self, request, pk=None, subtarea_id=None):
        tarea = self.get_object()

        if not tarea.activo or tarea.estado not in (
            Tarea.Estado.APROBADO,
            Tarea.Estado.EN_DESARROLLO,
        ):
            return Response(
                {
                    "detail": (
                        "La solicitud debe estar aprobada o en desarrollo "
                        "para iniciar subtareas."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        subtarea = get_object_or_404(
            Subtarea,
            id=subtarea_id,
            tarea=tarea
        )

        # Administrador no puede empezar subtareas
        if es_administrador(request.user):
            return Response(
                {
                    "detail": "Los administradores no pueden empezar subtareas."
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        # Verificar que pertenece al equipo
        is_member = (
            tarea.equipo.lider_id == request.user.id
            or tarea.equipo.miembros.filter(
                usuario=request.user,
                estado=EquipoMiembro.EstadoMiembro.ACTIVO
            ).exists()
        )

        if not is_member:
            return Response(
                {
                    "detail": "No perteneces al equipo de esta solicitud."
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        # Cualquier usuario asignado puede empezar
        if not subtarea.asignados.filter(pk=request.user.pk).exists():
            return Response(
                {
                    "detail": "Solo un usuario asignado puede empezar esta subtarea."
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        # Solo se puede empezar desde EN_ESPERA
        if subtarea.estado != Subtarea.Estado.EN_ESPERA:
            return Response(
                {
                    "detail": "La subtarea no está en espera."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Validar dependencias
        pendientes = _tiene_dependencias_pendientes_subtarea(subtarea)
        if pendientes:
            return Response(
                {"detail": "La subtarea tiene dependencias no solucionadas.", "bloqueadoras": [{"id": s.id, "descripcion": s.descripcion, "estado": s.estado} for s in pendientes]},
                status=status.HTTP_409_CONFLICT,
            )

        if subtarea.estado == Subtarea.Estado.STAND_BY:
            return Response({"detail": "La subtarea está en pausa (STAND_BY). Debe reanudarla primero."}, status=status.HTTP_400_BAD_REQUEST)

        # Cambiar estado - con soporte inicio anticipado que amplía SLA y promueve tarea
        estado_anterior = subtarea.estado
        ahora = timezone.localtime(timezone.now())

        with transaction.atomic():
            subtarea.estado = Subtarea.Estado.EN_DESARROLLO
            subtarea.fecha_inicio = ahora
            subtarea.save(update_fields=["estado", "fecha_inicio"])

            registrar_log(
                tarea=tarea,
                subtarea=subtarea,
                usuario=request.user,
                tipo_evento=TareaLog.TipoEvento.INICIO,
                estado_anterior=estado_anterior,
                estado_nuevo=subtarea.estado,
                detalle="Subtarea iniciada",
            )

            # Si tarea estaba APROBADO y la subtarea inicia antes de la fecha
            # programada, promover a EN_DESARROLLO inmediato. EN_ESPERA nunca
            # llega aquí: el guard superior exige aprobación previa.
            if tarea.estado == Tarea.Estado.APROBADO:
                tarea_actualizada = Tarea.objects.select_for_update().get(pk=tarea.pk)
                if tarea_actualizada.estado == Tarea.Estado.APROBADO:
                    # refrescar tarea para que obtener_inicio_efectivo vea el nuevo log
                    tarea.refresh_from_db()
                    # promover a EN_DESARROLLO si estaba programada a futuro o en APROBADO
                    estado_tarea_ant = tarea_actualizada.estado
                    tarea_actualizada.estado = Tarea.Estado.EN_DESARROLLO
                    tarea_actualizada.save(update_fields=["estado"])
                    # log de promoción anticipada
                    try:
                        from .services.tiempo_laboral import calcular_tiempo_extra_tarea as _calc_extra
                        tarea.refresh_from_db()
                        extra = _calc_extra(tarea_actualizada)
                        extra_s = int(extra.total_seconds()) if extra else 0
                        extra_str = f" +{extra_s}s extra anticipado" if extra_s > 0 else ""
                    except Exception:
                        extra_str = ""
                    registrar_log(
                        tarea=tarea_actualizada,
                        usuario=request.user,
                        tipo_evento=TareaLog.TipoEvento.CAMBIO_ESTADO,
                        estado_anterior=estado_tarea_ant,
                        estado_nuevo=tarea_actualizada.estado,
                        detalle=f"Solicitud promovida a EN_DESARROLLO por inicio anticipado de subtarea #{subtarea.id} a las {ahora.isoformat()}{extra_str}.",
                    )
                    tarea = tarea_actualizada

        notificar_subtarea(tarea, subtarea)
        notificar_tarea(tarea)

        return Response(
            SubtareaSerializer(subtarea).data,
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo],
        url_path=r"subtareas/(?P<subtarea_id>[^/.]+)/completar",
    )
    def completar_subtarea(self, request, pk=None, subtarea_id=None):
        tarea = self.get_object()

        if not tarea.activo or tarea.estado not in (
            Tarea.Estado.EN_DESARROLLO,
            Tarea.Estado.STAND_BY,
        ):
            return Response(
                {
                    "detail": (
                        "Solo se pueden completar subtareas de solicitudes "
                        "en desarrollo o en pausa."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        subtarea = get_object_or_404(Subtarea, id=subtarea_id, tarea=tarea)

        # Administrador no puede completar subtareas (según requerimiento base)
        if es_administrador(request.user):
            return Response(
                {"detail": "Los administradores no pueden completar subtareas."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Miembro/asignador (y también CLIENTE) solo si es de su equipo y es el asignado
        is_member = (
            tarea.equipo.lider_id == request.user.id
            or tarea.equipo.miembros.filter(
                usuario=request.user,
                estado=EquipoMiembro.EstadoMiembro.ACTIVO
            ).exists()
        )
        if not is_member:
            return Response(
                {"detail": "No perteneces al equipo de esta solicitud."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if not subtarea.asignados.filter(pk=request.user.pk).exists():
            return Response(
                {"detail": "Solo un usuario asignado puede completar esta subtarea."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if subtarea.estado == Subtarea.Estado.SOLUCIONADO:
            return Response(
                {"detail": "La subtarea ya está solucionada."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if subtarea.estado != Subtarea.Estado.EN_DESARROLLO:
            return Response(
                {"detail": "Solo se puede completar una subtarea en desarrollo. Debe iniciarla primero (EN_DESARROLLO)."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not subtarea.fecha_inicio:
            return Response(
                {"detail": "La subtarea no tiene fecha de inicio. Debe iniciarla primero."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        estado_anterior = subtarea.estado
        ahora = timezone.localtime(timezone.now())

        subtarea.estado = Subtarea.Estado.SOLUCIONADO
        subtarea.fecha_fin = ahora

        subtarea.save(
            update_fields=["estado", "fecha_fin"]
        )

        registrar_log(
            tarea=tarea,
            subtarea=subtarea,
            usuario=request.user,
            tipo_evento=TareaLog.TipoEvento.FIN,
            estado_anterior=estado_anterior,
            estado_nuevo=subtarea.estado,
            detalle="Subtarea solucionada",
        )
        cancelar_otorgamientos_pendientes(
            subtarea=subtarea,
            motivo="La subtarea fue solucionada.",
        )

        # Recalcular progreso ignorando inactivas
        _recalcular_progreso_tarea(tarea)
        subtareas_activas = list(Subtarea.objects.filter(tarea=tarea, activo=True))

        estado_tarea_anterior = tarea.estado

        # Al terminar el trabajo la solicitud permanece en EN_DESARROLLO y se
        # habilita el cierre; la finalización ocurre al registrar el cierre.
        if (
            tarea.estado == Tarea.Estado.STAND_BY
            and not any(s.estado == Subtarea.Estado.STAND_BY for s in subtareas_activas)
        ):
            tarea.estado = Tarea.Estado.EN_DESARROLLO
            tarea.motivo_standby = ""
            tarea.fecha_standby = None
            tarea.standby_por = None

        tarea.save()

        if (
            estado_tarea_anterior == Tarea.Estado.STAND_BY
            and tarea.estado == Tarea.Estado.EN_DESARROLLO
        ):
            registrar_log(
                tarea=tarea,
                usuario=request.user,
                tipo_evento=TareaLog.TipoEvento.STANDBY_FIN,
                estado_anterior=estado_tarea_anterior,
                estado_nuevo=tarea.estado,
                detalle=(
                    "Tarea reanudada al completar la última subtarea en pausa."
                ),
            )

        _notificar_reanudacion(tarea, estado_tarea_anterior)

        notificar_subtarea(tarea, subtarea)
        notificar_tarea(tarea)

        from .services.cierres import cierre_disponible as _cierre_disponible

        return Response({
            **SubtareaSerializer(subtarea).data,
            "solicitud_resuelta": False,
            "cierre_disponible": _cierre_disponible(tarea),
            "tarea_estado": tarea.estado,
            "tarea_ticket": tarea.ticket,
        })

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo],
        url_path=r"subtareas/(?P<subtarea_id>[^/.]+)/otorgamientos",
    )
    def crear_otorgamiento(self, request, pk=None, subtarea_id=None):
        tarea = self.get_object()
        subtarea = get_object_or_404(Subtarea, id=subtarea_id, tarea=tarea)
        destinatario = request.data.get("destinatario")
        if isinstance(destinatario, str) and destinatario.strip().lower() in (
            "",
            "cualquiera",
        ):
            destinatario = None
        motivo = request.data.get("motivo") or ""
        try:
            solicitud = crear_solicitud_otorgamiento(
                tarea,
                subtarea,
                request.user,
                motivo,
                destinatario_id=destinatario,
            )
        except OtorgamientoInvalido as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            SolicitudOtorgamientoSerializer(
                solicitud,
                context={"request": request},
            ).data,
            status=status.HTTP_201_CREATED,
        )

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo],
        url_path=r"otorgamientos/(?P<otorgamiento_id>[^/.]+)/aceptar",
    )
    def aceptar_otorgamiento(self, request, pk=None, otorgamiento_id=None):
        tarea = self.get_object()
        solicitud = get_object_or_404(
            SolicitudOtorgamiento,
            id=otorgamiento_id,
            tarea=tarea,
        )
        usuario_asignado_id = (
            request.data.get("usuario_id")
            or request.data.get("asignado_id")
            or request.data.get("usuario")
        )
        motivo_aceptacion = (
            request.data.get("motivo_aceptacion")
            or request.data.get("motivo")
            or ""
        )
        try:
            solicitud = resolver_otorgamiento(
                solicitud,
                request.user,
                True,
                usuario_asignado_id=usuario_asignado_id,
                motivo_aceptacion=motivo_aceptacion,
            )
        except OtorgamientoInvalido as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            SolicitudOtorgamientoSerializer(
                solicitud,
                context={"request": request},
            ).data,
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo],
        url_path=r"otorgamientos/(?P<otorgamiento_id>[^/.]+)/rechazar",
    )
    def rechazar_otorgamiento(self, request, pk=None, otorgamiento_id=None):
        tarea = self.get_object()
        solicitud = get_object_or_404(
            SolicitudOtorgamiento,
            id=otorgamiento_id,
            tarea=tarea,
        )
        motivo = (
            request.data.get("motivo_rechazo")
            or request.data.get("motivo")
            or ""
        )
        try:
            solicitud = resolver_otorgamiento(
                solicitud,
                request.user,
                False,
                motivo_rechazo=motivo,
            )
        except OtorgamientoInvalido as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            SolicitudOtorgamientoSerializer(
                solicitud,
                context={"request": request},
            ).data,
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo, EsAsignadorDeEquipoDeTarea],
        url_path=r"subtareas/(?P<subtarea_id>[^/.]+)/reasignar",
    )
    def reasignar_subtarea(self, request, pk=None, subtarea_id=None):
        tarea = self.get_object()
        subtarea = get_object_or_404(Subtarea, id=subtarea_id, tarea=tarea)
        error = _error_cambio_asignados(tarea, subtarea)
        if error:
            return error

        equipo = tarea.equipo
        miembros_activos = _miembros_asignables_ids(equipo)

        if "asignados" in request.data:
            asignados_raw = request.data.get("asignados") or []
            if not isinstance(asignados_raw, (list, tuple)):
                asignados_raw = [asignados_raw]
            nuevos_ids = []
            for valor in asignados_raw:
                try:
                    uid = int(valor)
                except (TypeError, ValueError):
                    return Response({"detail": "asignados inválido."}, status=status.HTTP_400_BAD_REQUEST)
                if uid not in nuevos_ids:
                    nuevos_ids.append(uid)
            if not nuevos_ids:
                return Response({"detail": "Debe indicar al menos un asignado."}, status=status.HTTP_400_BAD_REQUEST)
        else:
            nuevo_id = (
                request.data.get("nuevo_asignado")
                or request.data.get("nuevo_asignado_id")
                or request.data.get("asignado")
                or request.data.get("destino")
            )
            if not nuevo_id:
                return Response({"detail": "Debe indicar nuevo_asignado."}, status=status.HTTP_400_BAD_REQUEST)
            try:
                nuevo_id = int(nuevo_id)
            except (TypeError, ValueError):
                return Response({"detail": "nuevo_asignado inválido."}, status=status.HTTP_400_BAD_REQUEST)
            nuevos_ids = [nuevo_id]

        for uid in nuevos_ids:
            if uid not in miembros_activos:
                return Response(
                    {"detail": f"El usuario {uid} no es miembro activo del equipo."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        anteriores = list(subtarea.asignados.all().order_by("id"))
        if {u.id for u in anteriores} == set(nuevos_ids):
            return Response(
                {"detail": "Los asignados son los mismos que los actuales."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        subtarea.asignados.set(nuevos_ids)

        registrar_log(
            tarea=tarea,
            subtarea=subtarea,
            usuario=request.user,
            tipo_evento=TareaLog.TipoEvento.CAMBIO_ASIGNADO,
            detalle=(
                f"Subtarea reasignada: "
                f"{', '.join(u.nombres + ' ' + u.apellidos for u in anteriores) or '—'} → "
                f"{', '.join(_nombres_asignados(subtarea)) or '—'}."
            ),
        )

        return Response(SubtareaSerializer(subtarea).data, status=status.HTTP_200_OK)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo, EsAsignadorDeEquipoDeTarea],
        url_path=r"subtareas/(?P<subtarea_id>[^/.]+)/asignados/agregar",
    )
    def agregar_asignado_subtarea(self, request, pk=None, subtarea_id=None):
        tarea = self.get_object()
        subtarea = get_object_or_404(Subtarea, id=subtarea_id, tarea=tarea)
        error = _error_cambio_asignados(tarea, subtarea)
        if error:
            return error

        usuario_id = (
            request.data.get("usuario")
            or request.data.get("usuario_id")
            or request.data.get("asignado")
        )
        if not usuario_id:
            return Response(
                {"detail": "Debe indicar el usuario a agregar."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            usuario_id = int(usuario_id)
        except (TypeError, ValueError):
            return Response(
                {"detail": "El usuario no es válido."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        miembros_activos = _miembros_asignables_ids(tarea.equipo)
        if usuario_id not in miembros_activos:
            return Response(
                {"detail": f"El usuario {usuario_id} no es miembro activo disponible del equipo."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if subtarea.asignados.filter(pk=usuario_id).exists():
            return Response(
                {"detail": "El usuario ya está asignado a esta subtarea."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        subtarea.asignados.add(usuario_id)
        registrar_log(
            tarea=tarea,
            subtarea=subtarea,
            usuario=request.user,
            tipo_evento=TareaLog.TipoEvento.CAMBIO_ASIGNADO,
            detalle=(
                f"Usuario agregado a la subtarea. Asignados: "
                f"{', '.join(_nombres_asignados(subtarea)) or '—'}."
            ),
        )
        return Response(SubtareaSerializer(subtarea).data, status=status.HTTP_200_OK)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo, EsAsignadorDeEquipoDeTarea],
        url_path=r"subtareas/(?P<subtarea_id>[^/.]+)/asignados/quitar",
    )
    def quitar_asignado_subtarea(self, request, pk=None, subtarea_id=None):
        tarea = self.get_object()
        subtarea = get_object_or_404(Subtarea, id=subtarea_id, tarea=tarea)
        error = _error_cambio_asignados(tarea, subtarea)
        if error:
            return error

        usuario_id = (
            request.data.get("usuario")
            or request.data.get("usuario_id")
            or request.data.get("asignado")
        )
        if not usuario_id:
            return Response(
                {"detail": "Debe indicar el usuario a quitar."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            usuario_id = int(usuario_id)
        except (TypeError, ValueError):
            return Response(
                {"detail": "El usuario no es válido."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not subtarea.asignados.filter(pk=usuario_id).exists():
            return Response(
                {"detail": "El usuario no está asignado a esta subtarea."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if subtarea.asignados.count() <= 1:
            return Response(
                {"detail": "La subtarea debe conservar al menos un usuario asignado."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        subtarea.asignados.remove(usuario_id)
        registrar_log(
            tarea=tarea,
            subtarea=subtarea,
            usuario=request.user,
            tipo_evento=TareaLog.TipoEvento.CAMBIO_ASIGNADO,
            detalle=(
                f"Usuario quitado de la subtarea. Asignados: "
                f"{', '.join(_nombres_asignados(subtarea)) or '—'}."
            ),
        )
        return Response(SubtareaSerializer(subtarea).data, status=status.HTTP_200_OK)


    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo, EsAsignadorDeEquipoDeTarea],
        url_path=r"subtareas/(?P<subtarea_id>[^/.]+)/renombrar",
    )
    def renombrar_subtarea(self, request, pk=None, subtarea_id=None):
        tarea = self.get_object()

        if not tarea.activo:
            return Response(
                {"detail": "No se puede renombrar una subtarea de una solicitud inactiva."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        subtarea = get_object_or_404(
            Subtarea,
            id=subtarea_id,
            tarea=tarea,
        )

        # No permitir modificar subtareas inactivadas.
        if not subtarea.activo:
            return Response(
                {"detail": "No se puede renombrar una subtarea inactivada."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Solo permitir modificaciones durante el desarrollo o pausa.
        if tarea.estado not in [
            Tarea.Estado.EN_DESARROLLO,
            Tarea.Estado.STAND_BY,
        ]:
            return Response(
                {"detail": "Solo se pueden renombrar subtareas de tareas en desarrollo o en pausa."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        descripcion = (
            request.data.get("descripcion_subtarea") or ""
        ).strip()

        if not descripcion:
            return Response(
                {"detail": "El nombre de la subtarea es obligatorio."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        max_length = Subtarea._meta.get_field("descripcion").max_length

        if max_length and len(descripcion) > max_length:
            return Response(
                {"detail": f"El nombre no puede superar los {max_length} caracteres."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if descripcion == subtarea.descripcion:
            return Response(
                {"detail": "El nombre no presenta cambios."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        nombre_anterior = subtarea.descripcion

        subtarea.descripcion = descripcion
        subtarea.save(update_fields=["descripcion"])

        registrar_log(
            tarea=tarea,
            subtarea=subtarea,
            usuario=request.user,
            tipo_evento=TareaLog.TipoEvento.CAMBIO_NOMBRE_SUBTAREA,
            detalle=(
                f'Nombre de subtarea actualizado: "{nombre_anterior}" → '
                f'"{descripcion}".'
            ),
        )

        return Response(
            {
                **SubtareaSerializer(subtarea).data,
                "nombre_anterior": nombre_anterior,
                "nombre_nuevo": descripcion,
                "detail": "Nombre de la subtarea actualizado correctamente.",
            },
            status=status.HTTP_200_OK,
        )


    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo, EsAsignadorDeEquipoDeTarea],
        url_path=r"subtareas/(?P<subtarea_id>[^/.]+)/inactivar",
    )
    def inactivar_subtarea(self, request, pk=None, subtarea_id=None):
        tarea = self.get_object()

        if not tarea.activo or tarea.estado not in (
            Tarea.Estado.APROBADO,
            Tarea.Estado.EN_DESARROLLO,
            Tarea.Estado.STAND_BY,
        ):
            return Response(
                {
                    "detail": (
                        "Solo se pueden inactivar subtareas de solicitudes "
                        "abiertas."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        subtarea = get_object_or_404(Subtarea, id=subtarea_id, tarea=tarea)
        if not subtarea.activo:
            return Response({"detail": "La subtarea ya está inactivada."}, status=status.HTTP_400_BAD_REQUEST)
        if subtarea.estado == Subtarea.Estado.SOLUCIONADO:
            return Response({"detail": "No se puede inactivar una subtarea solucionada."}, status=status.HTTP_400_BAD_REQUEST)
        if tarea.estado in Tarea.ESTADOS_FINALIZADOS:
            return Response({"detail": "No se puede inactivar subtarea de tarea solucionada."}, status=status.HTTP_400_BAD_REQUEST)
        ahora = timezone.localtime(timezone.now())
        solicitud_resuelta = False
        estado_tarea_anterior = tarea.estado
        with transaction.atomic():
            subtarea.activo = False
            subtarea.fecha_inactivacion = ahora
            subtarea.inactivada_por = request.user
            subtarea.save(update_fields=["activo", "fecha_inactivacion", "inactivada_por"])
            # eliminar dependencias donde participa
            from .models import DependenciaSubtarea
            DependenciaSubtarea.objects.filter(bloqueada=subtarea).delete()
            DependenciaSubtarea.objects.filter(bloqueadora=subtarea).delete()
            registrar_log(
                tarea=tarea,
                subtarea=subtarea,
                usuario=request.user,
                tipo_evento=TareaLog.TipoEvento.CAMBIO_ESTADO,
                estado_anterior=subtarea.estado,
                estado_nuevo="INACTIVO",
                detalle=f"Subtarea inactivada por {request.user.nombres} {request.user.apellidos}",
            )
            cancelar_otorgamientos_pendientes(
                subtarea=subtarea,
                motivo="La subtarea fue inactivada.",
            )
            _recalcular_progreso_tarea(tarea)
            activas = list(Subtarea.objects.filter(tarea=tarea, activo=True))

        # Si quedan activas solucionadas la solicitud permanece EN_DESARROLLO y
        # se habilita el cierre; la finalización ocurre al registrar el cierre.
        if (
            tarea.estado == Tarea.Estado.STAND_BY
            and not any(s.estado == Subtarea.Estado.STAND_BY for s in activas)
        ):
            estado_ant = tarea.estado
            tarea.estado = Tarea.Estado.EN_DESARROLLO
            tarea.motivo_standby = ""
            tarea.fecha_standby = None
            tarea.standby_por = None
            tarea.save(update_fields=["progreso", "estado", "motivo_standby", "fecha_standby", "standby_por"])
            registrar_log(tarea=tarea, usuario=request.user, tipo_evento=TareaLog.TipoEvento.STANDBY_FIN, estado_anterior=estado_ant, estado_nuevo=tarea.estado, detalle="Tarea reanudada al inactivar última subtarea en pausa.")
        else:
            tarea.save(update_fields=["progreso"])

        _notificar_reanudacion(tarea, estado_tarea_anterior)

        notificar_subtarea(tarea, subtarea)
        notificar_tarea(tarea)

        from .services.cierres import cierre_disponible as _cierre_disponible

        return Response({
            **SubtareaSerializer(subtarea).data,
            "solicitud_resuelta": solicitud_resuelta,
            "cierre_disponible": _cierre_disponible(tarea),
            "tarea_estado": tarea.estado,
            "tarea_ticket": tarea.ticket,
        }, status=status.HTTP_200_OK)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo, EsAsignadorDeEquipoDeTarea],
        url_path=r"subtareas/(?P<subtarea_id>[^/.]+)/reactivar",
    )
    def reactivar_subtarea(self, request, pk=None, subtarea_id=None):
        tarea = self.get_object()

        if not tarea.activo or tarea.estado in (
            Tarea.Estado.CANCELADO,
            Tarea.Estado.RECHAZADO,
        ):
            return Response(
                {
                    "detail": (
                        "No se puede reactivar una subtarea de una solicitud "
                        "cancelada o rechazada."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        subtarea = get_object_or_404(Subtarea, id=subtarea_id, tarea=tarea)
        if subtarea.activo:
            return Response({"detail": "La subtarea ya está activa."}, status=status.HTTP_400_BAD_REQUEST)
        if tarea.estado in Tarea.ESTADOS_FINALIZADOS:
            return Response({"detail": "No se puede reactivar subtarea de tarea solucionada."}, status=status.HTTP_400_BAD_REQUEST)
        subtarea.activo = True
        subtarea.fecha_inactivacion = None
        subtarea.inactivada_por = None
        subtarea.save(update_fields=["activo", "fecha_inactivacion", "inactivada_por"])
        registrar_log(
            tarea=tarea, subtarea=subtarea, usuario=request.user,
            tipo_evento=TareaLog.TipoEvento.CAMBIO_ESTADO,
            estado_anterior="INACTIVO", estado_nuevo=subtarea.estado,
            detalle=f"Subtarea reactivada por {request.user.nombres} {request.user.apellidos}",
        )
        if subtarea.estado == Subtarea.Estado.EN_DESARROLLO:
            registrar_log(
                tarea=tarea,
                subtarea=subtarea,
                usuario=request.user,
                tipo_evento=TareaLog.TipoEvento.INICIO,
                estado_anterior="INACTIVO",
                estado_nuevo=subtarea.estado,
                detalle="Subtarea reactivada: nuevo intervalo de desarrollo.",
            )
        _recalcular_progreso_tarea(tarea)
        # si tarea estaba finalizada y ahora hay activa no solucionada, reabrir
        estado_tarea_anterior_reactivar = tarea.estado
        if tarea.estado in Tarea.ESTADOS_FINALIZADOS:
            tarea.estado = Tarea.Estado.EN_DESARROLLO
            tarea.fecha_solucion = None
            tarea.confirmacion_cliente = None
            tarea.fecha_limite_confirmacion = None
            tarea.fecha_confirmacion_cliente = None
            tarea.save(
                update_fields=[
                    "progreso",
                    "estado",
                    "fecha_solucion",
                    "confirmacion_cliente",
                    "fecha_limite_confirmacion",
                    "fecha_confirmacion_cliente",
                ]
            )
            registrar_log(
                tarea=tarea,
                usuario=request.user,
                tipo_evento=TareaLog.TipoEvento.CAMBIO_ESTADO,
                estado_anterior=estado_tarea_anterior_reactivar,
                estado_nuevo=tarea.estado,
                detalle=(
                    "La solicitud volvió a En desarrollo al reactivar la "
                    f"subtarea {subtarea.codigo or subtarea.id}."
                ),
            )
        else:
            tarea.save(update_fields=["progreso"])

        notificar_subtarea(tarea, subtarea)
        notificar_tarea(tarea)

        return Response(SubtareaSerializer(subtarea).data, status=status.HTTP_200_OK)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo],
        url_path=r"subtareas/(?P<subtarea_id>[^/.]+)/standby",
    )
    def standby_subtarea(self, request, pk=None, subtarea_id=None):
        tarea = self.get_object()

        if not tarea.activo or tarea.estado not in (
            Tarea.Estado.APROBADO,
            Tarea.Estado.EN_DESARROLLO,
            Tarea.Estado.STAND_BY,
        ):
            return Response(
                {
                    "detail": (
                        "Solo se pueden pausar subtareas de solicitudes "
                        "abiertas."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        subtarea = get_object_or_404(Subtarea, id=subtarea_id, tarea=tarea)
        # solo miembro/lider del equipo puede poner standby (tu r3)
        is_member = (
            tarea.equipo.lider_id == request.user.id
            or tarea.equipo.miembros.filter(
                usuario=request.user,
                estado=EquipoMiembro.EstadoMiembro.ACTIVO
            ).exists()
        )
        if not is_member:
            return Response({"detail": "No perteneces al equipo."}, status=status.HTTP_403_FORBIDDEN)
        if not subtarea.asignados.filter(pk=request.user.pk).exists() and tarea.equipo.lider_id != request.user.id:
            # lider puede pausar cualquier subtarea, miembro solo la suya
            is_lider = EquipoMiembro.objects.filter(equipo=tarea.equipo, usuario=request.user, rol_en_equipo=EquipoMiembro.RolEnEquipo.LIDER, estado=EquipoMiembro.EstadoMiembro.ACTIVO).exists() or tarea.equipo.lider_id == request.user.id
            if not is_lider:
                return Response({"detail": "Solo el asignado o el líder puede pausar."}, status=status.HTTP_403_FORBIDDEN)
        if subtarea.estado not in [Subtarea.Estado.EN_DESARROLLO, Subtarea.Estado.EN_ESPERA]:
            return Response({"detail": "Solo se puede pausar desde EN_ESPERA o EN_DESARROLLO."}, status=status.HTTP_400_BAD_REQUEST)
        motivo = (request.data.get("motivo") or request.data.get("motivo_standby") or "").strip()
        if not motivo:
            return Response({"detail": "El motivo de pausa es obligatorio."}, status=status.HTTP_400_BAD_REQUEST)
        estado_anterior = subtarea.estado
        ahora = timezone.localtime(timezone.now())

        subtarea.estado = Subtarea.Estado.STAND_BY
        subtarea.motivo_standby = motivo
        subtarea.fecha_standby = ahora
        subtarea.standby_por = request.user

        subtarea.save(
            update_fields=[
                "estado",
                "motivo_standby",
                "fecha_standby",
                "standby_por",
            ]
        )

        registrar_log(
            tarea=tarea,
            subtarea=subtarea,
            usuario=request.user,
            tipo_evento=TareaLog.TipoEvento.STANDBY_INICIO,
            estado_anterior=estado_anterior,
            estado_nuevo=Subtarea.Estado.STAND_BY,
            detalle=f"Motivo de pausa: {motivo}",
        )
        # Propagar a Tarea: si alguna subtarea en STAND_BY, Tarea pasa a STAND_BY
        if tarea.estado != Tarea.Estado.STAND_BY:

            estado_tarea_anterior = tarea.estado
            ahora = timezone.localtime(timezone.now())

            tarea.estado = Tarea.Estado.STAND_BY
            tarea.motivo_standby = (
                f"Pausa por subtarea #{subtarea.codigo}: {motivo}"
            )
            tarea.fecha_standby = ahora
            tarea.standby_por = request.user

            tarea.save(
                update_fields=[
                    "estado",
                    "motivo_standby",
                    "fecha_standby",
                    "standby_por",
                ]
            )

            registrar_log(
                tarea=tarea,
                usuario=request.user,
                tipo_evento=TareaLog.TipoEvento.STANDBY_INICIO,
                estado_anterior=estado_tarea_anterior,
                estado_nuevo=tarea.estado,
                detalle=(
                    f"Tarea pausada por la subtarea #{subtarea.codigo}. "
                    f"Motivo: {motivo}"
                ),
            )

            programar_correo_tarea(
                evento="SOLICITUD_STANDBY",
                tarea=tarea,
                usuario_destinatario=tarea.solicitante,
                mensaje=(
                    "Tu solicitud fue puesta en pausa. "
                    f"Motivo: {motivo}"
                ),
            )

        notificar_subtarea(tarea, subtarea)
        notificar_tarea(tarea)

        return Response(SubtareaSerializer(subtarea).data, status=status.HTTP_200_OK)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticatedActivo],
        url_path=r"subtareas/(?P<subtarea_id>[^/.]+)/reanudar",
    )
    def reanudar_subtarea(self, request, pk=None, subtarea_id=None):

        tarea = self.get_object()

        if not tarea.activo or tarea.estado not in (
            Tarea.Estado.APROBADO,
            Tarea.Estado.EN_DESARROLLO,
            Tarea.Estado.STAND_BY,
        ):
            return Response(
                {
                    "detail": (
                        "Solo se pueden reanudar subtareas de solicitudes "
                        "abiertas."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        subtarea = get_object_or_404(
            Subtarea,
            id=subtarea_id,
            tarea=tarea,
        )

        is_member = (
            tarea.equipo.lider_id == request.user.id
            or tarea.equipo.miembros.filter(
                usuario=request.user,
                estado=EquipoMiembro.EstadoMiembro.ACTIVO
            ).exists()
        )

        if not is_member:
            return Response(
                {"detail": "No perteneces al equipo."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if subtarea.estado != Subtarea.Estado.STAND_BY:
            return Response(
                {"detail": "La subtarea no está en STAND_BY."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Cualquier asignado o el líder
        if (
            not subtarea.asignados.filter(pk=request.user.pk).exists()
            and tarea.equipo.lider_id != request.user.id
        ):

            is_lider = EquipoMiembro.objects.filter(
                equipo=tarea.equipo,
                usuario=request.user,
                rol_en_equipo=EquipoMiembro.RolEnEquipo.LIDER,
                estado=EquipoMiembro.EstadoMiembro.ACTIVO,
            ).exists()

            if not is_lider:
                return Response(
                    {"detail": "Solo el asignado o el líder puede reanudar."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        # Validar dependencias
        pendientes = _tiene_dependencias_pendientes_subtarea(subtarea)

        if pendientes:
            return Response(
                {
                    "detail": "Dependencias pendientes.",
                    "bloqueadoras": [
                        {
                            "id": s.id,
                            "descripcion": s.descripcion,
                        }
                        for s in pendientes
                    ],
                },
                status=status.HTTP_409_CONFLICT,
            )

        # Modo al reanudar:
        #  - continuar: la fecha de entrega se amplía por el tiempo laboral en standby
        #  - nueva_fecha: se fija una nueva fecha de entrega aproximada
        #  - mantener: la fecha de entrega no cambia (el standby se descuenta)
        modo = (request.data.get("modo") or "").strip().lower()
        if not modo:
            tiene_fecha = bool(
                request.data.get("nueva_fecha_entrega")
                or request.data.get("fecha_entrega_aproximada")
            )
            modo = "nueva_fecha" if tiene_fecha else "continuar"
        if modo not in ("continuar", "nueva_fecha", "mantener"):
            return Response(
                {"detail": "Modo inválido. Use continuar, nueva_fecha o mantener."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        nueva_fecha = None
        if modo == "nueva_fecha":
            nueva_fecha_raw = (
                request.data.get("nueva_fecha_entrega")
                or request.data.get("fecha_entrega_aproximada")
            )
            nueva_fecha = _parsear_fecha(nueva_fecha_raw)
            if not nueva_fecha:
                return Response(
                    {"detail": "Indique una nueva fecha de entrega válida."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if timezone.is_naive(nueva_fecha):
                nueva_fecha = timezone.make_aware(
                    nueva_fecha, timezone.get_current_timezone()
                )
            if nueva_fecha <= timezone.now():
                return Response(
                    {"detail": "La nueva fecha de entrega debe ser futura."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if (
                tarea.fecha_entrega_aproximada
                and nueva_fecha <= tarea.fecha_entrega_aproximada
            ):
                return Response(
                    {"detail": "La nueva fecha de entrega debe ser posterior a la actual."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if tarea.fecha_inicio and nueva_fecha <= tarea.fecha_inicio:
                return Response(
                    {"detail": "La nueva fecha de entrega debe ser posterior al inicio."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        estado_tarea_anterior = tarea.estado

        with transaction.atomic():

            ahora = timezone.localtime(timezone.now())

            # ==========================================
            # AJUSTE DE FECHA DE ENTREGA SEGÚN MODO
            # ==========================================

            if modo == "nueva_fecha":
                entrega_anterior = tarea.fecha_entrega_aproximada
                tarea.fecha_entrega_aproximada = nueva_fecha
                tarea.save(update_fields=["fecha_entrega_aproximada"])
                registrar_log(
                    tarea=tarea,
                    usuario=request.user,
                    tipo_evento=TareaLog.TipoEvento.CAMBIO_ESTADO,
                    estado_anterior=tarea.estado,
                    estado_nuevo=tarea.estado,
                    detalle=(
                        f"Nueva fecha de entrega al reanudar subtarea "
                        f"#{subtarea.codigo}: "
                        f"{entrega_anterior.isoformat() if entrega_anterior else '-'} -> "
                        f"{nueva_fecha.isoformat()}."
                    ),
                )
            elif modo == "continuar":
                if subtarea.fecha_standby and tarea.fecha_entrega_aproximada:
                    from .services.tiempo_laboral import (
                        calcular_tiempo_laboral,
                        sumar_tiempo_laboral,
                    )

                    incluye = bool(tarea.incluye_sabado)
                    tiempo_perdido = calcular_tiempo_laboral(
                        subtarea.fecha_standby, ahora, incluye_sabado=incluye
                    )
                    if tiempo_perdido > timedelta(0):
                        entrega_anterior = tarea.fecha_entrega_aproximada
                        tarea.fecha_entrega_aproximada = sumar_tiempo_laboral(
                            tarea.fecha_entrega_aproximada,
                            tiempo_perdido,
                            incluye_sabado=incluye,
                        )
                        tarea.save(update_fields=["fecha_entrega_aproximada"])
                        registrar_log(
                            tarea=tarea,
                            usuario=request.user,
                            tipo_evento=TareaLog.TipoEvento.CAMBIO_ESTADO,
                            estado_anterior=tarea.estado,
                            estado_nuevo=tarea.estado,
                            detalle=(
                                f"Continuar cuenta regresiva: fecha de entrega "
                                f"ampliada por el tiempo en standby de la subtarea "
                                f"#{subtarea.codigo} "
                                f"({int(tiempo_perdido.total_seconds())}s): "
                                f"{entrega_anterior.isoformat()} -> "
                                f"{tarea.fecha_entrega_aproximada.isoformat()}."
                            ),
                        )
            # modo mantener: no se modifica la fecha de entrega

            # ==========================================
            # REANUDAR SUBTAREA (continúa cuenta regresiva)
            # ==========================================

            estado_anterior_subtarea = subtarea.estado

            subtarea.estado = Subtarea.Estado.EN_DESARROLLO
            subtarea.fecha_inicio = ahora
            subtarea.motivo_standby = ""
            subtarea.fecha_standby = None
            subtarea.standby_por = None

            subtarea.save(
                update_fields=[
                    "estado",
                    "fecha_inicio",
                    "motivo_standby",
                    "fecha_standby",
                    "standby_por",
                ]
            )

            registrar_log(
                tarea=tarea,
                subtarea=subtarea,
                usuario=request.user,
                tipo_evento=TareaLog.TipoEvento.STANDBY_FIN,
                estado_anterior=estado_anterior_subtarea,
                estado_nuevo=subtarea.estado,
                detalle=f"Subtarea reanudada (modo: {modo}).",
                standby_excluido=False,
            )

            registrar_log(
                tarea=tarea,
                subtarea=subtarea,
                usuario=request.user,
                tipo_evento=TareaLog.TipoEvento.INICIO,
                estado_anterior=estado_anterior_subtarea,
                estado_nuevo=subtarea.estado,
                detalle="Subtarea reanudada en desarrollo (continuando cuenta regresiva).",
            )

            # ==========================================
            # REANUDAR TAREA
            # ==========================================

            quedan_subtareas_en_standby = Subtarea.objects.filter(
                tarea=tarea,
                estado=Subtarea.Estado.STAND_BY,
                activo=True,
            ).exists()

            if not quedan_subtareas_en_standby:

                if tarea.estado == Tarea.Estado.STAND_BY:

                    estado_anterior_tarea = tarea.estado

                    tarea.estado = Tarea.Estado.EN_DESARROLLO
                    tarea.motivo_standby = ""
                    tarea.fecha_standby = None
                    tarea.standby_por = None

                    tarea.save(
                        update_fields=[
                            "estado",
                            "motivo_standby",
                            "fecha_standby",
                            "standby_por",
                        ]
                    )

                    registrar_log(
                        tarea=tarea,
                        usuario=request.user,
                        tipo_evento=TareaLog.TipoEvento.STANDBY_FIN,
                        estado_anterior=estado_anterior_tarea,
                        estado_nuevo=tarea.estado,
                        detalle=(
                            "Tarea reanudada. "
                            "Ya no quedan subtareas en standby."
                        ),
                    )

        _notificar_reanudacion(tarea, estado_tarea_anterior)

        notificar_subtarea(tarea, subtarea)
        notificar_tarea(tarea)

        return Response(
            SubtareaSerializer(subtarea).data,
            status=status.HTTP_200_OK,
        )
   
    @action(detail=True, methods=["post"], permission_classes=[IsAuthenticatedActivo, EsAsignadorDeEquipoDeTarea], url_path=r"subtareas/(?P<subtarea_id>[^/.]+)/dependencias")
    def agregar_dependencia_subtarea(self, request, pk=None, subtarea_id=None):
        tarea = self.get_object()
        subtarea = get_object_or_404(Subtarea, id=subtarea_id, tarea=tarea)
        bloqueadora_id = request.data.get("bloqueadora_id") or request.data.get("depende_de")
        if not bloqueadora_id:
            return Response({"detail": "Debe indicar bloqueadora_id."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            bloqueadora_id = int(bloqueadora_id)
        except (TypeError, ValueError):
            return Response({"detail": "bloqueadora_id inválido."}, status=status.HTTP_400_BAD_REQUEST)
        if bloqueadora_id == subtarea.id:
            return Response({"detail": "No puede depender de sí misma."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            bloqueadora = Subtarea.objects.get(
                id=bloqueadora_id,
                tarea=tarea,
            )
        except Subtarea.DoesNotExist:
            return Response(
                {
                    "detail": (
                        "La subtarea bloqueadora no existe "
                        "o no pertenece a esta solicitud."
                    )
                },
                status=status.HTTP_404_NOT_FOUND,
            )
        if _detecta_ciclo_subtarea(subtarea.id, bloqueadora_id):
            return Response({"detail": "Ciclo detectado."}, status=status.HTTP_400_BAD_REQUEST)
        from .models import DependenciaSubtarea
        obj, created = DependenciaSubtarea.objects.get_or_create(bloqueada=subtarea, bloqueadora_id=bloqueadora_id)
        if not created:
            return Response({"detail": "Dependencia ya existe."}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"detail": "Dependencia creada.", "bloqueada": subtarea.id, "bloqueadora": bloqueadora_id}, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["delete"], permission_classes=[IsAuthenticatedActivo, EsAsignadorDeEquipoDeTarea], url_path=r"subtareas/(?P<subtarea_id>[^/.]+)/dependencias/(?P<bloqueadora_id>[^/.]+)")
    def eliminar_dependencia_subtarea(self, request, pk=None, subtarea_id=None, bloqueadora_id=None):
        tarea = self.get_object()
        subtarea = get_object_or_404(Subtarea, id=subtarea_id, tarea=tarea)
        from .models import DependenciaSubtarea

        eliminadas, _ = DependenciaSubtarea.objects.filter(
            bloqueada=subtarea,
            bloqueadora_id=bloqueadora_id,
        ).delete()
        if not eliminadas:
            return Response(
                {"detail": "Dependencia no existe."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class TipoDiaViewSet(viewsets.ModelViewSet):
    serializer_class = TipoDiaSerializer

    def get_queryset(self):
        return (
            TipoDia.objects
            .prefetch_related("tramos")
            .order_by("orden", "nombre")
        )

    def get_permissions(self):
        permisos = [IsAuthenticatedActivo()]
        if self.action in ("create", "update", "partial_update", "destroy"):
            permisos.append(EsAdministrador())
        return permisos

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.dias.exists():
            return Response(
                {
                    "detail": (
                        "No se puede eliminar el tipo de día porque está "
                        "asignado en el calendario."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().destroy(request, *args, **kwargs)


class CalendarioDiaViewSet(viewsets.ModelViewSet):
    serializer_class = CalendarioDiaSerializer

    def get_queryset(self):
        queryset = (
            CalendarioDia.objects
            .select_related("tipo_dia")
            .prefetch_related("tipo_dia__tramos")
            .order_by("fecha")
        )
        desde = self.request.query_params.get("desde")
        hasta = self.request.query_params.get("hasta")
        if desde:
            fecha_desde = parse_date(desde)
            if fecha_desde:
                queryset = queryset.filter(fecha__gte=fecha_desde)
        if hasta:
            fecha_hasta = parse_date(hasta)
            if fecha_hasta:
                queryset = queryset.filter(fecha__lte=fecha_hasta)
        return queryset

    def get_permissions(self):
        permisos = [IsAuthenticatedActivo()]
        if self.action in (
            "create",
            "update",
            "partial_update",
            "destroy",
            "aplicar_masivo",
        ):
            permisos.append(EsAdministrador())
        return permisos

    @action(
        detail=False,
        methods=["get"],
        url_path="efectivo",
    )
    def efectivo(self, request):
        desde = parse_date(request.query_params.get("desde") or "")
        hasta = parse_date(request.query_params.get("hasta") or "")
        if not desde or not hasta:
            return Response(
                {"detail": "Debes indicar las fechas desde y hasta."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if hasta < desde:
            return Response(
                {"detail": "La fecha hasta no puede ser anterior a desde."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from .services.calendario import obtener_overrides_en_rango

        overrides = obtener_overrides_en_rango(desde, hasta)
        respuesta = [
            {
                "fecha": fecha,
                "tramos": [
                    {"hora_inicio": inicio, "hora_fin": fin}
                    for inicio, fin in tramos
                ],
            }
            for fecha, tramos in sorted(overrides.items())
        ]
        return Response(respuesta)

    @action(
        detail=False,
        methods=["post"],
        url_path="aplicar-masivo",
    )
    def aplicar_masivo(self, request):
        from .services.calendario import (
            invalidar_cache_calendario,
            recalcular_plazos_solicitudes_abiertas,
        )

        datos = request.data
        tipo_dia_id = datos.get("tipo_dia")
        if not tipo_dia_id:
            return Response(
                {"detail": "El tipo de día es obligatorio."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        tipo_dia = TipoDia.objects.filter(pk=tipo_dia_id).first()
        if tipo_dia is None:
            return Response(
                {"detail": "El tipo de día no existe."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        fecha_especifica = parse_date(str(datos.get("fecha_especifica") or ""))

        if fecha_especifica:
            inicio = fin = fecha_especifica
            objetivos = [fecha_especifica]
        else:
            inicio = parse_date(str(datos.get("fecha_inicio") or ""))
            fin = parse_date(
                str(datos.get("fecha_fin") or datos.get("fecha_inicio") or "")
            )
            if not inicio or not fin:
                return Response(
                    {"detail": "Debes indicar la fecha de inicio y fin."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if fin < inicio:
                return Response(
                    {"detail": "La fecha de fin no puede ser anterior a la fecha de inicio."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if (fin - inicio).days > 3660:
                return Response(
                    {"detail": "El rango de fechas es demasiado grande."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            dias_semana = datos.get("dias_semana")
            if not isinstance(dias_semana, list) or not dias_semana:
                return Response(
                    {"detail": "Selecciona al menos un día de la semana."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                dias_set = {int(d) for d in dias_semana}
            except (TypeError, ValueError):
                return Response(
                    {"detail": "Los días de la semana no son válidos."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if any(d < 0 or d > 6 for d in dias_set):
                return Response(
                    {"detail": "Los días de la semana deben estar entre 0 y 6."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            objetivos = []
            cursor = inicio
            while cursor <= fin:
                if cursor.weekday() in dias_set:
                    objetivos.append(cursor)
                cursor += timedelta(days=1)

        existentes = {
            dia.fecha: dia
            for dia in CalendarioDia.objects.filter(fecha__range=(inicio, fin))
        }
        feriados = set(
            Feriado.objects.filter(
                fecha__range=(inicio, fin),
            ).values_list("fecha", flat=True)
        )

        a_crear = []
        a_actualizar = []
        actualizados = 0
        omitidos_feriados = 0
        for fecha in objetivos:
            if fecha in feriados:
                omitidos_feriados += 1
            elif fecha in existentes:
                registro = existentes[fecha]
                if registro.tipo_dia_id != tipo_dia.id:
                    registro.tipo_dia = tipo_dia
                    registro.actualizado = timezone.now()
                    a_actualizar.append(registro)
                actualizados += 1
            else:
                a_crear.append(
                    CalendarioDia(fecha=fecha, tipo_dia=tipo_dia, nota="")
                )

        recalculo = {
            "plazos_aprobacion_recalculados": 0,
            "plazos_confirmacion_recalculados": 0,
            "tareas_recalculadas": 0,
        }
        if a_crear or actualizados:
            with transaction.atomic():
                if a_actualizar:
                    CalendarioDia.objects.bulk_update(
                        a_actualizar,
                        ["tipo_dia", "actualizado"],
                        batch_size=500,
                    )
                if a_crear:
                    CalendarioDia.objects.bulk_create(a_crear, batch_size=500)
                invalidar_cache_calendario()
                recalculo = recalcular_plazos_solicitudes_abiertas()

        return Response({
            "creados": len(a_crear),
            "actualizados": actualizados,
            "omitidos_feriados": omitidos_feriados,
            **recalculo,
        })


class FeriadoViewSet(viewsets.ModelViewSet):
    serializer_class = FeriadoSerializer

    def get_queryset(self):
        return Feriado.objects.all().order_by("fecha", "nombre")

    def get_permissions(self):
        permisos = [IsAuthenticatedActivo()]
        if self.action in ("create", "update", "partial_update", "destroy"):
            permisos.append(EsAdministrador())
        return permisos


class ConfiguracionAprobacionViewSet(
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):

    queryset = ConfiguracionAprobacion.objects.all()
    serializer_class = ConfiguracionAprobacionSerializer
    permission_classes = [IsAuthenticatedActivo, EsAdministrador]

    def get_object(self):
        obj = ConfiguracionAprobacion.obtener()
        self.check_object_permissions(self.request, obj)
        return obj

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[IsAuthenticatedActivo],
        url_path="publica",
    )
    def publica(self, request):
        config = ConfiguracionAprobacion.obtener()
        return Response({"max_adjunto_mb": config.max_adjunto_mb})

    def perform_update(self, serializer):
        from datetime import timedelta
        from .services.tiempo_laboral import sumar_tiempo_laboral

        with transaction.atomic():
            # Recuperar configuración anterior
            configuracion = ConfiguracionAprobacion.obtener()
            horas_anteriores = configuracion.horas_limite
            cambia_horas_limite = (
                "horas_limite" in serializer.validated_data
                and serializer.validated_data["horas_limite"] != horas_anteriores
            )

            if cambia_horas_limite:
                # Completar únicamente solicitudes antiguas que todavía no
                # tengan fecha límite registrada. Se usa el plazo anterior para
                # no alterar solicitudes ya creadas.
                pendientes = Tarea.objects.filter(
                    estado__in=Tarea.ESTADOS_EN_ESPERA,
                    activo=True,
                    fecha_limite_aprobacion__isnull=True,
                )

                tareas_actualizadas = []

                for tarea in pendientes.iterator():
                    tarea.fecha_limite_aprobacion = sumar_tiempo_laboral(
                        tarea.fecha_creacion,
                        timedelta(hours=horas_anteriores),
                    )
                    tarea.horas_limite_aprobacion_snapshot = horas_anteriores
                    tareas_actualizadas.append(tarea)

                if tareas_actualizadas:
                    Tarea.objects.bulk_update(
                        tareas_actualizadas,
                        ["fecha_limite_aprobacion", "horas_limite_aprobacion_snapshot"],
                        batch_size=200,
                    )

            # Las solicitudes ya creadas conservan sus plazos congelados; la
            # nueva configuración solo aplica a solicitudes nuevas.
            serializer.save()


class ConfiguracionCorreoViewSet(
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):

    queryset = ConfiguracionCorreo.objects.all()
    serializer_class = ConfiguracionCorreoSerializer
    permission_classes = [IsAuthenticatedActivo, EsAdministrador]

    def get_object(self):
        obj = ConfiguracionCorreo.obtener()
        self.check_object_permissions(self.request, obj)
        return obj

    @action(
        detail=True,
        methods=["post"],
        url_path="probar",
    )
    def probar(self, request, pk=None):
        destinatario = (
            request.data.get("destinatario")
            or request.data.get("email")
            or getattr(request.user, "email", "")
        )
        try:
            resultado = enviar_correo_prueba(destinatario)
        except ValueError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except RuntimeError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return Response(
            {
                "detail": "Correo de prueba enviado correctamente.",
                **resultado,
            },
            status=status.HTTP_200_OK,
        )


class TipoSolicitudViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):

    queryset = TipoSolicitud.objects.all()
    serializer_class = TipoSolicitudSerializer
    permission_classes = [IsAuthenticatedActivo]
    lookup_field = "codigo"


class PrioridadViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):

    queryset = Prioridad.objects.all()
    serializer_class = PrioridadSerializer
    permission_classes = [IsAuthenticatedActivo]
    lookup_field = "codigo"