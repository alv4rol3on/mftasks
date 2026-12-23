"use client";

import { useState } from "react";
import { useToast } from "@/components/ui/Toast";
import {
  aceptarOtorgamiento as apiAceptarOtorgamiento,
  agregarAsignadoSubtarea as apiAgregarAsignado,
  cambiarEstadoSubtarea as apiCambiar,
  crearOtorgamiento as apiCrearOtorgamiento,
  cambiarPrioridadTarea as apiCambiarPrioridad,
  completarSubtarea as apiCompletar,
  empezarSubtarea as apiEmpezar,
  inactivarSubtarea as apiInactivar,
  iniciarTarea,
  quitarAsignadoSubtarea as apiQuitarAsignado,
  reactivarSubtarea as apiReactivar,
  reabrirSubtarea as apiReabrir,
  rechazarOtorgamiento as apiRechazarOtorgamiento,
  reanudarSubtarea as apiReanudar,
  reasignarSubtarea as apiReasignar,
  type SubtaskActionResponse,
} from "@/lib/services/tareasService";
import type { Task } from "@/lib/types";

export type IniciarTareaPayload = {
  fecha_inicio: string;
  fecha_entrega_aproximada: string;
  prioridad: string;
  subtareas: { descripcion: string; asignados: number[]; peso: number }[];
  dependencias: { bloqueada: number; bloqueadora: number }[];
};

type Options = {
  cargar: () => Promise<void>;
  onSolicitudResuelta?: (tareaId: number, res?: SubtaskActionResponse) => void;
};

