from rest_framework import serializers
from usuarios.permissions import (
    es_administrador,
    es_equipo_propio,
    puede_crear_solicitudes,
)
from .models import ArchivoTarea, Subtarea, Tarea, ConfiguracionAprobacion, Prioridad, TipoSolicitud
from .models import ArchivoCierre, CierreTarea, ConfiguracionCorreo, Reapertura, SolicitudOtorgamiento
from .services.cierres import (
    cierre_disponible as _cierre_disponible,
    puede_cerrar as _puede_cerrar,
)
from .permissions import es_asignador_del_equipo, tiene_permiso_subcampana
from .services.cliente_acciones import (
    puede_agregar_informacion,
    puede_cancelar_cliente,
)
from .services.confirmacion import (
    max_reaperturas_cliente,
    puede_confirmar_solucion,
    puede_reabrir_solucion,
)
from .services.estado_cliente import explicar_estado_cliente
from .services.reaperturas import (
    puede_crear_reapertura,
    reaperturas_restantes,
)
from .services.rich_text import html_a_texto, sanitizar_html
from .models import CalendarioDia, Feriado, TipoDia, TramoDia

from datetime import timedelta


class TipoSolicitudSerializer(serializers.ModelSerializer):

    class Meta:
        model = TipoSolicitud
        fields = [
            "codigo",
            "nombre",
            "descripcion",
            "orden",
            "requiere_detalle",
            "activo",
        ]


class PrioridadSerializer(serializers.ModelSerializer):

    class Meta:
        model = Prioridad
        fields = [
            "codigo",
            "nombre",
            "orden",
            "color",
            "activo",
        ]


class SolicitudOtorgamientoSerializer(serializers.ModelSerializer):

    solicitante_nombre = serializers.SerializerMethodField()
    destinatario_nombre = serializers.SerializerMethodField()
    resuelto_por_nombre = serializers.SerializerMethodField()
    asignado_final_nombre = serializers.SerializerMethodField()
    es_cualquiera = serializers.SerializerMethodField()
    subtarea_codigo = serializers.SerializerMethodField()
    subtarea_descripcion = serializers.SerializerMethodField()
    puede_resolver = serializers.SerializerMethodField()

    class Meta:
        model = SolicitudOtorgamiento
        fields = [
            "id",
            "tarea",
            "subtarea",
            "subtarea_codigo",
            "subtarea_descripcion",
            "solicitante",
            "solicitante_nombre",
            "destinatario",
            "destinatario_nombre",
            "es_cualquiera",
            "motivo",
            "estado",
            "fecha_creacion",
            "fecha_resolucion",
            "resuelto_por",
            "resuelto_por_nombre",
            "asignado_final",
            "asignado_final_nombre",
            "motivo_aceptacion",
            "motivo_rechazo",
            "puede_resolver",
        ]
        read_only_fields = fields

    @staticmethod
    def _nombre(usuario):
        if not usuario:
            return None
        return f"{usuario.nombres} {usuario.apellidos}".strip()

    def get_solicitante_nombre(self, obj):
        return self._nombre(obj.solicitante)

    def get_destinatario_nombre(self, obj):
        return self._nombre(obj.destinatario)

    def get_resuelto_por_nombre(self, obj):
        return self._nombre(obj.resuelto_por)

    def get_asignado_final_nombre(self, obj):
        return self._nombre(obj.asignado_final)

    def get_es_cualquiera(self, obj):
        return obj.destinatario_id is None

    def get_subtarea_codigo(self, obj):
        return obj.subtarea.codigo if obj.subtarea_id else None

    def get_subtarea_descripcion(self, obj):
        return obj.subtarea.descripcion if obj.subtarea_id else None

    def get_puede_resolver(self, obj):
        request = self.context.get("request")
        if request is None:
            return False
        from .services.otorgamientos import puede_resolver_otorgamiento

        return puede_resolver_otorgamiento(request.user, obj)


