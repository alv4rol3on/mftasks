"use client";

import { useEffect, useState } from "react";
import {
  fechaAInput,
  obtenerCalendarioLaboral,
  type CalendarioPorFecha,
} from "./calendarioLaboral";

export type { CalendarioPorFecha };

const CACHE_TTL_MS = 30000;
const REFRESH_MS = 60000;

let cacheCalendario: CalendarioPorFecha | null = null;
let cacheAt = 0;
let peticionEnCurso: Promise<CalendarioPorFecha> | null = null;
const listeners = new Set<() => void>();

export function invalidarHorarioLaboral() {
  cacheCalendario = null;
  cacheAt = 0;
  for (const listener of listeners) listener();
}

function rangoActual() {
  const hoy = new Date();
  const desde = new Date(hoy);
  desde.setDate(desde.getDate() - 7);
  const hasta = new Date(hoy);
  hasta.setDate(hasta.getDate() + 31);
  return { desde: fechaAInput(desde), hasta: fechaAInput(hasta) };
}

async function cargarCalendario(): Promise<CalendarioPorFecha> {
  const { desde, hasta } = rangoActual();
  return obtenerCalendarioLaboral(desde, hasta);
}

export async function obtenerHorarioLaboral(): Promise<CalendarioPorFecha> {
  if (cacheCalendario && Date.now() - cacheAt < CACHE_TTL_MS) {
    return cacheCalendario;
  }
  if (peticionEnCurso) return peticionEnCurso;

  peticionEnCurso = cargarCalendario()
    .then((calendario) => {
      cacheCalendario = calendario;
      cacheAt = Date.now();
      return calendario;
    })
    .catch(() => cacheCalendario ?? {})
    .finally(() => {
      peticionEnCurso = null;
    });

  return peticionEnCurso;
}

export function useCalendarioLaboral(): CalendarioPorFecha {
  const [calendario, setCalendario] = useState<CalendarioPorFecha>(
    () => cacheCalendario ?? {}
  );

  useEffect(() => {
    let cancelado = false;

    const cargar = () => {
      obtenerHorarioLaboral().then((data) => {
        if (!cancelado) setCalendario(data);
      });
    };

    cargar();
    listeners.add(cargar);
    const intervalo = setInterval(cargar, REFRESH_MS);
    const onVisibility = () => {
      if (document.visibilityState === "visible") cargar();
    };
    document.addEventListener("visibilitychange", onVisibility);

    return () => {
      cancelado = true;
      listeners.delete(cargar);
      clearInterval(intervalo);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, []);

  return calendario;
}
