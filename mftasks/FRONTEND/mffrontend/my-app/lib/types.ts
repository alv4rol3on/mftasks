export interface SubtareaPendiente {
    id: number;
    codigo?: string | null;
    descripcion: string;
    estado: string;
    tarea_id: number;
    tarea_ticket?: string | null;
    tarea_asunto: string;
}

export interface EquipoSinSublider {
    id: number;
    nombre: string;
}

export interface DisponibilidadUsuario {
    estado: "DISPONIBLE" | "INDISPONIBLE";
    fecha_inicio?: string | null;
    fecha_fin?: string | null;
    motivo?: string;
    fecha_actualizacion?: string;
    subtareas_pendientes?: SubtareaPendiente[];
    equipos_sin_sublider?: EquipoSinSublider[];
    equipos_sin_cobertura?: EquipoSinSublider[];
}

export interface SolicitudOtorgamiento {
    id: number;
    tarea: number;
    subtarea: number;
    subtarea_codigo?: string | null;
    subtarea_descripcion?: string | null;
    solicitante: number;
    solicitante_nombre?: string | null;
    destinatario: number | null;
    destinatario_nombre?: string | null;
    es_cualquiera: boolean;
    motivo: string;
    estado: "PENDIENTE" | "ACEPTADA" | "RECHAZADA" | "CANCELADA" | string;
    fecha_creacion: string;
    fecha_resolucion?: string | null;
    resuelto_por?: number | null;
    resuelto_por_nombre?: string | null;
    asignado_final?: number | null;
    asignado_final_nombre?: string | null;
    motivo_aceptacion?: string;
    motivo_rechazo?: string;
    puede_resolver: boolean;
}

export interface Subtarea {
    id: number;
    codigo?: string | null;
    tarea: number;
    descripcion: string;
    asignados: number[];
    asignados_nombres: string[];
    estado:
      | "EN_ESPERA_SUPERIORES"
      | "EN_ESPERA_EQUIPO"
      | "EN_DESARROLLO"
      | "EN_REVISION_FINAL"
      | "SOLUCIONADO"
      | "STAND_BY"
      | string;
    peso: number;
    fecha_creacion: string;
    fecha_inicio: string | null;
    fecha_fin: string | null;
    motivo_standby?: string | null;
    fecha_standby?: string | null;
    fecha_fin_standby?: string | null;
    standby_por?: number | null;
    bloqueada_por?: { id: number; codigo?: string | null; estado: string; descripcion: string }[];
    dependencias?: number[];
    tiempo_tomado_segundos?: number | null;
    tiempo_tomado_horas?: number | null;
    tiempo_tomado_formateado?: string | null;
    solicitudes_otorgamiento?: SolicitudOtorgamiento[];
    puede_solicitar_otorgamiento?: boolean;
    activo?: boolean;
    fecha_inactivacion?: string | null;
    inactivada_por?: number | null;
}

export interface ArchivoTarea {
    id: number;
    nombre: string;
    url: string;
}

export interface ArchivoCierre {
    id: number;
    nombre: string;
    url: string | null;
    fecha_subida: string | null;
    subido_por: number | null;
    subido_por_nombre: string | null;
}

export interface CierreTarea {
    id: number;
    contenido: string;
    autor: number | null;
    autor_nombre: string | null;
    reapertura_numero: number;
    fecha_creacion: string;
    archivos: ArchivoCierre[];
}

export interface Reapertura {
    id: number;
    tarea: number;
    tarea_ticket: string | null;
    tarea_asunto: string;
    tarea_estado: string;
    tarea_estado_nombre?: string | null;
    tarea_original: number;
    motivo_reapertura: string;
    imagen_url: string | null;
    fecha_creacion: string;
    creado_por: number | null;
    creado_por_nombre: string | null;
}

export interface AprobacionTarea {
    id: number;
    nivel: string;
    accion: "APROBADO" | "RECHAZADO" | string;
    usuario: number | null;
    usuario_nombre: string | null;
    motivo: string;
    fecha: string;
}

export interface TipoSolicitudCatalogo {
    codigo: string;
    nombre: string;
    descripcion?: string;
    orden: number;
    requiere_detalle: boolean;
    activo: boolean;
}

export interface PrioridadCatalogo {
    codigo: string;
    nombre: string;
    orden: number;
    color?: string;
    activo: boolean;
}