class SubtareaSerializer(serializers.ModelSerializer):

    asignados = serializers.SerializerMethodField()
    asignados_nombres = serializers.SerializerMethodField()
    bloqueada_por = serializers.SerializerMethodField()
    tiempo_tomado_segundos = serializers.SerializerMethodField()
    tiempo_tomado_horas = serializers.SerializerMethodField()
    tiempo_tomado_formateado = serializers.SerializerMethodField()
    solicitudes_otorgamiento = serializers.SerializerMethodField()
    puede_solicitar_otorgamiento = serializers.SerializerMethodField()

    class Meta:
        model = Subtarea
        fields = [
            "id",
            "codigo",
            "tarea",
            "descripcion",
            "asignados",
            "asignados_nombres",
            "estado",
            "peso",
            "fecha_creacion",
            "fecha_inicio",
            "fecha_fin",
            "motivo_standby",
            "fecha_standby",
            "fecha_fin_standby",
            "standby_por",
            "bloqueada_por",
            "dependencias",
            "tiempo_tomado_segundos",
            "tiempo_tomado_horas",
            "tiempo_tomado_formateado",
            "solicitudes_otorgamiento",
            "puede_solicitar_otorgamiento",
            "activo",
            "fecha_inactivacion",
            "inactivada_por",
        ]
        read_only_fields = ["codigo", "motivo_standby", "fecha_standby", "fecha_fin_standby", "standby_por", "tiempo_tomado_segundos", "tiempo_tomado_horas", "tiempo_tomado_formateado", "fecha_inactivacion", "inactivada_por"]

    def get_solicitudes_otorgamiento(self, obj):
        solicitudes = [
            s for s in obj.solicitudes_otorgamiento.all()
            if s.estado == SolicitudOtorgamiento.Estado.PENDIENTE
        ]
        return SolicitudOtorgamientoSerializer(
            solicitudes,
            many=True,
            context=self.context,
        ).data

    def get_puede_solicitar_otorgamiento(self, obj):
        request = self.context.get("request")
        if request is None:
            return False
        from .services.otorgamientos import puede_solicitar_otorgamiento

        return puede_solicitar_otorgamiento(request.user, obj.tarea, obj)

    def get_bloqueada_por(self, obj):
        # lista de subtareas bloqueadoras
        deps = obj.dependencias_origen.select_related("bloqueadora").all()
        return [
            {
                "id": d.bloqueadora_id,
                "codigo": d.bloqueadora.codigo,
                "estado": d.bloqueadora.estado,
                "descripcion": d.bloqueadora.descripcion,
            }
            for d in deps
        ]

    def get_asignados(self, obj):
        usuarios = sorted(obj.asignados.all(), key=lambda u: u.id)
        return [usuario.id for usuario in usuarios]

    def get_asignados_nombres(self, obj):
        usuarios = sorted(obj.asignados.all(), key=lambda u: u.id)
        return [
            f"{usuario.nombres} {usuario.apellidos}".strip()
            for usuario in usuarios
        ]

    def _tiempo_tomado(self, obj):
        try:
            from .services.tiempo_laboral import calcular_tiempo_tomado_subtarea
            return calcular_tiempo_tomado_subtarea(obj)
        except Exception:
            return None

    def get_tiempo_tomado_segundos(self, obj):
        td = self._tiempo_tomado(obj)
        if td is None:
            return None
        # solo si está solucionada o tiene ambas fechas, si no 0
        if not obj.fecha_inicio or not obj.fecha_fin:
            return 0 if obj.estado == "SOLUCIONADO" else None
        return int(td.total_seconds())

    def get_tiempo_tomado_horas(self, obj):
        seg = self.get_tiempo_tomado_segundos(obj)
        if seg is None:
            return None
        return round(seg / 3600, 2)

    def get_tiempo_tomado_formateado(self, obj):
        seg = self.get_tiempo_tomado_segundos(obj)
        if seg is None:
            return None
        # HH:MM:SS con horas totales
        horas = seg // 3600
        minutos = (seg % 3600) // 60
        segundos = seg % 60
        return f"{horas:02d}:{minutos:02d}:{segundos:02d}"

    def validate_descripcion(self, value):
            descripcion = (value or "").strip()

            if not descripcion:
                raise serializers.ValidationError(
                    "El nombre del equipo es obligatorio."
                )

            existentes = Subtarea.objects.filter(nombre__iexact=descripcion)
            if self.instance is not None:
                existentes = existentes.exclude(pk=self.instance.pk)

            if existentes.exists():
                raise serializers.ValidationError(
                    f"Ya existe una subtarea que dice: '{descripcion}'."
                )

            return descripcion

class ArchivoTareaSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()
    subido_por_nombre = serializers.SerializerMethodField()

    class Meta:
        model = ArchivoTarea
        fields = [
            "id",
            "nombre",
            "url",
            "fecha_subida",
            "subido_por",
            "subido_por_nombre",
        ]
        read_only_fields = [
            "id",
            "nombre",
            "url",
            "fecha_subida",
            "subido_por",
            "subido_por_nombre",
        ]

    def get_url(self, obj):
        if not obj.archivo:
            return None

        # Endpoint autenticado: nunca se expone la URL pública de /media.
        return (
            f"/api/tasks/tasks/{obj.tarea_id}/archivos/{obj.id}/descargar/"
        )

    def get_subido_por_nombre(self, obj):
        if not obj.subido_por:
            return None

        return f"{obj.subido_por.nombres} {obj.subido_por.apellidos}"

class ArchivoCierreSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()
    subido_por_nombre = serializers.SerializerMethodField()

    class Meta:
        model = ArchivoCierre
        fields = [
            "id",
            "nombre",
            "url",
            "fecha_subida",
            "subido_por",
            "subido_por_nombre",
        ]
        read_only_fields = fields

    def get_url(self, obj):
        if not obj.archivo:
            return None
        return (
            f"/api/tasks/tasks/{obj.cierre.tarea_id}/cierres/"
            f"{obj.cierre_id}/archivos/{obj.id}/descargar/"
        )

    def get_subido_por_nombre(self, obj):
        if not obj.subido_por:
            return None
        return f"{obj.subido_por.nombres} {obj.subido_por.apellidos}"


