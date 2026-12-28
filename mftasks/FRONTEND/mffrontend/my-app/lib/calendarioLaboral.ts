import { apiFetch } from "./api";

export type TramoLaboral = {
  hora_inicio: string;
  hora_fin: string;
};

export type TipoDia = {
  id?: number;
  nombre: string;
  color: string;
  orden: number;
  activo: boolean;
  es_laborable?: boolean;
  tramos: TramoLaboral[];
};

export type DiaCalendario = {
  id: number;
  fecha: string;
  tipo_dia: number;
  tipo_dia_detalle: TipoDia;
  nota?: string;
};

export type Feriado = {
  id?: number;
  nombre: string;
  fecha: string;
};

export type CalendarioPorFecha = Record<string, TramoLaboral[]>;

type DiaEfectivoApi = {
  fecha: string;
  tramos: TramoLaboral[];
};

type RespuestaLista<T> = T[] | { results: T[] };

const PASO_MINUTOS = 1;

export function normalizarHora(hora: string | null | undefined): string {
  return (hora || "").slice(0, 5);
}

export function normalizarTramo(tramo: TramoLaboral): TramoLaboral {
  return {
    hora_inicio: normalizarHora(tramo.hora_inicio),
    hora_fin: normalizarHora(tramo.hora_fin),
  };
}

export function normalizarTramos(tramos: TramoLaboral[] | null | undefined): TramoLaboral[] {
  return (tramos ?? [])
    .map(normalizarTramo)
    .filter((t) => t.hora_inicio && t.hora_fin && t.hora_inicio < t.hora_fin)
    .sort((a, b) => a.hora_inicio.localeCompare(b.hora_inicio));
}

export function tramosDeFecha(
  calendario: CalendarioPorFecha,
  fecha: string
): TramoLaboral[] {
  return calendario[fecha] ?? [];
}

export function esDiaLaborable(
  calendario: CalendarioPorFecha,
  fecha: string
): boolean {
  return tramosDeFecha(calendario, fecha).length > 0;
}

function aMinutos(hora: string): number {
  const [h, m] = hora.split(":").map(Number);
  if (!Number.isFinite(h) || !Number.isFinite(m)) return NaN;
  return h * 60 + m;
}

