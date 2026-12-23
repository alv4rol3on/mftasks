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

const CACHE_TTL_MS = 30000;
const REFRESH_MS = 60000;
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
    const resultado: HorarioSemanal = {};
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
            hora_inicio: registro.hora_inicio?.slice(0, 5) || "",
            hora_fin: registro.hora_fin?.slice(0, 5) || "",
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
        .catch(() => cacheHorario ?? {})
        .finally(() => {
            peticionEnCurso = null;
        });

    return peticionEnCurso;
}

export function useHorarioLaboral(): HorarioSemanal {
    const [horario, setHorario] = useState<HorarioSemanal>(
        () => cacheHorario ?? {}
    );

    useEffect(() => {
        let cancelado = false;

        const cargar = () => {
            obtenerHorarioLaboral().then((data) => {
                if (!cancelado) setHorario(data);
            });
        };

        cargar();
        const intervalo = setInterval(cargar, REFRESH_MS);
        const onVisibility = () => {
            if (document.visibilityState === "visible") cargar();
        };
        document.addEventListener("visibilitychange", onVisibility);

        return () => {
            cancelado = true;
            clearInterval(intervalo);
            document.removeEventListener("visibilitychange", onVisibility);
        };
    }, []);

    return horario;
}