class CierreTareaSerializer(serializers.ModelSerializer):
    autor_nombre = serializers.SerializerMethodField()
    archivos = ArchivoCierreSerializer(many=True, read_only=True)

    class Meta:
        model = CierreTarea
        fields = [
            "id",
            "contenido",
            "autor",
            "autor_nombre",
            "reapertura_numero",
            "fecha_creacion",
            "archivos",
        ]
        read_only_fields = fields

    def get_autor_nombre(self, obj):
        if not obj.autor:
            return None
        return f"{obj.autor.nombres} {obj.autor.apellidos}"


class ReaperturaSerializer(serializers.ModelSerializer):
    tarea_ticket = serializers.SerializerMethodField()
    tarea_asunto = serializers.SerializerMethodField()
    tarea_estado = serializers.SerializerMethodField()
    tarea_estado_nombre = serializers.SerializerMethodField()
    creado_por_nombre = serializers.SerializerMethodField()
    imagen_url = serializers.SerializerMethodField()

    class Meta:
        model = Reapertura
        fields = [
            "id",
            "tarea",
            "tarea_ticket",
            "tarea_asunto",
            "tarea_estado",
            "tarea_estado_nombre",
            "tarea_original",
            "motivo_reapertura",
            "imagen_url",
            "fecha_creacion",
            "creado_por",
            "creado_por_nombre",
        ]
        read_only_fields = fields

    def get_tarea_ticket(self, obj):
        return obj.tarea.ticket if obj.tarea_id else None

    def get_tarea_asunto(self, obj):
        return obj.tarea.asunto if obj.tarea_id else None

    def get_tarea_estado(self, obj):
        return obj.tarea.estado if obj.tarea_id else None

    def get_tarea_estado_nombre(self, obj):
        if not obj.tarea_id:
            return None
        return obj.tarea.get_estado_display()

    def get_creado_por_nombre(self, obj):
        if not obj.creado_por:
            return None
        return f"{obj.creado_por.nombres} {obj.creado_por.apellidos}".strip()

    def get_imagen_url(self, obj):
        if not obj.imagen_adjunto:
            return None
        return (
            f"/api/tasks/tasks/{obj.tarea_original_id}/reaperturas/"
            f"{obj.id}/imagen/"
        )


class CrearReaperturaSerializer(serializers.Serializer):
    motivo_reapertura = serializers.CharField(allow_blank=True, trim_whitespace=True)
    imagen_adjunto = serializers.FileField(required=False, allow_null=True)

    def validate_motivo_reapertura(self, value):
        motivo = (value or "").strip()
        if not motivo:
            raise serializers.ValidationError(
                "El motivo de reapertura es obligatorio."
            )
        return motivo


