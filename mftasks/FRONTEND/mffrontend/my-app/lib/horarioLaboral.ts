"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";

export type HorarioDia = {
    activo: boolean;
    hora_inicio: string;
    hora_fin: string;
};

export type HorarioSemanal = Record<number, HorarioDia>;

type HorarioLaboralApi = {
    dia: number;
    activo: boolean;
    hora_inicio: string;
    hora_fin: string;
};

/** Horario de respaldo si la configuración aún no cargó o falla la petición. */
export const HORARIO_POR_DEFECTO: HorarioSemanal = {
    0: { activo: true, hora_inicio: "09:00", hora_fin: "18:00" },
    1: { activo: true, hora_inicio: "09:00", hora_fin: "18:00" },
    2: { activo: true, hora_inicio: "09:00", hora_fin: "18:00" },
    3: { activo: true, hora_inicio: "09:00", hora_fin: "18:00" },
    4: { activo: true, hora_inicio: "09:00", hora_fin: "18:00" },
    5: { activo: true, hora_inicio: "09:00", hora_fin: "13:00" },
    6: { activo: false, hora_inicio: "09:00", hora_fin: "13:00" },
};

const CACHE_TTL_MS = 30000;
let cacheHorario: HorarioSemanal | null = null;
let cacheAt = 0;
let peticionEnCurso: Promise<HorarioSemanal> | null = null;

export function invalidarHorarioLaboral() {
    cacheHorario = null;
    cacheAt = 0;
}

function normalizarHorario(
    data: HorarioLaboralApi[] | { results: HorarioLaboralApi[] }
): HorarioSemanal {
    const registros = Array.isArray(data) ? data : data.results ?? [];
    const resultado: HorarioSemanal = { ...HORARIO_POR_DEFECTO };
    for (const registro of registros) {
        if (
            typeof registro.dia !== "number" ||
            registro.dia < 0 ||
            registro.dia > 6
        ) {
            continue;
        }
        resultado[registro.dia] = {
            activo: Boolean(registro.activo),
            hora_inicio: registro.hora_inicio?.slice(0, 5) || "09:00",
            hora_fin: registro.hora_fin?.slice(0, 5) || "18:00",
        };
    }
    return resultado;
}

export async function obtenerHorarioLaboral(): Promise<HorarioSemanal> {
    if (cacheHorario && Date.now() - cacheAt < CACHE_TTL_MS) {
        return cacheHorario;
    }
    if (peticionEnCurso) return peticionEnCurso;

    peticionEnCurso = apiFetch<
        HorarioLaboralApi[] | { results: HorarioLaboralApi[] }
    >("/api/tasks/horarios-laborales/")
        .then((data) => {
            const horario = normalizarHorario(data);
            cacheHorario = horario;
            cacheAt = Date.now();
            return horario;
        })
        .catch(() => cacheHorario ?? HORARIO_POR_DEFECTO)
        .finally(() => {
            peticionEnCurso = null;
        });

    return peticionEnCurso;
}

export function useHorarioLaboral(): HorarioSemanal {
    const [horario, setHorario] = useState<HorarioSemanal>(
        () => cacheHorario ?? HORARIO_POR_DEFECTO
    );

    useEffect(() => {
        let cancelado = false;
        obtenerHorarioLaboral().then((data) => {
            if (!cancelado) setHorario(data);
        });
        return () => {
            cancelado = true;
        };
    }, []);

    return horario;
}
