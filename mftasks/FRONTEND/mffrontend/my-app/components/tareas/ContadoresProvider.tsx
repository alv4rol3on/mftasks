"use client";

import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, useLayoutEffect } from "react";
import { apiFetch } from "@/lib/api";
import { getUsuarioActual } from "@/lib/auth";
import {
  alCerrarSesion,
  clavePersistencia,
  limpiarPersistenciaLegacy,
} from "@/lib/persistencia";
import { segundosLaboralesEntre } from "@/lib/tiempoLaboral";
import { useCalendarioLaboral } from "@/lib/horarioLaboral";
import type { CalendarioPorFecha } from "@/lib/calendarioLaboral";

export interface ContadorResponse {
  activo: boolean;
  pausado: boolean;
  finalizado: boolean;
  segundos_restantes: number;
  con_retraso?: boolean;
  segundos_retraso?: number | null;
  tiempo_tomado_segundos: number | null;
  tiempo_neto_segundos?: number | null;
  tiempo_bruto_segundos?: number | null;
  tiempo_planificado_segundos?: number | null;
  tiempo_planificado_efectivo_segundos?: number | null;
  tiempo_planificado_original_segundos?: number | null;
  segundos_extra?: number | null;
  inicio_anticipado?: boolean;
  fecha_inicio_efectiva?: string | null;
  fecha_inicio_programada?: string | null;
  incluye_sabado?: boolean;
  fecha_entrega_aproximada: string | null;
  fecha_inicio?: string | null;
  fecha_solucion?: string | null;
  servidor_ahora: string;
}

type Snapshot = {
  raw: ContadorResponse;
  serverAhora: Date;
  recibidoEnCliente: number;
};

const ContadoresContext = createContext<Map<number, ContadorResponse | null> | null>(null);
const POLL_MS = 30000;
const VIS_DEBOUNCE_MS = 5000;

function esRecargaDePagina(): boolean {
  if (typeof performance === "undefined") return false;
  try {
    const nav = performance.getEntriesByType("navigation")[0] as
      | PerformanceNavigationTiming
      | undefined;
    return nav?.type === "reload";
  } catch {
    return false;
  }
}

/**
 * Interpola el restante usando solo segundos laborales entre el snapshot y ahora.
 * Fuera del horario laboral configurado no decrementa.
 */
function interpolate(
  snapshot: Snapshot,
  now: Date,
  horario: CalendarioPorFecha
): ContadorResponse {
  const { raw } = snapshot;
  if (
    !raw.activo ||
    raw.pausado ||
    raw.finalizado ||
    raw.tiempo_tomado_segundos !== null
  )
    return raw;
  const transcurridoCliente = Math.max(
    0,
    now.getTime() - snapshot.recibidoEnCliente
  );
  const ahoraServidor = new Date(
    snapshot.serverAhora.getTime() + transcurridoCliente
  );
  const elapsed = segundosLaboralesEntre(
    snapshot.serverAhora,
    ahoraServidor,
    horario
  );
  // Firmado: positivo = restante, negativo = excedido (continúa más allá de 0).
  const base = raw.con_retraso ? -(raw.segundos_retraso ?? 0) : raw.segundos_restantes;
  const signed = base - elapsed;
  if (signed >= 0) {
    if (signed === raw.segundos_restantes && !raw.con_retraso) return raw;
    return { ...raw, segundos_restantes: signed, con_retraso: false, segundos_retraso: 0 };
  }
  const retraso = -signed;
  if (raw.con_retraso && retraso === (raw.segundos_retraso ?? 0)) return raw;
  return { ...raw, segundos_restantes: 0, con_retraso: true, segundos_retraso: retraso };
}