class TaskSerializer(serializers.ModelSerializer):
    tipo_solicitud = serializers.SlugRelatedField(
        slug_field="codigo",
        queryset=TipoSolicitud.objects.all(),
        required=False,
    )
    prioridad = serializers.SlugRelatedField(
        slug_field="codigo",
        queryset=Prioridad.objects.all(),
        required=False,
    )

    cliente_nombre = serializers.SerializerMethodField()
    entidad = serializers.SerializerMethodField()
    entidad_nombre = serializers.SerializerMethodField()
    campana = serializers.SerializerMethodField()
    campana_nombre = serializers.SerializerMethodField()
    subcampana_nombre = serializers.CharField(source="subcampana.nombre", read_only=True, default=None)
    # alias cliente para compat frontend que aún envía cliente
    cliente = serializers.IntegerField(write_only=True, required=False)

    equipo_nombre = serializers.CharField(
        source="equipo.nombre",
        read_only=True,
    )

    aprobador_nombre = serializers.SerializerMethodField()

    solicitante_nombre = serializers.SerializerMethodField()

    subtareas = serializers.SerializerMethodField()

    paso_aprobacion_nombre = serializers.SerializerMethodField()
    aprobaciones = serializers.SerializerMethodField()
    fecha_limite_aprobacion = serializers.SerializerMethodField()
    puedo_aprobar = serializers.SerializerMethodField()
    auto_aprobada = serializers.SerializerMethodField()

    puedo_operar = serializers.SerializerMethodField()
    puede_cancelar = serializers.SerializerMethodField()
    puede_agregar_informacion = serializers.SerializerMethodField()
    puede_confirmar_solucion = serializers.SerializerMethodField()
    puede_reabrir = serializers.SerializerMethodField()
    puede_crear_reapertura = serializers.SerializerMethodField()
    puede_volver_solicitar = serializers.SerializerMethodField()
    reaperturas_restantes = serializers.SerializerMethodField()
    reaperturas_permitidas = serializers.SerializerMethodField()
    puedo_resolver_reapertura = serializers.SerializerMethodField()
    puede_cerrar = serializers.SerializerMethodField()
    cierre_disponible = serializers.SerializerMethodField()
    tiene_cierres = serializers.SerializerMethodField()
    estado_explicado = serializers.SerializerMethodField()
    siguiente_paso = serializers.SerializerMethodField()
    motivo_demora = serializers.SerializerMethodField()
    equipo_lider_nombre = serializers.SerializerMethodField()
    tiempo_tomado_segundos = serializers.SerializerMethodField()
    tiempo_tomado_horas = serializers.SerializerMethodField()
    tiempo_tomado_formateado = serializers.SerializerMethodField()
    tiempo_neto_segundos = serializers.SerializerMethodField()
    tiempo_bruto_segundos = serializers.SerializerMethodField()
    tiempo_planificado_segundos = serializers.SerializerMethodField()
    fuera_de_tiempo = serializers.SerializerMethodField()
    archivos = ArchivoTareaSerializer(
        many=True,
        read_only=True,
    )

    class Meta:
        model = Tarea
        fields = ["id", "ticket", "asunto","tipo_solicitud", "detalle_tipo_solicitud", "descripcion", "cliente", "cliente_nombre", "entidad", "entidad_nombre", "campana", "campana_nombre", "subcampana", "subcampana_nombre", "equipo", "equipo_nombre", "aprobador", "aprobador_nombre", "solicitante", "solicitante_nombre", "estado", "paso_aprobacion", "paso_aprobacion_nombre", "aprobaciones", "puedo_aprobar", "auto_aprobada", "motivo_rechazo", "motivo_cancelacion", "motivo_standby", "fecha_standby", "fecha_fin_standby", "standby_por", "fecha_solucion", "fecha_creacion", "fecha_respuesta", "fecha_inicio", "fecha_entrega_aproximada", "incluye_sabado", "progreso", "prioridad", "subtareas", "puedo_operar", "puede_cancelar", "puede_agregar_informacion", "puede_confirmar_solucion", "puede_reabrir", "puede_crear_reapertura", "puede_volver_solicitar", "reaperturas_restantes", "reaperturas_permitidas", "puedo_resolver_reapertura", "puede_cerrar", "cierre_disponible", "tiene_cierres", "estado_explicado", "siguiente_paso", "motivo_demora", "equipo_lider_nombre", "confirmacion_cliente", "fecha_limite_confirmacion", "fecha_confirmacion_cliente", "reaperturas_cliente", "fecha_ultima_reapertura", "motivo_reapertura", "fecha_solicitud_reapertura", "plazo_reapertura_dias", "motivo_rechazo_reapertura", "tiempo_tomado_segundos", "tiempo_tomado_horas", "tiempo_tomado_formateado", "tiempo_neto_segundos", "tiempo_bruto_segundos", "tiempo_planificado_segundos", "fuera_de_tiempo", "activo", "fecha_inactivacion", "inactivada_por", "archivos", "fecha_limite_aprobacion"]
        read_only_fields = ["estado", "paso_aprobacion", "progreso", "fecha_respuesta", "fecha_inicio", "fecha_entrega_aproximada", "motivo_rechazo", "motivo_cancelacion", "aprobador", "solicitante", "ticket", "motivo_standby", "fecha_standby", "fecha_fin_standby", "standby_por", "fecha_solucion", "tiempo_tomado_segundos", "tiempo_tomado_horas", "tiempo_tomado_formateado", "tiempo_neto_segundos", "tiempo_bruto_segundos", "tiempo_planificado_segundos", "fuera_de_tiempo", "activo", "fecha_inactivacion", "inactivada_por", "confirmacion_cliente", "fecha_limite_confirmacion", "fecha_confirmacion_cliente", "reaperturas_cliente", "fecha_ultima_reapertura", "motivo_reapertura", "fecha_solicitud_reapertura", "plazo_reapertura_dias", "motivo_rechazo_reapertura"]

    def get_cliente_nombre(self, obj):
        if obj.subcampana and obj.subcampana.campana:
            return obj.subcampana.campana.nombre
        return None

    def get_entidad(self, obj):
        if obj.subcampana and obj.subcampana.campana:
            return obj.subcampana.campana.entidad_id
        return None

    def get_entidad_nombre(self, obj):
        if obj.subcampana and obj.subcampana.campana:
            entidad = getattr(obj.subcampana.campana, "entidad", None)
            return entidad.nombre if entidad else None
        return None

    def get_campana(self, obj):
        if obj.subcampana and obj.subcampana.campana:
            return obj.subcampana.campana_id
        return None

    def get_campana_nombre(self, obj):
        if obj.subcampana and obj.subcampana.campana:
            return obj.subcampana.campana.nombre
        return None

    def get_aprobador_nombre(self, obj):
        if not obj.aprobador:
            return None
        return f"{obj.aprobador.nombres} {obj.aprobador.apellidos}"

    def get_solicitante_nombre(self, obj):
        if not obj.solicitante:
            return None
        return f"{obj.solicitante.nombres} {obj.solicitante.apellidos}"

    def get_paso_aprobacion_nombre(self, obj):
        from usuarios.jerarquia import nombre_nivel
        return nombre_nivel(obj.paso_aprobacion)

    def get_aprobaciones(self, obj):
        registros = obj.aprobaciones.select_related("usuario").all()
        return [
            {
                "id": r.id,
                "nivel": r.nivel,
                "accion": r.accion,
                "usuario": r.usuario_id,
                "usuario_nombre": (
                    f"{r.usuario.nombres} {r.usuario.apellidos}"
                    if r.usuario
                    else None
                ),
                "motivo": r.motivo,
                "fecha": r.fecha.isoformat() if r.fecha else None,
            }
            for r in registros
        ]

    def get_fecha_limite_aprobacion(self, obj):
        if obj.fecha_limite_aprobacion:
            return obj.fecha_limite_aprobacion

        # Solicitudes antiguas sin fecha límite:
        # calcular usando el horario laboral configurado.
        from .services.tiempo_laboral import sumar_tiempo_laboral

        horas = (
            obj.horas_limite_aprobacion_snapshot
            or ConfiguracionAprobacion.obtener().horas_limite
        )

        return sumar_tiempo_laboral(
            obj.fecha_creacion,
            timedelta(hours=horas),
        )

    def get_puedo_aprobar(self, obj):
        request = self.context.get("request")
        if request is None:
            return False
        if obj.estado not in Tarea.ESTADOS_EN_ESPERA:
            return False
        from .permissions import es_aprobador_de_tarea
        return es_aprobador_de_tarea(request.user, obj)

    def get_auto_aprobada(self, obj):
        # Indica que la fase de aprobadores se omitió (por autoaprobación del
        # solicitante, por no tener superiores o por no haber aprobadores con
        # permiso). Se usa para mostrarla como "omitida" en la interfaz.
        if obj.paso_aprobacion == Tarea.PasoAprobacion.APROBADORES:
            return False
        return not any(
            aprobacion.nivel == Tarea.PasoAprobacion.APROBADORES
            for aprobacion in obj.aprobaciones.all()
        )

    def get_subtareas(self, obj):
        return SubtareaSerializer(
            obj.subtareas.all(),
            many=True,
            context=self.context,
        ).data

    def get_puedo_operar(self, obj):
        request = self.context.get("request")
        if request is None:
            return False
        return es_asignador_del_equipo(request.user, obj.equipo)

    def get_puede_cancelar(self, obj):
        request = self.context.get("request")
        if request is None:
            return False
        return puede_cancelar_cliente(obj, request.user)

    def get_puede_agregar_informacion(self, obj):
        request = self.context.get("request")
        if request is None:
            return False
        return puede_agregar_informacion(obj, request.user)

    def get_puede_confirmar_solucion(self, obj):
        request = self.context.get("request")
        if request is None:
            return False
        return puede_confirmar_solucion(obj, request.user)

    def get_puede_reabrir(self, obj):
        request = self.context.get("request")
        if request is None:
            return False
        return puede_reabrir_solucion(obj, request.user)

    def get_puede_crear_reapertura(self, obj):
        request = self.context.get("request")
        if request is None:
            return False
        return puede_crear_reapertura(request.user, obj)

    def get_puede_volver_solicitar(self, obj):
        request = self.context.get("request")
        if request is None:
            return False
        user = request.user
        if not getattr(user, "is_authenticated", False):
            return False
        if not getattr(user, "is_active", False):
            return False
        if obj.estado != Tarea.Estado.RECHAZADO:
            return False
        if obj.solicitante_id != user.id:
            return False
        return puede_crear_solicitudes(user)

    def get_reaperturas_restantes(self, obj):
        return reaperturas_restantes(obj)

    def get_reaperturas_permitidas(self, obj):
        return max_reaperturas_cliente(obj)

    def get_puedo_resolver_reapertura(self, obj):
        request = self.context.get("request")
        if request is None:
            return False
        if obj.estado != Tarea.Estado.REAPERTURA_PENDIENTE:
            return False
        from .permissions import puede_resolver_reapertura

        return puede_resolver_reapertura(request.user, obj)

    def get_puede_cerrar(self, obj):
        request = self.context.get("request")
        if request is None:
            return False
        return _puede_cerrar(obj, request.user)

    def get_cierre_disponible(self, obj):
        return _cierre_disponible(obj)

    def get_tiene_cierres(self, obj):
        cache = getattr(obj, "_prefetched_objects_cache", None) or {}
        if "cierres" in cache:
            return bool(cache["cierres"])
        return obj.cierres.exists()

    def _explicacion(self, obj):
        if not hasattr(obj, "_explicacion_cliente"):
            obj._explicacion_cliente = explicar_estado_cliente(obj)
        return obj._explicacion_cliente

    def get_estado_explicado(self, obj):
        return self._explicacion(obj).get("estado_explicado") or ""

    def get_siguiente_paso(self, obj):
        return self._explicacion(obj).get("siguiente_paso") or ""

    def get_motivo_demora(self, obj):
        return self._explicacion(obj).get("motivo_demora")

    def get_equipo_lider_nombre(self, obj):
        lider = getattr(getattr(obj, "equipo", None), "lider", None)
        if lider is None:
            return ""
        return f"{lider.nombres} {lider.apellidos}".strip()

    def _tiempo_tomado_tarea(self, obj):
        try:
            from .services.tiempo_laboral import calcular_tiempo_tomado_tarea, calcular_tiempo_planificado_tarea
            return calcular_tiempo_tomado_tarea(obj), calcular_tiempo_planificado_tarea(obj)
        except Exception:
            return None, None

    def get_tiempo_tomado_segundos(self, obj):
        tomado, _ = self._tiempo_tomado_tarea(obj)
        if tomado is None:
            return None
        if not obj.fecha_inicio or not obj.fecha_solucion:
            if obj.estado not in Tarea.ESTADOS_FINALIZADOS:
                return None
            segundos = int(tomado.total_seconds())
            return segundos if segundos > 0 else None
        return int(tomado.total_seconds())

    def get_tiempo_tomado_horas(self, obj):
        seg = self.get_tiempo_tomado_segundos(obj)
        if seg is None:
            return None
        return round(seg / 3600, 2)

    def get_tiempo_tomado_formateado(self, obj):
        seg = self.get_tiempo_tomado_segundos(obj)
        if seg is None:
            return None
        horas = seg // 3600
        minutos = (seg % 3600) // 60
        segundos = seg % 60
        return f"{horas:02d}:{minutos:02d}:{segundos:02d}"

    def _tiempos_neto_bruto(self, obj):
        try:
            from .services.tiempo_laboral import (
                calcular_tiempo_bruto_tarea,
                calcular_tiempo_tomado_tarea,
                calcular_tiempo_util_tarea,
            )

            if (
                obj.fecha_solucion
                and obj.estado in (
                    *Tarea.ESTADOS_FINALIZADOS,
                    Tarea.Estado.REAPERTURA_PENDIENTE,
                )
            ):
                neto = calcular_tiempo_tomado_tarea(obj)
            else:
                neto = calcular_tiempo_util_tarea(obj)
            bruto = calcular_tiempo_bruto_tarea(obj)
            return int(neto.total_seconds()), int(bruto.total_seconds())
        except Exception:
            return None, None

    def get_tiempo_neto_segundos(self, obj):
        neto, _ = self._tiempos_neto_bruto(obj)
        return neto

    def get_tiempo_bruto_segundos(self, obj):
        _, bruto = self._tiempos_neto_bruto(obj)
        return bruto

    def get_tiempo_planificado_segundos(self, obj):
        _, plan = self._tiempo_tomado_tarea(obj)
        if plan is None:
            return None
        if not obj.fecha_inicio or not obj.fecha_entrega_aproximada:
            return None
        return int(plan.total_seconds())

    def get_fuera_de_tiempo(self, obj):
        # Solo se calcula cuando el cliente lo pide (?con_retraso=1) para no
        # encarecer el listado en vistas que no lo necesitan.
        request = self.context.get("request")
        if request is None:
            return None
        valor = str(request.query_params.get("con_retraso", "")).lower()
        if valor not in ("1", "true", "yes"):
            return None
        try:
            from .services.tiempo_laboral import esta_fuera_de_tiempo_tarea
            return bool(esta_fuera_de_tiempo_tarea(obj))
        except Exception:
            return None

    def validate_descripcion(self, value):
        limpio = sanitizar_html(value)
        if not html_a_texto(limpio):
            raise serializers.ValidationError(
                "La descripción no puede estar vacía."
            )
        return limpio

    def validate(self, attrs):
        request = self.context.get("request")
        if request and request.method == "POST":
            # El solicitante no declara la prioridad: la define el receptor
            # durante la etapa de asignaciones (iniciar tarea).
            attrs.pop("prioridad", None)
            # CLIENTE no puede setear estado/progreso/aprobador manualmente
            if (
                "estado" in self.initial_data
                and self.initial_data.get("estado")
                not in Tarea.ESTADOS_EN_ESPERA
            ):
                raise serializers.ValidationError({"estado": "No puede definir el estado al crear."})
            # subcampana es obligatoria ahora (cliente derivado)
            subcampana = attrs.get("subcampana") or self.initial_data.get("subcampana")
            if not subcampana:
                raise serializers.ValidationError({"subcampana": "La subcampaña es obligatoria."})
            # resolver id -> objeto
            from entidades.models import SubCampana
            subcampana_obj = None
            try:
                if isinstance(subcampana, int):
                    subcampana_obj = SubCampana.objects.select_related(
                        "campana",
                        "campana__entidad",
                    ).get(id=subcampana)
                elif hasattr(subcampana, "campana"):
                    subcampana_obj = subcampana
                else:
                    subcampana_obj = SubCampana.objects.select_related(
                        "campana",
                        "campana__entidad",
                    ).get(id=int(subcampana))
            except Exception:
                subcampana_obj = None
            # Bloqueo universal: si entidad/campaña/subcampaña está inhabilitada
            # o eliminada, nadie puede crear (incluye Admin)
            if subcampana_obj:
                campana_obj = subcampana_obj.campana
                entidad_obj = campana_obj.entidad
                if (
                    not subcampana_obj.activo
                    or subcampana_obj.eliminado
                    or not campana_obj.activo
                    or campana_obj.eliminado
                    or not entidad_obj.activo
                    or entidad_obj.eliminado
                ):
                    raise serializers.ValidationError({"subcampana": "La entidad/campaña/subcampaña está inhabilitada o eliminada y no está disponible para crear tareas."})

            # Bloqueo universal: ningún equipo inactivo puede recibir nuevas tareas.
            equipo_obj = attrs.get("equipo")

            if equipo_obj is None:
                raise serializers.ValidationError({
                    "equipo": "Debes seleccionar un equipo activo."
                })

            if not equipo_obj.activo:
                raise serializers.ValidationError({
                    "equipo": "No se pueden crear solicitudes para un equipo inactivo."
                })

            if (
                request
                and request.user
                and request.user.is_authenticated
                and not es_administrador(request.user)
                and es_equipo_propio(request.user, equipo_obj)
            ):
                raise serializers.ValidationError({
                    "equipo": (
                        "No puedes crear una solicitud para tu propio equipo. "
                        "Selecciona otro equipo."
                    )
                })

            if (
                subcampana_obj
                and request
                and puede_crear_solicitudes(request.user)
                and not es_administrador(request.user)
            ):
                if not tiene_permiso_subcampana(request.user, subcampana_obj):
                    raise serializers.ValidationError({"subcampana": f"No tienes permiso para {subcampana_obj.codigo}."})
                # El líder del equipo destino debe tener permiso a la subcampaña.
                if (
                    equipo_obj.lider is not None
                    and not tiene_permiso_subcampana(equipo_obj.lider, subcampana_obj)
                ):
                    raise serializers.ValidationError(
                        {
                            "equipo": (
                                "El líder de este equipo no tiene permiso a la "
                                "subcampaña seleccionada."
                            )
                        }
                    )
            # compat: si viene cliente, ignorar (derivado de subcampana)
            attrs.pop("cliente", None)

                # Validar el tipo de solicitud y su detalle
        tipo = attrs.get(
            "tipo_solicitud",
            getattr(self.instance, "tipo_solicitud", None),
        )
        if tipo is None:
            tipo = TipoSolicitud.objects.filter(codigo="OTROS").first()

        detalle = attrs.get(
            "detalle_tipo_solicitud",
            getattr(self.instance, "detalle_tipo_solicitud", ""),
        )

        requiere_detalle = bool(
            tipo is not None and getattr(tipo, "requiere_detalle", False)
        )

        if requiere_detalle and not (detalle or "").strip():
            raise serializers.ValidationError({
                "detalle_tipo_solicitud": (
                    "Debes especificar el detalle para este tipo de solicitud."
                )
            })

        if not requiere_detalle:
            attrs["detalle_tipo_solicitud"] = ""
        
        return attrs