export interface Task {
    id: number;
    ticket?: string | null;
    asunto: string;
    tipo_solicitud?: string;
    detalle_tipo_solicitud?: string;
    descripcion: string;
    cliente: number;
    cliente_nombre: string;
    entidad?: number | null;
    entidad_nombre?: string | null;
    campana?: number | null;
    equipo: number;
    equipo_nombre: string;
    subcampana?: number | null;
    subcampana_nombre?: string | null;
    campana_nombre?: string | null;
    aprobador: number | null;
    aprobador_nombre: string | null;
    solicitante: number | null;
    solicitante_nombre: string | null;
    estado: string;
    paso_aprobacion?: string | null;
    paso_aprobacion_nombre?: string | null;
    aprobaciones?: AprobacionTarea[];
    puedo_aprobar?: boolean;
    auto_aprobada?: boolean;
    puede_triar?: boolean;
    prioridad?: string | null;
    puede_cancelar?: boolean;
    puede_agregar_informacion?: boolean;
    puede_confirmar_solucion?: boolean;
    puede_reabrir?: boolean;
    puede_crear_reapertura?: boolean;
    puede_volver_solicitar?: boolean;
    reaperturas_restantes?: number;
    puedo_resolver_reapertura?: boolean;
    puede_cerrar?: boolean;
    cierre_disponible?: boolean;
    tiene_cierres?: boolean;
    estado_explicado?: string;
    siguiente_paso?: string;
    motivo_demora?: string | null;
    equipo_lider_nombre?: string;
    confirmacion_cliente?: "PENDIENTE" | "CONFIRMADA" | "REABIERTA" | null;
    fecha_limite_confirmacion?: string | null;
    fecha_confirmacion_cliente?: string | null;
    reaperturas_cliente?: number;
    reaperturas_permitidas?: number;
    fecha_ultima_reapertura?: string | null;
    motivo_reapertura?: string | null;
    fecha_solicitud_reapertura?: string | null;
    plazo_reapertura_dias?: number | null;
    motivo_rechazo_reapertura?: string | null;
    fecha_limite_aprobacion?: string | null;
    motivo_rechazo: string;
    motivo_cancelacion?: string | null;
    motivo_standby?: string | null;
    fecha_standby?: string | null;
    fecha_fin_standby?: string | null;
    standby_por?: number | null;
    fecha_solucion?: string | null;
    fecha_creacion: string;
    fecha_respuesta: string | null;
    fecha_inicio: string | null;
    fecha_entrega_aproximada: string | null;
    incluye_sabado?: boolean;
    progreso: string;
    subtareas: Subtarea[];
    puedo_operar: boolean;
    tiempo_tomado_segundos?: number | null;
    tiempo_tomado_horas?: number | null;
    tiempo_tomado_formateado?: string | null;
    tiempo_neto_segundos?: number | null;
    tiempo_bruto_segundos?: number | null;
    tiempo_planificado_segundos?: number | null;
    fuera_de_tiempo?: boolean | null;
    activo?: boolean;
    fecha_inactivacion?: string | null;
    inactivada_por?: number | null;
    archivos?: ArchivoTarea[];
}

export interface CampanaInfo {
    id: number;
    entidad: number;
    entidad_nombre?: string;
    cliente?: number;
    cliente_nombre?: string;
    nombre: string;
    codigo: string;
    activo: boolean;
    eliminado?: boolean;
    fecha_eliminacion?: string | null;
    subcampanas?: SubCampanaInfo[];
}

export interface SubCampanaInfo {
    id: number;
    entidad?: number;
    entidad_nombre?: string;
    campana: number;
    campana_nombre?: string;
    nombre: string;
    codigo: string;
    activo: boolean;
    eliminado?: boolean;
    fecha_eliminacion?: string | null;
}

export interface CampanaPermitida {
    id: number;
    entidad?: number;
    entidad_nombre?: string;
    nombre: string;
    codigo: string;
    activo: boolean;
    eliminado?: boolean;
    subcampanas: SubCampanaInfo[];
}

export interface EntidadInfo {
    id: number;
    nombre: string;
    razon_social?: string;
    ruc?: string | null;
    correo?: string;
    telefono?: string;
    direccion?: string;
    activo: boolean;
    eliminado?: boolean;
    fecha_eliminacion?: string | null;
    fecha_creacion?: string;
}

export interface EquipoMiembro {
    id: number;
    codigo?: string | null;
    email?: string;
    nombres: string;
    apellidos: string;
    cargo?: string;
}

// Detalle enriquecido que devuelve el backend para cada miembro
export interface EquipoMiembroDetallado {
    id: number;

    // Datos del formato que recibe el cliente
    usuario?: {
        nombres: string;
        apellidos: string;
    };

    // Datos del formato que reciben administradores y líderes
    id_usuario?: number;
    email?: string;
    nombres?: string;
    apellidos?: string;
    cargo?: string;

    rol_en_equipo: "LIDER" | "MIEMBRO" | "SUB_LIDER";
    estado: "ACTIVO" | "INACTIVO";

    disponibilidad?: DisponibilidadUsuario | null;
    fecha_ingreso?: string;
}

export interface NivelInfo {
    id: number;
    nombre: string;
    descripcion?: string;
    activo: boolean;
    es_sistema?: boolean;
    superior: number | null;
    puede_liderar: boolean;
    auto_aprobar: boolean;
    puede_aprobar_superior: boolean;
    puede_crear_solicitudes: boolean;
    ver_solicitudes_como_superior: boolean;
    color?: string | null;
    usuarios_count?: number;
    tiene_subordinados?: boolean;
}

export interface NivelCambioEliminacion {
    id: number;
    nombre_actual: string;
    nombre_nuevo: string;
    superior_actual: number | null;
    superior_nuevo: number | null;
}

export interface NivelEquipoAfectado {
    id: number;
    nombre: string;
    nivel_actual: string;
    nivel_nuevo: string | null;
}

export interface NivelPreviewEliminacion {
    puede_eliminar: boolean;
    motivo: string | null;
    usuarios_count: number;
    usuarios: { id: number; nombre: string; email: string }[];
    nivel: { id: number; nombre: string };
    nuevo_superior: { id: number; nombre: string | null } | null;
    niveles_finales: NivelCambioEliminacion[];
    niveles_afectados: NivelCambioEliminacion[];
    equipos_afectados: NivelEquipoAfectado[];
}

export interface EquipoInfo {
    id: number;
    nombre: string;
    lider: EquipoMiembro | null;
    nivel?: number | null;
    nivel_nombre?: string | null;
    nivel_color?: string | null;
    incluye_superiores?: boolean;
    incluye_inferiores?: boolean;
    incluye_mismo_nivel?: boolean;
    solo_inferiores_directos?: boolean;
    niveles_integrantes_requeridos?: string[];
    activo: boolean;
    fecha_creacion?: string;
    miembros: EquipoMiembroDetallado[]; miembros_count?: number;
    puedo_gestionar?: boolean;
    mi_rol_en_equipo?: string | null;
    mi_estado?: string | null;
}