function hidratar(clave: string): Map<number, Snapshot | null> {
  if (typeof window === "undefined") return new Map();
  if (esRecargaDePagina()) return new Map();
  try {
    const raw = sessionStorage.getItem(clave);
    if (!raw) return new Map();
    const parsed: {
      id: number;
      raw: ContadorResponse;
      serverAhora: string;
      recibidoEnCliente?: number;
    }[] = JSON.parse(raw);
    const m = new Map<number, Snapshot | null>();
    const ahora = Date.now();
    for (const p of parsed) {
      const recibido = p.recibidoEnCliente;
      if (
        typeof recibido !== "number" ||
        !Number.isFinite(recibido) ||
        ahora - recibido > POLL_MS * 2
      ) {
        continue;
      }
      const serverAhora = new Date(p.serverAhora);
      if (Number.isNaN(serverAhora.getTime())) continue;
      m.set(p.id, { raw: p.raw, serverAhora, recibidoEnCliente: recibido });
    }
    return m;
  } catch {
    return new Map();
  }
}

function persistir(clave: string, snapMap: Map<number, Snapshot | null>) {
  try {
    const arr = Array.from(snapMap.entries())
      .filter(([, v]) => v !== null)
      .map(([id, v]) => {
        const snap = v as Snapshot;
        return {
          id,
          raw: snap.raw,
          serverAhora: snap.serverAhora.toISOString(),
          recibidoEnCliente: snap.recibidoEnCliente,
        };
      });
    sessionStorage.setItem(clave, JSON.stringify(arr));
  } catch {
    // sessionStorage puede no estar disponible
  }
}

export function useContador(tareaId: number): ContadorResponse | null | undefined {
  const ctx = useContext(ContadoresContext);
  if (!ctx) return undefined;
  return ctx.get(tareaId) ?? null;
}

