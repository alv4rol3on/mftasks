"use client";

import { formatearTiempo, segundosLaboralesEntre, colorContador } from "@/lib/tiempoLaboral";
import { useContador } from "./ContadoresProvider";
import { useEffect, useState, useRef } from "react";
import { apiFetch } from "@/lib/api";
import { useCalendarioLaboral } from "@/lib/horarioLaboral";

interface TaskCountdownProps {
  tareaId: number;
  estado?: string | null;
  tiempoTomadoFormateado?: string | null;
}

interface ContadorResponseFallback {
  activo: boolean;
  pausado: boolean;
  finalizado: boolean;
  segundos_restantes: number;
  con_retraso?: boolean;
  segundos_retraso?: number | null;
  tiempo_tomado_segundos: number | null;
  segundos_extra?: number | null;
  tiempo_planificado_segundos?: number | null;
  tiempo_planificado_efectivo_segundos?: number | null;
  incluye_sabado?: boolean;
  servidor_ahora: string;
}

type Snap = {
  raw: ContadorResponseFallback;
  serverAhora: Date;
  recibidoEnCliente: number;
};

function ahoraServidorEstimado(snap: Snap): Date {
  const transcurrido = Math.max(0, Date.now() - snap.recibidoEnCliente);
  return new Date(snap.serverAhora.getTime() + transcurrido);
}

const COLOR_RETRASO = "var(--color-danger)";

function BadgeExtra({ segundos }: { segundos: number }) {
  if (!segundos || segundos <= 0) return null;
  return <span style={{ marginLeft: 6, background: "color-mix(in srgb, var(--color-detail-header) 10%, var(--color-background))", color: "var(--color-detail-header)", border: "1px solid color-mix(in srgb, var(--color-detail-header) 26%, var(--color-background))", padding: "1px 6px", borderRadius: 999, fontSize: 10, fontWeight: 700, whiteSpace: "nowrap" }}>+{formatearTiempo(segundos)} anticipado</span>;
}

function TextoExcedido({ segundos, extra }: { segundos: number; extra: number }) {
  return (
    <span style={{ display: "inline-flex", alignItems: "center", flexWrap: "wrap", gap: 4, color: COLOR_RETRASO, fontWeight: 700 }}>
      ⏱ +{formatearTiempo(segundos)} excedido<BadgeExtra segundos={extra} />
    </span>
  );
}