export function useTareaAcciones({ cargar, onSolicitudResuelta }: Options) {
  const { showToast } = useToast();
  const [accionando, setAccionando] = useState<number | null>(null);
  const [empezandoId, setEmpezandoId] = useState<number | null>(null);
  const [completandoId, setCompletandoId] = useState<number | null>(null);
  const [subtaskEnMovimiento, setSubtaskEnMovimiento] = useState<number | null>(null);

  const iniciar = async (tarea: Task, payload: IniciarTareaPayload) => {
    setAccionando(tarea.id);
    try {
      await iniciarTarea(tarea.id, payload);
      showToast("Tarea iniciada correctamente", "success");
      await cargar();
    } catch (e) {
      showToast((e as Error).message, "error");
      throw e;
    } finally {
      setAccionando(null);
    }
  };

  const empezarSubtarea = async (tareaId: number, subtareaId: number) => {
    setEmpezandoId(subtareaId);
    setSubtaskEnMovimiento(subtareaId);
    try {
      await apiEmpezar(tareaId, subtareaId);
      showToast("Subtarea iniciada", "success");
      await cargar();
    } catch (e) {
      showToast((e as Error).message, "error");
      throw e;
    } finally {
      setEmpezandoId(null);
      setSubtaskEnMovimiento(null);
    }
  };

  const completarSubtarea = async (tareaId: number, subtareaId: number) => {
    setCompletandoId(subtareaId);
    setSubtaskEnMovimiento(subtareaId);
    try {
      const res = await apiCompletar(tareaId, subtareaId);
      showToast("Subtarea completada", "success");
      await cargar();
      onSolicitudResuelta?.(tareaId, res);
    } catch (e) {
      showToast((e as Error).message, "error");
      throw e;
    } finally {
      setCompletandoId(null);
      setSubtaskEnMovimiento(null);
    }
  };

  const cambiarEstadoSubtarea = async (
    tareaId: number,
    subtareaId: number,
    nuevoEstado: string,
    motivo?: string,
    estadoActual?: string
  ) => {
    setSubtaskEnMovimiento(subtareaId);
    try {
      if (nuevoEstado === "STAND_BY" && !motivo) {
        throw new Error("Motivo obligatorio para STAND_BY");
      }
      const res = await apiCambiar(tareaId, subtareaId, nuevoEstado, motivo, estadoActual);
      const msgs: Record<string, string> = {
        STAND_BY: "Subtarea en pausa",
        EN_DESARROLLO: estadoActual === "STAND_BY" ? "Subtarea reanudada" : "Subtarea iniciada",
        EN_ESPERA: "Subtarea reanudada a En espera",
        SOLUCIONADO: "Subtarea solucionada",
      };
      showToast(msgs[nuevoEstado] ?? "Estado actualizado", "success");
      await cargar();
      onSolicitudResuelta?.(tareaId, res);
    } catch (e) {
      showToast((e as Error).message, "error");
      throw e;
    } finally {
      setSubtaskEnMovimiento(null);
    }
  };

  const reanudarSubtarea = async (
    tareaId: number,
    subtareaId: number,
    opts?: { modo?: "continuar" | "nueva_fecha" | "mantener"; nuevaFechaEntrega?: string }
  ) => {
    setSubtaskEnMovimiento(subtareaId);
    try {
      await apiReanudar(tareaId, subtareaId, opts);
      const msgs: Record<string, string> = {
        continuar: "Subtarea reanudada: la cuenta regresiva continúa",
        nueva_fecha: "Subtarea reanudada con nueva fecha de entrega",
        mantener: "Subtarea reanudada manteniendo la fecha de entrega",
      };
      showToast(msgs[opts?.modo ?? "continuar"] ?? "Subtarea reanudada", "success");
      await cargar();
    } catch (e) {
      showToast((e as Error).message, "error");
      throw e;
    } finally {
      setSubtaskEnMovimiento(null);
    }
  };

  const reasignarSubtarea = async (tareaId: number, subtareaId: number, asignados: number[]) => {
    try {
      await apiReasignar(tareaId, subtareaId, asignados);
      showToast("Subtarea reasignada", "success");
      await cargar();
    } catch (e) {
      showToast((e as Error).message, "error");
      throw e;
    }
  };

  const agregarAsignadoSubtarea = async (tareaId: number, subtareaId: number, usuarioId: number) => {
    try {
      await apiAgregarAsignado(tareaId, subtareaId, usuarioId);
      showToast("Usuario agregado a la subtarea", "success");
      await cargar();
    } catch (e) {
      showToast((e as Error).message, "error");
      throw e;
    }
  };

  const quitarAsignadoSubtarea = async (tareaId: number, subtareaId: number, usuarioId: number) => {
    try {
      await apiQuitarAsignado(tareaId, subtareaId, usuarioId);
      showToast("Usuario quitado de la subtarea", "success");
      await cargar();
    } catch (e) {
      showToast((e as Error).message, "error");
      throw e;
    }
  };

  const cambiarPrioridad = async (tareaId: number, prioridad: string) => {
    try {
      await apiCambiarPrioridad(tareaId, prioridad);
      showToast("Prioridad actualizada", "success");
      await cargar();
    } catch (e) {
      showToast((e as Error).message, "error");
      throw e;
    }
  };

  const inactivarSubtarea = async (tareaId: number, subtareaId: number) => {
    try {
      const res = await apiInactivar(tareaId, subtareaId);
      showToast("Subtarea inactivada", "success");
      await cargar();
      onSolicitudResuelta?.(tareaId, res);
    } catch (e) {
      showToast((e as Error).message, "error");
      throw e;
    }
  };

  const reactivarSubtarea = async (tareaId: number, subtareaId: number) => {
    try {
      await apiReactivar(tareaId, subtareaId);
      showToast("Subtarea reactivada", "success");
      await cargar();
    } catch (e) {
      showToast((e as Error).message, "error");
      throw e;
    }
  };

  const reabrirSubtarea = async (
    tareaId: number,
    subtareaId: number,
    motivo: string
  ) => {
    setSubtaskEnMovimiento(subtareaId);
    try {
      await apiReabrir(tareaId, subtareaId, motivo);
      showToast("Subtarea reabierta", "success");
      await cargar();
    } catch (e) {
      showToast((e as Error).message, "error");
      throw e;
    } finally {
      setSubtaskEnMovimiento(null);
    }
  };

  const crearOtorgamiento = async (
    tareaId: number,
    subtareaId: number,
    payload: { motivo: string; destinatario: number | null }
  ) => {
    try {
      await apiCrearOtorgamiento(tareaId, subtareaId, payload);
      showToast("Solicitud de otorgamiento creada", "success");
      await cargar();
    } catch (e) {
      showToast((e as Error).message, "error");
      throw e;
    }
  };

  const aceptarOtorgamiento = async (
    tareaId: number,
    otorgamientoId: number,
    motivo: string,
    usuarioId?: number
  ) => {
    try {
      await apiAceptarOtorgamiento(tareaId, otorgamientoId, motivo, usuarioId);
      showToast("Otorgamiento aceptado", "success");
      await cargar();
    } catch (e) {
      showToast((e as Error).message, "error");
      throw e;
    }
  };

  const rechazarOtorgamiento = async (
    tareaId: number,
    otorgamientoId: number,
    motivo: string
  ) => {
    try {
      await apiRechazarOtorgamiento(tareaId, otorgamientoId, motivo);
      showToast("Otorgamiento rechazado", "success");
      await cargar();
    } catch (e) {
      showToast((e as Error).message, "error");
      throw e;
    }
  };

  return {
    accionando,
    empezandoId,
    completandoId,
    subtaskEnMovimiento,
    iniciar,
    empezarSubtarea,
    completarSubtarea,
    cambiarEstadoSubtarea,
    reanudarSubtarea,
    reasignarSubtarea,
    agregarAsignadoSubtarea,
    quitarAsignadoSubtarea,
    cambiarPrioridad,
    inactivarSubtarea,
    reactivarSubtarea,
    reabrirSubtarea,
    crearOtorgamiento,
    aceptarOtorgamiento,
    rechazarOtorgamiento,
  };
}