class TramoDiaSerializer(serializers.ModelSerializer):
    hora_inicio = serializers.TimeField(format="%H:%M")
    hora_fin = serializers.TimeField(format="%H:%M")

    class Meta:
        model = TramoDia
        fields = [
            "id",
            "hora_inicio",
            "hora_fin",
            "orden",
        ]

    def validate(self, attrs):
        inicio = attrs.get("hora_inicio", getattr(self.instance, "hora_inicio", None))
        fin = attrs.get("hora_fin", getattr(self.instance, "hora_fin", None))
        if inicio and fin and inicio >= fin:
            raise serializers.ValidationError({
                "hora_fin": "La hora de fin debe ser posterior a la hora de inicio.",
            })
        return attrs


class TipoDiaSerializer(serializers.ModelSerializer):
    tramos = TramoDiaSerializer(many=True, required=False)
    es_laborable = serializers.SerializerMethodField()

    class Meta:
        model = TipoDia
        fields = [
            "id",
            "nombre",
            "color",
            "orden",
            "activo",
            "es_laborable",
            "tramos",
        ]

    def get_es_laborable(self, obj):
        return bool(obj.tramos.all())

    def validate_color(self, value):
        if value:
            value = value.strip()
            if not value.startswith("#") or len(value) != 7:
                raise serializers.ValidationError(
                    "Usa un color hexadecimal válido (#RRGGBB)."
                )
            try:
                int(value[1:], 16)
            except ValueError:
                raise serializers.ValidationError(
                    "Usa un color hexadecimal válido (#RRGGBB)."
                )
        return value or "#64748b"

    def validate_tramos(self, tramos):
        ordenados = sorted(
            tramos,
            key=lambda t: (t.get("orden", 0), t.get("hora_inicio")),
        )
        for i, tramo in enumerate(ordenados):
            inicio = tramo.get("hora_inicio")
            fin = tramo.get("hora_fin")
            if inicio and fin and inicio >= fin:
                raise serializers.ValidationError(
                    "La hora de fin debe ser posterior a la hora de inicio."
                )
            if i > 0:
                anterior_fin = ordenados[i - 1].get("hora_fin")
                if anterior_fin and inicio and inicio < anterior_fin:
                    raise serializers.ValidationError(
                        "Los tramos horarios no pueden solaparse."
                    )
        return tramos

    def _reemplazar_tramos(self, tipo_dia, tramos):
        tipo_dia.tramos.all().delete()
        for orden, tramo in enumerate(tramos):
            TramoDia.objects.create(
                tipo_dia=tipo_dia,
                hora_inicio=tramo["hora_inicio"],
                hora_fin=tramo["hora_fin"],
                orden=tramo.get("orden", orden),
            )

    def create(self, validated_data):
        from django.db import transaction

        tramos = validated_data.pop("tramos", [])
        with transaction.atomic():
            tipo_dia = TipoDia.objects.create(**validated_data)
            self._reemplazar_tramos(tipo_dia, tramos)
        return tipo_dia

    def update(self, instance, validated_data):
        from django.db import transaction

        tramos = validated_data.pop("tramos", None)
        with transaction.atomic():
            for attr, value in validated_data.items():
                setattr(instance, attr, value)
            instance.save()
            if tramos is not None:
                self._reemplazar_tramos(instance, tramos)
        return instance


