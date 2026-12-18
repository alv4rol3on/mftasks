import { HORARIO_POR_DEFECTO, type HorarioSemanal } from "./horarioLaboral";

/**
 * Utilidades de horario laboral en cliente (America/Lima).
 * Usa el horario configurado en el servidor para congelar el tick fuera de
 * jornada y para formatear.
 */

export function formatearTiempo(totalSegundos: number): string {
    const segundos = Math.max(0, Math.floor(totalSegundos));
    const horas = Math.floor(segundos / 3600);
    const minutos = Math.floor((segundos % 3600) / 60);
    const segundosRestantes = segundos % 60;
    return `${String(horas).padStart(2, "0")}:${String(minutos).padStart(2, "0")}:${String(segundosRestantes).padStart(2, "0")}`;
}

export const COLOR_CONTADOR_VERDE = "#16a34a";
export const COLOR_CONTADOR_AMARILLO = "#d97706";
export const COLOR_CONTADOR_ROJO = "#dc2626";

/**
 * Color del contador según la proporción de tiempo restante sobre el
 * planificado efectivo:
 *   > 2/3 -> verde (queda casi todo)
 *   > 1/3 y <= 2/3 -> amarillo
 *   <= 1/3 -> rojo (cerca del límite)
 * Retorna null cuando no hay planificado válido (sin color).
 */
export function colorContador(
    segundosRestantes: number,
    segundosPlanificados: number | null | undefined
): string | null {
    if (!segundosPlanificados || segundosPlanificados <= 0) return null;

    const proporcion = Math.max(0, segundosRestantes) / segundosPlanificados;

    if (proporcion > 2 / 3) return COLOR_CONTADOR_VERDE;
    if (proporcion > 1 / 3) return COLOR_CONTADOR_AMARILLO;
    return COLOR_CONTADOR_ROJO;
}

function partesLima(fecha: Date) {
    const fmt = new Intl.DateTimeFormat("en-US", {
        timeZone: "America/Lima",
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        weekday: "short",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: false,
    });
    const parts = fmt.formatToParts(fecha);
    const get = (t: string) => parts.find((p) => p.type === t)?.value ?? "0";
    // weekday: Mon, Tue...
    const wdStr = get("weekday");
    const map: Record<string, number> = { Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6 };
    const wd = map[wdStr] ?? new Date(fecha.toLocaleString("en-US", { timeZone: "America/Lima" })).getDay();
    const hour = parseInt(get("hour"), 10);
    const minute = parseInt(get("minute"), 10);
    const second = parseInt(get("second"), 10);
    const year = parseInt(get("year"), 10);
    const month = parseInt(get("month"), 10);
    const day = parseInt(get("day"), 10);
    return { wd, hour, minute, second, year, month, day };
}

/**
 * Calcula segundos laborales entre dos instantes (America/Lima).
 * Útil para interpolación sin drift: snapshotSec - laborales(snapshotAhora, now).
 */
function partesHora(hora: string): [number, number] {
    const [h, m] = hora.split(":").map((valor) => parseInt(valor, 10));
    return [
        Number.isFinite(h) ? h : 0,
        Number.isFinite(m) ? m : 0,
    ];
}

export function segundosLaboralesEntre(
    inicio: Date,
    fin: Date,
    horario: HorarioSemanal = HORARIO_POR_DEFECTO
): number {
    if (fin <= inicio) return 0;
    let total = 0;
    // Iterar por día en zona Lima. Para rangos cortos (<1 día) es 1 iter.
    // Normalizar a fecha Lima
    const cur = new Date(inicio);
    const end = new Date(fin);
    // Limitar loop a 90 días para evitar costo si snapshot muy viejo (no debería pasar, poll cada 30s)
    let guard = 0;
    while (cur < end && guard < 90) {
        const { wd, year, month, day } = partesLima(cur);
        let jornada: { start: Date; end: Date } | null = null;
        // partesLima usa la convención JS (0=domingo, 1=lunes...6=sábado);
        // el backend guarda 0=lunes...6=domingo.
        const diaHorario = wd === 0 ? 6 : wd - 1;
        const configuracionDia = horario[diaHorario];
        // Construir jornada en UTC a partir de partes Lima -> convertir a UTC via Date con offset aproximado
        // Simplificado: usar Date UTC con componentes Lima y luego ajustar con offset Lima (UTC-5 sin DST)
        // Lima no tiene DST (UTC-5 todo el año) -> podemos usar offset fijo -5h
        const offsetHoras = 5;
        if (configuracionDia?.activo) {
            const [horaInicio, minutoInicio] = partesHora(configuracionDia.hora_inicio);
            const [horaFin, minutoFin] = partesHora(configuracionDia.hora_fin);
            const s = new Date(
                Date.UTC(year, month - 1, day, horaInicio + offsetHoras, minutoInicio, 0)
            );
            const e = new Date(
                Date.UTC(year, month - 1, day, horaFin + offsetHoras, minutoFin, 0)
            );
            if (e > s) {
                jornada = { start: s, end: e };
            }
        }
        if (jornada) {
            const segIni = cur > jornada.start ? cur : jornada.start;
            const segFin = end < jornada.end ? end : jornada.end;
            if (segFin > segIni) total += Math.floor((segFin.getTime() - segIni.getTime()) / 1000);
        }
        // avanzar al siguiente día 00:00 Lima
        const nextDayLima = new Date(Date.UTC(year, month - 1, day + 1, offsetHoras, 0, 0));
        // si end está dentro del mismo día y jornada ya evaluada, break
        if (nextDayLima > end) break;
        cur.setTime(nextDayLima.getTime());
        guard++;
    }
    return Math.max(0, total);
}
