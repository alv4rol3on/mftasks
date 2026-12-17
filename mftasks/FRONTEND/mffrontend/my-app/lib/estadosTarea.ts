import type { EstadoFiltro } from "@/lib/services/tareasService";

export interface OpcionEstado {
  value: EstadoFiltro;
  label: string;
}

/** Estados que componen el grupo "en proceso" y su selección por defecto. */
export const ESTADOS_EN_PROCESO: EstadoFiltro[] = [
  "EN_ESPERA_SUPERIORES",
  "EN_ESPERA_EQUIPO",
  "APROBADO",
  "EN_DESARROLLO",
  "STAND_BY",
  "EN_REVISION_FINAL",
  "FUERA_DE_TIEMPO",
];

export const OPCIONES_ESTADO_TAREA: OpcionEstado[] = [
  { value: "EN_REVISION_FINAL", label: "En revisión final" },
  //{ value: "APROBADO", label: "Aprobado" },
  { value: "EN_DESARROLLO", label: "En desarrollo" },
  { value: "STAND_BY", label: "Stand-by" },
  { value: "FUERA_DE_TIEMPO", label: "Fuera de tiempo" },
  { value: "SOLUCIONADO", label: "Solucionado" },
  { value: "RECHAZADO", label: "Rechazado" },
  { value: "CANCELADO", label: "Cancelado" },
];

export const OPCIONES_ESTADO_EN_DESARROLLO: OpcionEstado[] =
  OPCIONES_ESTADO_TAREA.filter((opcion) =>
    [
      "EN_REVISION_FINAL",
      "EN_DESARROLLO",
      "STAND_BY",
      "FUERA_DE_TIEMPO",
    ].includes(opcion.value)
  );

export const OPCIONES_ESTADO_SOLICITUD: OpcionEstado[] = [
  { value: "EN_ESPERA_SUPERIORES", label: "En espera de superiores" },
  { value: "APROBADO", label: "Aprobado" },
  { value: "EN_ESPERA_EQUIPO", label: "En espera del equipo" },
  ...OPCIONES_ESTADO_TAREA,
  { value: "REAPERTURA_PENDIENTE", label: "Reapertura pendiente" },
];

/** Estados en proceso disponibles en el catálogo indicado. */
export function estadosEnProceso(opciones: OpcionEstado[]): EstadoFiltro[] {
  const disponibles = new Set(opciones.map((opcion) => opcion.value));
  return ESTADOS_EN_PROCESO.filter((estado) => disponibles.has(estado));
}

/**
 * Filtra valores desconocidos y, si no queda ninguno, devuelve el grupo en
 * proceso disponible para esa vista.
 */
export function normalizarEstados(
  seleccionados: EstadoFiltro[],
  opciones: OpcionEstado[]
): EstadoFiltro[] {
  const disponibles = new Set(opciones.map((opcion) => opcion.value));
  const validos = [...new Set(seleccionados)].filter((estado) =>
    disponibles.has(estado)
  );
  return validos.length > 0 ? validos : estadosEnProceso(opciones);
}

/** Compara dos selecciones sin importar el orden. */
export function estadosIguales(
  a: EstadoFiltro[],
  b: EstadoFiltro[]
): boolean {
  if (a.length !== b.length) return false;
  const conjuntoB = new Set(b);
  return a.every((estado) => conjuntoB.has(estado));
}

export const ESTADOS_TAREA_POR_DEFECTO = estadosEnProceso(
  OPCIONES_ESTADO_TAREA
);

export const ESTADOS_SOLICITUD_POR_DEFECTO = estadosEnProceso(
  OPCIONES_ESTADO_SOLICITUD
);

export const ESTADOS_SOLICITUD_TODOS = OPCIONES_ESTADO_SOLICITUD.map(
  (opcion) => opcion.value
);

/** Estados terminales: una solicitud cerrada ya no admite acciones. */
export const ESTADOS_SOLICITUD_CERRADAS: EstadoFiltro[] = [
  "SOLUCIONADO",
  "RECHAZADO",
  "CANCELADO",
];

const CERRADAS_SET = new Set(ESTADOS_SOLICITUD_CERRADAS);

export const OPCIONES_ESTADO_TAREA_CERRADAS: OpcionEstado[] =
  OPCIONES_ESTADO_TAREA.filter((opcion) => CERRADAS_SET.has(opcion.value));

export const OPCIONES_ESTADO_SOLICITUD_CERRADAS: OpcionEstado[] =
  OPCIONES_ESTADO_SOLICITUD.filter((opcion) => CERRADAS_SET.has(opcion.value));

/**
 * Todo lo que no es terminal continúa abierto. Se agrega "Aprobado" porque el
 * catálogo base no lo expone como opción, pero para el cliente sigue activo.
 */
export const OPCIONES_ESTADO_SOLICITUD_ABIERTAS: OpcionEstado[] = [
  { value: "APROBADO", label: "Aprobado" },
  ...OPCIONES_ESTADO_SOLICITUD.filter(
    (opcion) => !CERRADAS_SET.has(opcion.value)
  ),
];

export const ESTADOS_SOLICITUD_ABIERTAS_POR_DEFECTO: EstadoFiltro[] =
  OPCIONES_ESTADO_SOLICITUD_ABIERTAS.map((opcion) => opcion.value);

export const ESTADOS_SOLICITUD_CERRADAS_POR_DEFECTO: EstadoFiltro[] =
  OPCIONES_ESTADO_SOLICITUD_CERRADAS.map((opcion) => opcion.value);

  export const ESTADOS_EN_DESARROLLO_POR_DEFECTO: EstadoFiltro[] =
  OPCIONES_ESTADO_EN_DESARROLLO.map((opcion) => opcion.value);