function aHora(minutos: number): string {
  const h = Math.floor(minutos / 60);
  const m = minutos % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

/** Horas válidas para una fecha, según los tramos configurados. */
export function horasValidasParaFecha(
  calendario: CalendarioPorFecha,
  fecha: string,
  incluirFin = false
): string[] {
  const tramos = tramosDeFecha(calendario, fecha);
  if (tramos.length === 0) return [];

  const horas = new Set<string>();

  for (const tramo of tramos) {
    const inicio = aMinutos(tramo.hora_inicio);
    const fin = aMinutos(tramo.hora_fin);

    if (!Number.isFinite(inicio) || !Number.isFinite(fin) || inicio >= fin) {
      continue;
    }

    const limite = incluirFin ? fin : fin - 1;
    for (let minuto = inicio; minuto <= limite; minuto += PASO_MINUTOS) {
      horas.add(aHora(minuto));
    }
    if (incluirFin) horas.add(aHora(fin));
  }

  return Array.from(horas).sort();
}

export function fechaHoraEnHorario(
  calendario: CalendarioPorFecha,
  fecha: string,
  hora: string,
  incluirFin = false
): boolean {
  const tramos = tramosDeFecha(calendario, fecha);
  const seleccionada = aMinutos(hora);

  if (tramos.length === 0 || !Number.isFinite(seleccionada)) return false;

  return tramos.some((tramo) => {
    const inicio = aMinutos(tramo.hora_inicio);
    const fin = aMinutos(tramo.hora_fin);
    if (!Number.isFinite(inicio) || !Number.isFinite(fin)) return false;
    return (
      seleccionada >= inicio &&
      (incluirFin ? seleccionada <= fin : seleccionada < fin)
    );
  });
}

export function fechaAInput(fecha: Date): string {
  return `${fecha.getFullYear()}-${String(fecha.getMonth() + 1).padStart(
    2,
    "0"
  )}-${String(fecha.getDate()).padStart(2, "0")}`;
}

export function fechaDeInput(fecha: string): Date | null {
  const [year, month, day] = fecha.split("-").map(Number);
  if (!year || !month || !day) return null;
  return new Date(year, month - 1, day);
}

/** Siguiente fecha (YYYY-MM-DD) laborable, sin contar el día base. */
export function siguienteDiaLaborable(
  calendario: CalendarioPorFecha,
  fecha: string
): string {
  const base = fechaDeInput(fecha);
  if (!base) return fecha;
  const cursor = new Date(base);

  for (let i = 0; i < 370; i++) {
    cursor.setDate(cursor.getDate() + 1);
    const candidata = fechaAInput(cursor);
    if (esDiaLaborable(calendario, candidata)) return candidata;
  }
  return fecha;
}

/** Suma N días laborables a una fecha (YYYY-MM-DD). */
export function sumarDiasLaborables(
  calendario: CalendarioPorFecha,
  fecha: string,
  dias: number
): string {
  let actual = fecha;
  const restantes = Math.max(0, Math.floor(dias));
  for (let i = 0; i < restantes; i++) {
    actual = siguienteDiaLaborable(calendario, actual);
  }
  return actual;
}

/** Cuenta días laborables en (desde, hasta]. */
export function contarDiasLaborables(
  calendario: CalendarioPorFecha,
  desde: string,
  hasta: string
): number {
  const inicio = fechaDeInput(desde);
  const fin = fechaDeInput(hasta);
  if (!inicio || !fin || fin <= inicio) return 0;

  const cursor = new Date(inicio);
  let dias = 0;
  for (let i = 0; i < 3700 && cursor < fin; i++) {
    cursor.setDate(cursor.getDate() + 1);
    if (esDiaLaborable(calendario, fechaAInput(cursor))) dias++;
  }
  return dias;
}

export function normalizarDiaCalendario(dia: DiaCalendario): DiaCalendario | null {
  const fecha = (dia.fecha || "").slice(0, 10);
  if (!fecha) return null;
  const detalle = dia.tipo_dia_detalle;
  return {
    ...dia,
    fecha,
    tipo_dia_detalle: detalle
      ? {
          ...detalle,
          color: detalle.color || "#64748b",
          tramos: normalizarTramos(detalle.tramos),
        }
      : detalle,
  };
}

export async function obtenerDiasCalendario(
  desde: string,
  hasta: string
): Promise<DiaCalendario[]> {
  const data = await apiFetch<RespuestaLista<DiaCalendario>>(
    `/api/tasks/calendario-dias/?desde=${encodeURIComponent(desde)}&hasta=${encodeURIComponent(hasta)}`
  );
  const registros = Array.isArray(data) ? data : data.results ?? [];
  return registros
    .map((registro) => normalizarDiaCalendario(registro))
    .filter((d): d is DiaCalendario => d !== null)
    .sort((a, b) => a.fecha.localeCompare(b.fecha));
}

export async function obtenerCalendarioLaboral(
  desde: string,
  hasta: string
): Promise<CalendarioPorFecha> {
  const data = await apiFetch<RespuestaLista<DiaEfectivoApi>>(
    `/api/tasks/calendario-dias/efectivo/?desde=${encodeURIComponent(desde)}&hasta=${encodeURIComponent(hasta)}`
  );
  const registros = Array.isArray(data) ? data : data.results ?? [];
  const calendario: CalendarioPorFecha = {};
  for (const registro of registros) {
    const fecha = (registro.fecha || "").slice(0, 10);
    const tramos = normalizarTramos(registro.tramos);
    if (fecha && tramos.length > 0) {
      calendario[fecha] = tramos;
    }
  }
  return calendario;
}

export async function obtenerFeriados(): Promise<Feriado[]> {
  const data = await apiFetch<RespuestaLista<Feriado>>("/api/tasks/feriados/");
  const registros = Array.isArray(data) ? data : data.results ?? [];
  return registros
    .map((feriado) => ({
      ...feriado,
      nombre: feriado.nombre || "",
      fecha: (feriado.fecha || "").slice(0, 10),
    }))
    .sort((a, b) => a.fecha.localeCompare(b.fecha));
}

export async function obtenerTiposDia(): Promise<TipoDia[]> {
  const data = await apiFetch<RespuestaLista<TipoDia>>("/api/tasks/tipos-dia/");
  const registros = Array.isArray(data) ? data : data.results ?? [];
  return registros
    .map((tipo) => ({
      ...tipo,
      color: tipo.color || "#64748b",
      tramos: normalizarTramos(tipo.tramos),
    }))
    .sort((a, b) => (a.orden ?? 0) - (b.orden ?? 0) || a.nombre.localeCompare(b.nombre));
}