class CalendarioDiaSerializer(serializers.ModelSerializer):
    tipo_dia_detalle = TipoDiaSerializer(source="tipo_dia", read_only=True)

    class Meta:
        model = CalendarioDia
        fields = [
            "id",
            "fecha",
            "tipo_dia",
            "tipo_dia_detalle",
            "nota",
        ]


class FeriadoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Feriado
        fields = [
            "id",
            "nombre",
            "fecha",
        ]

    def validate_fecha(self, value):
        queryset = Feriado.objects.filter(fecha=value)
        if self.instance is not None:
            queryset = queryset.exclude(pk=self.instance.pk)
        if queryset.exists():
            raise serializers.ValidationError(
                "Ya existe un feriado registrado en esa fecha."
            )
        return value

class ConfiguracionAprobacionSerializer(serializers.ModelSerializer):

    class Meta:
        model = ConfiguracionAprobacion
        fields = [
            "id",
            "horas_limite",
            "horas_confirmacion",
            "reaperturas_permitidas",
            "hora_alerta_diaria",
            "max_adjunto_mb",
        ]
        read_only_fields = ["id"]

    def validate_max_adjunto_mb(self, value):
        if not isinstance(value, int) or value < 1 or value > 50:
            raise serializers.ValidationError(
                "El peso máximo de adjuntos debe ser un entero entre 1 y 50 MB."
            )
        return value

    def validate_horas_limite(self, value):
        if not 1 <= value <= 72:
            raise serializers.ValidationError(
                "El plazo debe estar entre 1 y 72 horas."
            )

        return value

    def validate_horas_confirmacion(self, value):
        if not 0 <= value <= 270:
            raise serializers.ValidationError(
                "El plazo debe estar entre 0 y 270 horas laborales. "
                "Utiliza 0 para desactivar el plazo."
            )

        return value

    def validate(self, attrs):
        instance = self.instance

        if "horas_confirmacion" in attrs:
            horas = attrs["horas_confirmacion"]
        elif instance is not None:
            horas = instance.horas_confirmacion
        else:
            horas = 45

        if "reaperturas_permitidas" in attrs:
            reaperturas = attrs["reaperturas_permitidas"]
        elif instance is not None:
            reaperturas = instance.reaperturas_permitidas
        else:
            reaperturas = 2

        # Sin plazo de confirmación no tiene sentido permitir reaperturas.
        if horas == 0:
            attrs["reaperturas_permitidas"] = 0
            return attrs

        if "reaperturas_permitidas" in attrs:
            if not 1 <= reaperturas <= 10:
                raise serializers.ValidationError({
                    "reaperturas_permitidas": (
                        "La cantidad debe estar entre 1 y 10 cuando el plazo "
                        "de confirmación está activo."
                    )
                })
        elif reaperturas < 1:
            # Al reactivar la confirmación, restaurar un límite válido.
            attrs["reaperturas_permitidas"] = 2

        return attrs


