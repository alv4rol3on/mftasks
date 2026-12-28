import type { CalendarioPorFecha, TramoLaboral } from "./calendarioLaboral";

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
    calendario: CalendarioPorFecha
): number {
    if (fin <= inicio) return 0;
    let total = 0;
    const cur = new Date(inicio);
    const end = new Date(fin);
    let guard = 0;
    // Lima no tiene DST (UTC-5 todo el año).
    const offsetHoras = 5;

    while (cur < end && guard < 90) {
        const { year, month, day } = partesLima(cur);
        const fechaKey = `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
        const tramos: TramoLaboral[] = calendario[fechaKey] ?? [];

        for (const tramo of tramos) {
            const [horaInicio, minutoInicio] = partesHora(tramo.hora_inicio);
            const [horaFin, minutoFin] = partesHora(tramo.hora_fin);
            const s = new Date(
                Date.UTC(year, month - 1, day, horaInicio + offsetHoras, minutoInicio, 0)
            );
            const e = new Date(
                Date.UTC(year, month - 1, day, horaFin + offsetHoras, minutoFin, 0)
            );
            if (e <= s) continue;
            const segIni = cur > s ? cur : s;
            const segFin = end < e ? end : e;
            if (segFin > segIni) {
                total += Math.floor((segFin.getTime() - segIni.getTime()) / 1000);
            }
        }

        const nextDayLima = new Date(Date.UTC(year, month - 1, day + 1, offsetHoras, 0, 0));
        if (nextDayLima > end) break;
        cur.setTime(nextDayLima.getTime());
        guard++;
    }
    return Math.max(0, total);
}
