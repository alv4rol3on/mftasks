import { apiFetch } from "@/lib/api";
import { CierreTarea, Reapertura, SolicitudOtorgamiento, Task } from "@/lib/types";

interface IniciarPayload {
  fecha_inicio: string;
  fecha_entrega_aproximada: string;
  prioridad: string;
  subtareas: { descripcion: string; asignados: number[]; peso: number }[];
  dependencias?: { bloqueada: number; bloqueadora: number }[];
}

export type EstadoFiltro =
  | "EN_ESPERA_SUPERIORES"
  | "EN_ESPERA_EQUIPO"
  | "APROBADO"
  | "EN_DESARROLLO"
  | "STAND_BY"
  | "EN_REVISION_FINAL"
  | "SOLUCIONADO"
  | "RECHAZADO"
  | "FUERA_DE_TIEMPO"
  | "CANCELADO"
  | "REAPERTURA_PENDIENTE";

export type CampoFecha = "solicitud" | "entrega" | "aprobacion";

const ESTADOS_SIN_RANGO_FECHA: ReadonlySet<EstadoFiltro> = new Set<EstadoFiltro>();

/** Indica si alguno de los estados seleccionados ignora el rango de fechas. */
export function estadoIgnoraRangoFechas(estados: EstadoFiltro[] | undefined): boolean {
  return (estados ?? []).some((estado) => ESTADOS_SIN_RANGO_FECHA.has(estado));
}

export interface FiltrosTareas {
  busqueda?: string;
  estado?: EstadoFiltro[];
  campoFecha?: CampoFecha;
  desde?: string; // yyyy-mm-dd (día en America/Lima)
  hasta?: string; // yyyy-mm-dd (día en America/Lima)
  entidad?: number | "";
  campana?: number | "";
  subcampana?: number | "";
  prioridad?: string;
  vistaSuperior?: boolean;
}

/**
 * Lista de tareas con los filtros aplicados en el servidor.
 * Siempre pide `con_retraso` (para el estado FUERA DE TIEMPO) y excluye EN_ESPERA
 * (la tabla de desarrollo no los muestra).
 */
export async function fetchTareas(filtros: FiltrosTareas = {}): Promise<Task[]> {
  const params = new URLSearchParams({ con_retraso: "1", excluir_espera: "1" });

  if (filtros.vistaSuperior) {
    params.set("vista_superior", "1");
  }

  const q = filtros.busqueda?.trim();
  if (q) params.set("search", q);

  // La búsqueda siempre se combina con los filtros activos para no traer
  // tareas fuera de los estados o del rango de fechas seleccionado.
  const estados = [...new Set(filtros.estado ?? [])];
  estados.forEach((estado) => params.append("estado", estado));

  const ignorarFechas = estadoIgnoraRangoFechas(estados);

  if (!ignorarFechas) {
    if (filtros.desde) params.set("desde", filtros.desde);
    if (filtros.hasta) params.set("hasta", filtros.hasta);

    if (filtros.desde || filtros.hasta) {
      const campoFecha = filtros.campoFecha ?? "solicitud";

      const campoFechaBackend: Record<CampoFecha, string> = {
        solicitud: "creacion",
        entrega: "entrega",
        aprobacion: "aprobacion",
      };

      params.set("campo_fecha", campoFechaBackend[campoFecha]);
    }
  }


  if (filtros.entidad) params.set("entidad", String(filtros.entidad));
  if (filtros.campana) params.set("campana", String(filtros.campana));
  if (filtros.subcampana) params.set("subcampana", String(filtros.subcampana));
  if (filtros.prioridad) params.set("prioridad", filtros.prioridad);

  // Regla de antigüedad: solo cuando no hay búsqueda ni filtros (replica el comportamiento previo).
  const hayFiltro =
    estados.length > 0 ||
    !!filtros.desde ||
    !!filtros.hasta ||
    !!filtros.entidad ||
    !!filtros.campana ||
    !!filtros.subcampana ||
    !!filtros.prioridad ||
    !!filtros.vistaSuperior; 
    
    if (!q && !hayFiltro) params.set("solo_recientes", "1");

  return apiFetch<Task[]>(`/api/tasks/tasks/?${params.toString()}`);
}

export async function fetchTarea(tareaId: number): Promise<Task> {
  return apiFetch<Task>(`/api/tasks/tasks/${tareaId}/?con_retraso=1`);
}