class ConfiguracionCorreoSerializer(serializers.ModelSerializer):
    resend_api_key = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=True,
        max_length=255,
    )
    limpiar_api_key = serializers.BooleanField(
        write_only=True,
        required=False,
        default=False,
    )
    resend_api_key_configurada = serializers.SerializerMethodField()

    class Meta:
        model = ConfiguracionCorreo
        fields = [
            "from_email",
            "resend_api_key",
            "limpiar_api_key",
            "resend_api_key_configurada",
        ]

    def get_resend_api_key_configurada(self, obj):
        return bool((obj.resend_api_key or "").strip())

    def validate_from_email(self, value):
        from email.utils import parseaddr
        from django.core.exceptions import ValidationError as DjangoValidationError
        from django.core.validators import validate_email

        limpio = (value or "").strip()
        if not limpio:
            return ""
        _, direccion = parseaddr(limpio)
        try:
            validate_email(direccion)
        except DjangoValidationError:
            raise serializers.ValidationError(
                "Ingresa un correo válido, por ejemplo: correo@dominio.com o "
                "Nombre <correo@dominio.com>."
            )
        return limpio

    def update(self, instance, validated_data):
        resend_api_key = validated_data.pop("resend_api_key", None)
        limpiar_api_key = validated_data.pop("limpiar_api_key", False)
        from_email = validated_data.get("from_email")
        if from_email is not None:
            instance.from_email = from_email.strip()
        if limpiar_api_key:
            instance.resend_api_key = ""
        elif resend_api_key is not None and resend_api_key.strip():
            instance.resend_api_key = resend_api_key.strip()
        instance.save()
        return instance