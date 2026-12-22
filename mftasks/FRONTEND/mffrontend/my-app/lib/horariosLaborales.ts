import { apiFetch } from "./api";

export type HorarioLaboral = {
  id?: number;
  dia: number;
  activo: boolean;
  hora_inicio: string;
  hora_fin: string;
};

type RespuestaHorarios =
  | HorarioLaboral[]
  | { results: HorarioLaboral[] };

const PASO_MINUTOS = 1;

export const HORARIOS_DEFAULT: HorarioLaboral[] = [
  { dia: 0, activo: true, hora_inicio: "09:00", hora_fin: "18:00" },
  { dia: 1, activo: true, hora_inicio: "09:00", hora_fin: "18:00" },
  { dia: 2, activo: true, hora_inicio: "09:00", hora_fin: "18:00" },
  { dia: 3, activo: true, hora_inicio: "09:00", hora_fin: "18:00" },
  { dia: 4, activo: true, hora_inicio: "09:00", hora_fin: "18:00" },
  { dia: 5, activo: true, hora_inicio: "09:00", hora_fin: "13:00" },
  { dia: 6, activo: false, hora_inicio: "09:00", hora_fin: "13:00" },
];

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

/** Día de la semana del backend (0=lunes ... 6=domingo). */
export function diaSemanaDeFecha(fecha: string): number | null {
  const [year, month, day] = fecha.split("-").map(Number);

  if (!year || !month || !day) return null;

  const domingoCero = new Date(year, month - 1, day).getDay();

  return (domingoCero + 6) % 7;
}

export function horarioDeFecha(
  horarios: HorarioLaboral[],
  fecha: string
): HorarioLaboral | null {
  const dia = diaSemanaDeFecha(fecha);
  if (dia === null) return null;
  return horarios.find((h) => h.dia === dia) ?? null;
}

/** Horas válidas para una fecha, según el horario configurado. */
export function horasValidasParaFecha(
  horarios: HorarioLaboral[],
  fecha: string,
  incluirFin = false
): string[] {
  const horario = horarioDeFecha(horarios, fecha);

  if (!horario || !horario.activo) return [];

  const inicio = aMinutos(horario.hora_inicio);
  const fin = aMinutos(horario.hora_fin);

  if (!Number.isFinite(inicio) || !Number.isFinite(fin) || inicio >= fin) {
    return [];
  }

  const horas: string[] = [];
  const limite = incluirFin ? fin : fin - 1;

  for (let minuto = inicio; minuto <= limite; minuto += PASO_MINUTOS) {
    horas.push(aHora(minuto));
  }

  if (incluirFin && horas[horas.length - 1] !== aHora(fin)) {
    horas.push(aHora(fin));
  }

  return horas;
}

export function fechaHoraEnHorario(
  horarios: HorarioLaboral[],
  fecha: string,
  hora: string,
  incluirFin = false
): boolean {
  const horario = horarioDeFecha(horarios, fecha);

  if (!horario || !horario.activo || !hora) return false;

  const inicio = aMinutos(horario.hora_inicio);
  const fin = aMinutos(horario.hora_fin);
  const seleccionada = aMinutos(hora);

  if (
    !Number.isFinite(inicio) ||
    !Number.isFinite(fin) ||
    !Number.isFinite(seleccionada)
  ) {
    return false;
  }

  return (
    seleccionada >= inicio &&
    (incluirFin ? seleccionada <= fin : seleccionada < fin)
  );
}

export function fechaAInput(fecha: Date): string {
  return `${fecha.getFullYear()}-${String(fecha.getMonth() + 1).padStart(
    2,
    "0"
  )}-${String(fecha.getDate()).padStart(2, "0")}`;
}

function fechaDeInput(fecha: string): Date | null {
  const [year, month, day] = fecha.split("-").map(Number);

  if (!year || !month || !day) return null;

  return new Date(year, month - 1, day);
}

/** Indica si la fecha corresponde a un día con horario laboral configurado. */
export function esDiaLaborable(
  horarios: HorarioLaboral[],
  fecha: string
): boolean {
  return horasValidasParaFecha(horarios, fecha, true).length > 0;
}

/** Siguiente fecha (YYYY-MM-DD) con horario laboral, sin contar el día base. */
export function siguienteDiaLaborable(
  horarios: HorarioLaboral[],
  fecha: string
): string {
  const base = fechaDeInput(fecha);

  if (!base) return fecha;

  const cursor = new Date(base);

  for (let i = 0; i < 370; i++) {
    cursor.setDate(cursor.getDate() + 1);

    const candidata = fechaAInput(cursor);

    if (esDiaLaborable(horarios, candidata)) return candidata;
  }

  return fecha;
}

/** Suma N días laborables a una fecha (YYYY-MM-DD). */
export function sumarDiasLaborables(
  horarios: HorarioLaboral[],
  fecha: string,
  dias: number
): string {
  let actual = fecha;
  const restantes = Math.max(0, Math.floor(dias));

  for (let i = 0; i < restantes; i++) {
    actual = siguienteDiaLaborable(horarios, actual);
  }

  return actual;
}

/** Cuenta días laborables en (desde, hasta], según el horario configurado. */
export function contarDiasLaborables(
  horarios: HorarioLaboral[],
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

    if (esDiaLaborable(horarios, fechaAInput(cursor))) {
      dias++;
    }
  }

  return dias;
}

export async function obtenerHorariosLaborales(): Promise<HorarioLaboral[]> {
  const data = await apiFetch<RespuestaHorarios>(
    "/api/tasks/horarios-laborales/"
  );

  const registros = Array.isArray(data) ? data : data.results ?? [];

  return HORARIOS_DEFAULT.map((horarioDefault) => {
    const encontrado = registros.find((h) => h.dia === horarioDefault.dia);

    if (!encontrado) return { ...horarioDefault };

    return {
      ...encontrado,
      hora_inicio: (encontrado.hora_inicio || horarioDefault.hora_inicio).slice(
        0,
        5
      ),
      hora_fin: (encontrado.hora_fin || horarioDefault.hora_fin).slice(0, 5),
    };
  }).sort((a, b) => a.dia - b.dia);
}