export async function iniciarTarea(tareaId: number, payload: IniciarPayload): Promise<void> {
  await apiFetch(`/api/tasks/tasks/${tareaId}/iniciar/`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export interface AprobarReaperturaPayload {
  plazo_dias: number;
  fecha_entrega_aproximada?: string;
  subtareas: { descripcion: string; asignados: number[]; peso: number }[];
  subtareas_reactivar: number[];
}

export async function reabrirSubtarea(
  tareaId: number,
  subtareaId: number,
  motivo: string
): Promise<void> {
  await apiFetch(
    `/api/tasks/tasks/${tareaId}/subtareas/${subtareaId}/reabrir/`,
    {
      method: "POST",
      body: JSON.stringify({ motivo }),
    }
  );
}

export interface SubtaskActionResponse {
  solicitud_resuelta?: boolean;
  tarea_estado?: string;
  tarea_ticket?: string | null;
  [key: string]: unknown;
}

export async function empezarSubtarea(tareaId: number, subtareaId: number): Promise<void> {
  await apiFetch(`/api/tasks/tasks/${tareaId}/subtareas/${subtareaId}/empezar/`, {
    method: "POST",
  });
}

export async function completarSubtarea(tareaId: number, subtareaId: number): Promise<SubtaskActionResponse> {
  return apiFetch<SubtaskActionResponse>(`/api/tasks/tasks/${tareaId}/subtareas/${subtareaId}/completar/`, {
    method: "POST",
  });
}

export async function reanudarSubtarea(
  tareaId: number,
  subtareaId: number,
  opts?: { modo?: "continuar" | "nueva_fecha" | "mantener"; nuevaFechaEntrega?: string }
): Promise<void> {
  const body: Record<string, unknown> = {};
  if (opts?.modo) {
    body.modo = opts.modo;
  }
  if (opts?.nuevaFechaEntrega) {
    body.nueva_fecha_entrega = opts.nuevaFechaEntrega;
  }
  await apiFetch(`/api/tasks/tasks/${tareaId}/subtareas/${subtareaId}/reanudar/`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function cambiarEstadoSubtarea(
  tareaId: number,
  subtareaId: number,
  nuevoEstado: string,
  motivo?: string,
  estadoActual?: string
): Promise<SubtaskActionResponse | undefined> {
  if (nuevoEstado === "STAND_BY") {
    if (!motivo) throw new Error("Motivo obligatorio para STAND_BY");
    if (estadoActual !== "EN_ESPERA" && estadoActual !== "EN_DESARROLLO") {
      throw new Error(`No se puede pausar desde ${estadoActual}`);
    }
    await apiFetch(`/api/tasks/tasks/${tareaId}/subtareas/${subtareaId}/standby/`, {
      method: "POST",
      body: JSON.stringify({ motivo }),
    });
    return;
  }
  if (nuevoEstado === "EN_DESARROLLO") {
    if (estadoActual === "EN_ESPERA") {
      await apiFetch(`/api/tasks/tasks/${tareaId}/subtareas/${subtareaId}/empezar/`, { method: "POST" });
      return;
    }
    if (estadoActual === "STAND_BY") {
      await reanudarSubtarea(tareaId, subtareaId);
      return;
    }
    throw new Error(`Transición no válida ${estadoActual} -> ${nuevoEstado}`);
  }
  if (nuevoEstado === "EN_ESPERA") {
    if (estadoActual === "STAND_BY") {
      await reanudarSubtarea(tareaId, subtareaId);
      return;
    }
    throw new Error("Esta subtarea fue iniciada, no se puede volver a En espera");
  }
  if (nuevoEstado === "SOLUCIONADO") {
    if (estadoActual === "SOLUCIONADO") throw new Error("Ya está solucionada");
    return apiFetch<SubtaskActionResponse>(`/api/tasks/tasks/${tareaId}/subtareas/${subtareaId}/completar/`, { method: "POST" });
  }
  throw new Error(`Estado no soportado: ${nuevoEstado}`);
}

export interface LogItem {
  id: number;
  tipo_evento: string;
  estado_anterior: string | null;
  estado_nuevo: string | null;
  fecha: string;
  detalle: string;
  usuario: string | null;
  subtarea_id: number | null;
  subtarea_codigo: string | null;
  subtarea_descripcion: string | null;
}

export async function fetchLogs(tareaId: number): Promise<LogItem[]> {
  return apiFetch<LogItem[]>(`/api/tasks/tasks/${tareaId}/logs/`);
}

export interface ArchivoInformacionCliente {
  id: number;
  nombre: string;
  url: string | null;
  fecha_subida: string | null;
  subido_por: string | null;
}

export interface EntradaInformacionCliente {
  id: number;
  fecha: string | null;
  usuario: string | null;
  usuario_id: number | null;
  detalle: string;
  archivos: ArchivoInformacionCliente[];
}

export async function fetchInformacionCliente(
  tareaId: number
): Promise<EntradaInformacionCliente[]> {
  return apiFetch<EntradaInformacionCliente[]>(
    `/api/tasks/tasks/${tareaId}/informacion-cliente/`
  );
}

export interface CierreResponse extends Task {
  solicitud_resuelta?: boolean;
  cierre?: CierreTarea;
}

export async function fetchCierres(tareaId: number): Promise<CierreTarea[]> {
  return apiFetch<CierreTarea[]>(`/api/tasks/tasks/${tareaId}/cierres/`);
}

export async function crearCierre(
  tareaId: number,
  contenido: string,
  archivos: File[]
): Promise<CierreResponse> {
  const formData = new FormData();

  if (contenido.trim()) formData.append("contenido", contenido);
  archivos.forEach((archivo) =>
    formData.append("archivos", archivo, archivo.name)
  );

  return apiFetch<CierreResponse>(`/api/tasks/tasks/${tareaId}/cierre/`, {
    method: "POST",
    body: formData,
  });
}

export async function fetchReaperturas(tareaId: number): Promise<Reapertura[]> {
  return apiFetch<Reapertura[]>(`/api/tasks/tasks/${tareaId}/reaperturas/`);
}

export async function crearReapertura(
  tareaId: number,
  motivo: string,
  imagen?: File | null
): Promise<Reapertura> {
  const formData = new FormData();
  formData.append("motivo_reapertura", motivo.trim());
  if (imagen) {
    formData.append("imagen_adjunto", imagen, imagen.name);
  }

  return apiFetch<Reapertura>(`/api/tasks/tasks/${tareaId}/reaperturas/`, {
    method: "POST",
    body: formData,
  });
}

export async function crearDependencia(tareaId: number, bloqueadaId: number, bloqueadoraId: number): Promise<void> {
  await apiFetch(`/api/tasks/tasks/${tareaId}/subtareas/${bloqueadaId}/dependencias/`, {
    method: "POST",
    body: JSON.stringify({ bloqueadora_id: bloqueadoraId }),
  });
}

export async function eliminarDependencia(tareaId: number, bloqueadaId: number, bloqueadoraId: number): Promise<void> {
  await apiFetch(`/api/tasks/tasks/${tareaId}/subtareas/${bloqueadaId}/dependencias/${bloqueadoraId}/`, {
    method: "DELETE",
  });
}

export async function crearOtorgamiento(
  tareaId: number,
  subtareaId: number,
  payload: { motivo: string; destinatario: number | null }
): Promise<SolicitudOtorgamiento> {
  return apiFetch<SolicitudOtorgamiento>(
    `/api/tasks/tasks/${tareaId}/subtareas/${subtareaId}/otorgamientos/`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

export async function aceptarOtorgamiento(
  tareaId: number,
  otorgamientoId: number,
  motivo: string,
  usuarioId?: number
): Promise<SolicitudOtorgamiento> {
  return apiFetch<SolicitudOtorgamiento>(
    `/api/tasks/tasks/${tareaId}/otorgamientos/${otorgamientoId}/aceptar/`,
    {
      method: "POST",
      body: JSON.stringify({
        motivo,
        ...(usuarioId != null ? { usuario_id: usuarioId } : {}),
      }),
    }
  );
}

export async function rechazarOtorgamiento(
  tareaId: number,
  otorgamientoId: number,
  motivo: string
): Promise<SolicitudOtorgamiento> {
  return apiFetch<SolicitudOtorgamiento>(
    `/api/tasks/tasks/${tareaId}/otorgamientos/${otorgamientoId}/rechazar/`,
    {
      method: "POST",
      body: JSON.stringify({ motivo }),
    }
  );
}

export async function reasignarSubtarea(tareaId: number, subtareaId: number, asignados: number[]): Promise<void> {
  await apiFetch(`/api/tasks/tasks/${tareaId}/subtareas/${subtareaId}/reasignar/`, {
    method: "POST",
    body: JSON.stringify({ asignados }),
  });
}

export async function agregarAsignadoSubtarea(
  tareaId: number,
  subtareaId: number,
  usuarioId: number
): Promise<void> {
  await apiFetch(`/api/tasks/tasks/${tareaId}/subtareas/${subtareaId}/asignados/agregar/`, {
    method: "POST",
    body: JSON.stringify({ usuario: usuarioId }),
  });
}

export async function quitarAsignadoSubtarea(
  tareaId: number,
  subtareaId: number,
  usuarioId: number
): Promise<void> {
  await apiFetch(`/api/tasks/tasks/${tareaId}/subtareas/${subtareaId}/asignados/quitar/`, {
    method: "POST",
    body: JSON.stringify({ usuario: usuarioId }),
  });
}

export async function cambiarPrioridadTarea(tareaId: number, prioridad: string): Promise<Task> {
  return apiFetch<Task>(`/api/tasks/tasks/${tareaId}/prioridad/`, {
    method: "POST",
    body: JSON.stringify({ prioridad }),
  });
}

export async function inactivarSubtarea(tareaId: number, subtareaId: number): Promise<SubtaskActionResponse> {
  return apiFetch<SubtaskActionResponse>(`/api/tasks/tasks/${tareaId}/subtareas/${subtareaId}/inactivar/`, {
    method: "POST",
  });
}

export async function reactivarSubtarea(tareaId: number, subtareaId: number): Promise<void> {
  await apiFetch(`/api/tasks/tasks/${tareaId}/subtareas/${subtareaId}/reactivar/`, {
    method: "POST",
  });
}