export function ContadoresProvider({
  ids,
  refreshKey,
  children,
}: {
  ids: number[];
  refreshKey?: string;
  children: React.ReactNode;
}) {
  const horario = useCalendarioLaboral();
  // Snapshot autoritativo del servidor (persistido para sobrevivir remounts/cambio de pestaña)
  const usuarioId = useMemo(() => getUsuarioActual()?.id ?? null, []);
  const claveSnapshots = useMemo(
    () => clavePersistencia("contadores", usuarioId),
    [usuarioId]
  );
  const [snapMap, setSnapMap] = useState<Map<number, Snapshot | null>>(
    () => new Map()
  );
  const [hidratado, setHidratado] = useState(false);
  const [nowTick, setNowTick] = useState<number>(() => Date.now());
  // La identidad/orden del array `ids` no debe reiniciar los efectos.
  // Normalizamos para que reordenar las filas no provoque un nuevo ciclo de polling.
  const idsUnicos = useMemo(
    () => Array.from(new Set(ids)).sort((a, b) => a - b),
    [ids]
  );
  const idsKey = idsUnicos.join(",");
  const idsRef = useRef<number[]>(idsUnicos);
  const snapMapRef = useRef<Map<number, Snapshot | null>>(snapMap);
  const lastFetchRef = useRef<number>(0);
  // Versión independiente por tarea: una respuesta antigua nunca pisa
  // una consulta que se inició después para esa misma tarea.
  const requestVersionRef = useRef<Map<number, number>>(new Map());
  const primeraRefreshRef = useRef<boolean>(true);

  // Actualizar antes de pintar para que respuestas pendientes no inserten
  // tareas que ya salieron de la vista.
  useLayoutEffect(() => {
    idsRef.current = idsUnicos;
  }, [idsKey]);

  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    limpiarPersistenciaLegacy();
    setSnapMap(hidratar(claveSnapshots));
    setHidratado(true);
  }, [claveSnapshots]);
  /* eslint-enable react-hooks/set-state-in-effect */

  useEffect(() => {
    snapMapRef.current = snapMap;
    if (hidratado) persistir(claveSnapshots, snapMap);
  }, [snapMap, claveSnapshots, hidratado]);

  useEffect(
    () =>
      alCerrarSesion(() => {
        setHidratado(false);
        setSnapMap(new Map());
      }),
    []
  );

  const cargarBatch = useCallback(async () => {
    const idsSolicitados = [...idsRef.current];
    if (idsSolicitados.length === 0) {
      setSnapMap((prev) => (prev.size === 0 ? prev : new Map()));
      return;
    }

    lastFetchRef.current = Date.now();
    const results = await Promise.all(
      idsSolicitados.map(async (id) => {
        const version = (requestVersionRef.current.get(id) ?? 0) + 1;
        requestVersionRef.current.set(id, version);
        try {
          const data = await apiFetch<ContadorResponse>(`/api/tasks/tasks/${id}/contador/`);
          return { id, version, data } as const;
        } catch {
          return { id, version, data: null } as const;
        }
      })
    );

    setSnapMap((prev) => {
      const next = new Map(prev);
      for (const { id, version, data } of results) {
        // Ignorar respuesta si la tarea dejó de estar visible o si ya se
        // inició una petición más reciente para ella.
        if (!idsRef.current.includes(id)) continue;
        if (requestVersionRef.current.get(id) !== version) continue;

        // Un error temporal no significa que el snapshot sea inválido.
        // Conservamos el último valor conocido y evitamos que el contador
        // desaparezca/reinicie por un fallo de red.
        if (data === null) continue;

        const recibidoEnCliente = Date.now();
        const serverAhora = data.servidor_ahora
          ? new Date(data.servidor_ahora)
          : new Date(recibidoEnCliente);
        if (Number.isNaN(serverAhora.getTime())) continue;

        next.set(id, { raw: data, serverAhora, recibidoEnCliente });
      }
      for (const k of Array.from(next.keys())) {
        if (!idsRef.current.includes(k)) next.delete(k);
      }
      return next;
    });
  }, []);

  useEffect(() => {
    if (!hidratado) return;

    let cancelled = false;
    let poll: ReturnType<typeof setInterval> | null = null;

    const doCargar = async () => {
      if (cancelled || idsRef.current.length === 0) return;
      if (Date.now() - lastFetchRef.current < 2000) return;
      await cargarBatch();
    };

    if (idsRef.current.length === 0) {
      // Sin IDs no debe existir polling ni peticiones de contador.
      void cargarBatch();
    } else {
      // Consulta inmediata al cambiar el conjunto de tareas visibles.
      lastFetchRef.current = 0;
      void doCargar();
      poll = setInterval(doCargar, POLL_MS);
    }

    const onVis = () => {
      if (document.visibilityState !== "visible") return;
      if (Date.now() - lastFetchRef.current < VIS_DEBOUNCE_MS) return;
      void doCargar();
    };
    document.addEventListener("visibilitychange", onVis);

    return () => {
      cancelled = true;
      if (poll) clearInterval(poll);
      document.removeEventListener("visibilitychange", onVis);
    };
  }, [idsKey, cargarBatch, hidratado]);

  // Refresco inmediato cuando cambian los datos (pausar/reanudar/completar, etc.)
  useEffect(() => {
    if (!hidratado) return;
    if (primeraRefreshRef.current) {
      primeraRefreshRef.current = false;
      return;
    }
    lastFetchRef.current = 0;
    void cargarBatch();
  }, [refreshKey, cargarBatch, hidratado]);

  // Tick por segundo: la interpolación se congela fuera de jornada laboral.
  useEffect(() => {
    const tick = setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      setNowTick(Date.now());
    }, 1000);
    return () => clearInterval(tick);
  }, []);

  // Valor mostrado = snapshot + segundos laborales transcurridos.
  const displayMap = useMemo(() => {
    const now = new Date(nowTick);
    const next = new Map<number, ContadorResponse | null>();
    const idsActuales = idsKey ? idsKey.split(",").map(Number) : [];
    for (const id of idsActuales) {
      const s = snapMap.get(id);
      next.set(id, s ? interpolate(s, now, horario) : null);
    }
    return next;
  }, [snapMap, nowTick, idsKey, horario]);

  return <ContadoresContext.Provider value={displayMap}>{children}</ContadoresContext.Provider>;
}