export default function TaskCountdown({
  tareaId,
  estado,
  tiempoTomadoFormateado,
}: TaskCountdownProps) {
  const ctxData = useContador(tareaId);
  const conProvider = ctxData !== undefined;
  const horario = useCalendarioLaboral();
  const requiereContadorEnVivo = !estado || estado === "EN_DESARROLLO";

  // Fallback aislado (hooks siempre declarados): snapshot + interpolación sin drift.
  // displaySec es "firmado": positivo = restante, negativo = excedido.
  const [snapshot, setSnapshot] = useState<Snap | null>(null);
  const [displaySec, setDisplaySec] = useState<number | null>(null);
  const snapshotRef = useRef<Snap | null>(null);

  useEffect(() => {
    snapshotRef.current = snapshot;
  }, [snapshot]);

  useEffect(() => {
    if (conProvider) return;
    if (!requiereContadorEnVivo) return;
    let cancelado = false;
    let poll: ReturnType<typeof setInterval> | null = null;
    let tick: ReturnType<typeof setInterval> | null = null;
    let lastFetch = 0;

    const baseFirmada = (raw: ContadorResponseFallback) =>
      raw.con_retraso ? -(raw.segundos_retraso ?? 0) : raw.segundos_restantes;

    const cargar = async () => {
      if (Date.now() - lastFetch < 2000) return;
      lastFetch = Date.now();
      try {
        const data = await apiFetch<ContadorResponseFallback>(`/api/tasks/tasks/${tareaId}/contador/`);
        if (cancelado) return;
        const recibidoEnCliente = Date.now();
        const snap: Snap = {
          raw: data,
          serverAhora: data.servidor_ahora
            ? new Date(data.servidor_ahora)
            : new Date(recibidoEnCliente),
          recibidoEnCliente,
        };
        setSnapshot(snap);
        if (!snap.raw.activo || snap.raw.pausado || snap.raw.finalizado || snap.raw.tiempo_tomado_segundos !== null) {
          setDisplaySec(baseFirmada(snap.raw));
        } else {
          const elapsed = segundosLaboralesEntre(
            snap.serverAhora,
            ahoraServidorEstimado(snap),
            horario
          );
          setDisplaySec(baseFirmada(snap.raw) - elapsed);
        }
      } catch (e) {
        console.error("Error cargando contador:", e);
      }
    };

    cargar();
    poll = setInterval(cargar, 30000);
    tick = setInterval(() => {
      const snap = snapshotRef.current;
      if (!snap) return;
      if (!snap.raw.activo || snap.raw.pausado || snap.raw.finalizado || snap.raw.tiempo_tomado_segundos !== null) return;
      const elapsed = segundosLaboralesEntre(
        snap.serverAhora,
        ahoraServidorEstimado(snap),
        horario
      );
      setDisplaySec(baseFirmada(snap.raw) - elapsed);
    }, 1000);

    const onVis = () => {
      if (document.visibilityState === "visible" && Date.now() - lastFetch > 5000) cargar();
    };
    document.addEventListener("visibilitychange", onVis);
    return () => {
      cancelado = true;
      if (poll) clearInterval(poll);
      if (tick) clearInterval(tick);
      document.removeEventListener("visibilitychange", onVis);
    };
  }, [tareaId, conProvider, requiereContadorEnVivo, horario]);

  if (estado === "SOLUCIONADO" || estado === "EN_REVISION_FINAL") {
    return (
      <span style={{ display: "inline-flex", alignItems: "center", flexWrap: "wrap", gap: 4 }}>
        Tiempo tomado: {tiempoTomadoFormateado ?? "—"}
      </span>
    );
  }

  if (estado === "CANCELADO") return <span>Cancelada</span>;
  if (estado === "RECHAZADO") return <span>Sin temporizador</span>;
  if (estado === "REAPERTURA_PENDIENTE") return <span>En reapertura</span>;
  if (estado === "STAND_BY") return <span>En pausa</span>;
  if (estado === "APROBADO") return <span>Aún no iniciada</span>;
  if (estado === "EN_ESPERA_SUPERIORES" || estado === "EN_ESPERA_EQUIPO") {
    return <span>Sin temporizador</span>;
  }

  if (conProvider) {
    if (ctxData === null) return <span>Calculando...</span>;
    const extra = ctxData.segundos_extra ?? 0;
    if (ctxData.tiempo_tomado_segundos !== null) {
      return <span style={{ display: "inline-flex", alignItems: "center", flexWrap: "wrap", gap: 4 }}>Tiempo tomado: {formatearTiempo(ctxData.tiempo_tomado_segundos)}<BadgeExtra segundos={extra} /></span>;
    }
    if (ctxData.con_retraso) {
      return <TextoExcedido segundos={ctxData.segundos_retraso ?? 0} extra={extra} />;
    }
    if (ctxData.pausado) return <span style={{ display: "inline-flex", alignItems: "center", flexWrap: "wrap", gap: 4 }}>En pausa<BadgeExtra segundos={extra} /></span>;
    const planificadoProvider =
      ctxData.tiempo_planificado_efectivo_segundos ??
      ctxData.tiempo_planificado_segundos ??
      null;
    const colorProvider = colorContador(ctxData.segundos_restantes, planificadoProvider);
    return <span style={{ display: "inline-flex", alignItems: "center", flexWrap: "wrap", gap: 4, color: colorProvider ?? undefined }}>{formatearTiempo(ctxData.segundos_restantes)}<BadgeExtra segundos={extra} /></span>;
  }

  const extraFallback = snapshot?.raw.segundos_extra ?? 0;
  if (snapshot && snapshot.raw.tiempo_tomado_segundos !== null) return <span style={{ display: "inline-flex", alignItems: "center", flexWrap: "wrap", gap: 4 }}>Tiempo tomado: {formatearTiempo(snapshot.raw.tiempo_tomado_segundos)}<BadgeExtra segundos={extraFallback} /></span>;
  if (snapshot && snapshot.raw.pausado) {
    if (displaySec !== null && displaySec < 0) return <TextoExcedido segundos={-displaySec} extra={extraFallback} />;
    return <span style={{ display: "inline-flex", alignItems: "center", flexWrap: "wrap", gap: 4 }}>En pausa<BadgeExtra segundos={extraFallback} /></span>;
  }
  if (displaySec === null) return <span>Calculando...</span>;
  if (displaySec < 0) return <TextoExcedido segundos={-displaySec} extra={extraFallback} />;
  const planificadoFallback = snapshot?.raw.tiempo_planificado_efectivo_segundos ?? snapshot?.raw.tiempo_planificado_segundos ?? null;
  const colorFallback = colorContador(displaySec, planificadoFallback);
  return <span style={{ display: "inline-flex", alignItems: "center", flexWrap: "wrap", gap: 4, color: colorFallback ?? undefined }}>{formatearTiempo(displaySec)}<BadgeExtra segundos={extraFallback} /></span>;
}
