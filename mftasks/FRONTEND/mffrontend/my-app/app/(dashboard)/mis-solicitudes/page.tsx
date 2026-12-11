"use client";
import { useTasksWebSocket } from "@/app/providers/TasksWebSocketProvider";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { Task } from "@/lib/types";
import { useToast } from "@/components/ui/Toast";
import CrearSolicitudModal from "@/components/cliente/CrearSolicitudModal";
import TaskDetailClienteModal from "@/components/cliente/TaskDetailClienteModal";
import ClienteSolicitudesTable from "@/components/solicitudes/ClienteSolicitudesTable";
import MultiSelectCheckbox from "@/components/ui/MultiSelectCheckbox";
import Tabs from "@/components/ui/Tabs";
import { getUsuarioActual } from "@/lib/auth";
import {
  ESTADOS_SOLICITUD_ABIERTAS_POR_DEFECTO,
  ESTADOS_SOLICITUD_CERRADAS_POR_DEFECTO,
  OPCIONES_ESTADO_SOLICITUD_ABIERTAS,
  OPCIONES_ESTADO_SOLICITUD_CERRADAS,
  estadosIguales,
  normalizarEstados,
} from "@/lib/estadosTarea";
import type { EstadoFiltro } from "@/lib/services/tareasService";
import { useCapacidades } from "@/components/CapacidadesProvider";

type Tab = "abiertas" | "cerradas";

const ESTADOS_MONITOREADOS = new Set([
  "EN_DESARROLLO",
  "REAPERTURA_PENDIENTE",
  "EN_REVISION_FINAL",
]);

export default function MisSolicitudesPage() {
  const router = useRouter();
  const {
    eventos,
    subtareaEventos,
    observarTarea,
    dejarDeObservarTarea,
    wsDisponible,
  } = useTasksWebSocket();
  const [tab, setTab] = useState<Tab>("abiertas");
  const [tareasAbiertas, setTareasAbiertas] = useState<Task[]>([]);
  const [tareasCerradas, setTareasCerradas] = useState<Task[]>([]);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [filtroAbiertas, setFiltroAbiertas] = useState<EstadoFiltro[]>(
    ESTADOS_SOLICITUD_ABIERTAS_POR_DEFECTO
  );
  const [filtroCerradas, setFiltroCerradas] = useState<EstadoFiltro[]>(
    ESTADOS_SOLICITUD_CERRADAS_POR_DEFECTO
  );
  const [busqueda, setBusqueda] = useState("");
  const [busquedaDebounced, setBusquedaDebounced] = useState("");
  const [openCrear, setOpenCrear] = useState(false);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const { showToast } = useToast();
  const { caps } = useCapacidades();
  const esAbiertas = tab === "abiertas";
  const opcionesActivas = esAbiertas
    ? OPCIONES_ESTADO_SOLICITUD_ABIERTAS
    : OPCIONES_ESTADO_SOLICITUD_CERRADAS;
  const filtroActivo = esAbiertas ? filtroAbiertas : filtroCerradas;
  const defaultActivo = esAbiertas
    ? ESTADOS_SOLICITUD_ABIERTAS_POR_DEFECTO
    : ESTADOS_SOLICITUD_CERRADAS_POR_DEFECTO;
  const tareasActivas = esAbiertas ? tareasAbiertas : tareasCerradas;

  useEffect(() => {
    const t = setTimeout(() => setBusquedaDebounced(busqueda), 350);
    return () => clearTimeout(t);
  }, [busqueda]);

  useEffect(() => {
    const user = getUsuarioActual();

    if (!user) {
      router.replace("/");
    }
  }, [router]);

  const cargar = useCallback(async () => {
    const q = busquedaDebounced.trim();

    const construirParams = (
      estados: EstadoFiltro[],
      opciones: typeof OPCIONES_ESTADO_SOLICITUD_ABIERTAS,
      defecto: EstadoFiltro[]
    ) => {
      const params = new URLSearchParams();
      params.set("mis_solicitudes", "1");
      const normalizados = normalizarEstados(estados, opciones);
      const efectivos = normalizados.length > 0 ? normalizados : defecto;
      efectivos.forEach((estado) => params.append("estado", estado));
      if (q) params.set("search", q);
      return params;
    };

    const ordenar = (data: Task[]) =>
      [...data].sort(
        (a, b) =>
          new Date(b.fecha_creacion).getTime() -
          new Date(a.fecha_creacion).getTime()
      );

    try {
      const [abiertasData, cerradasData] = await Promise.all([
        apiFetch<Task[]>(
          `/api/tasks/tasks/?${construirParams(
            filtroAbiertas,
            OPCIONES_ESTADO_SOLICITUD_ABIERTAS,
            ESTADOS_SOLICITUD_ABIERTAS_POR_DEFECTO
          ).toString()}`
        ),
        apiFetch<Task[]>(
          `/api/tasks/tasks/?${construirParams(
            filtroCerradas,
            OPCIONES_ESTADO_SOLICITUD_CERRADAS,
            ESTADOS_SOLICITUD_CERRADAS_POR_DEFECTO
          ).toString()}`
        ),
      ]);

      setTareasAbiertas(ordenar(abiertasData));
      setTareasCerradas(ordenar(cerradasData));
      setError(null);
    } catch (e) {
      const msg = (e as Error).message;
      setError(msg);
      showToast(msg, "error");
    } finally {
      setCargando(false);
    }
  }, [filtroAbiertas, filtroCerradas, busquedaDebounced, showToast]);

  useEffect(() => {
    cargar();
  }, [cargar]);

  useEffect(() => {
    if (wsDisponible) return;
    const intervalo = setInterval(() => {
      void cargar();
    }, 30000);
    return () => clearInterval(intervalo);
  }, [wsDisponible, cargar]);

  const idsTareas = useMemo(() => {
    const relevantes = (lista: Task[]) =>
      lista
        .filter((t) => ESTADOS_MONITOREADOS.has(t.estado))
        .map((t) => t.id);

    return [
      ...new Set([...relevantes(tareasAbiertas), ...relevantes(tareasCerradas)]),
    ];
  }, [tareasAbiertas, tareasCerradas]);

  const idsTareasKey = idsTareas.join(",");

  useEffect(() => {
    const ids = idsTareasKey
      ? idsTareasKey.split(",").map(Number)
      : [];

    ids.forEach((id) => observarTarea(id));

    return () => {
      ids.forEach((id) => dejarDeObservarTarea(id));
    };
  }, [idsTareasKey, observarTarea, dejarDeObservarTarea]);

  useEffect(() => {
    if (
      Object.keys(eventos).length === 0 &&
      Object.keys(subtareaEventos).length === 0
    ) {
      return;
    }

    const aplicar = (lista: Task[]) =>
      lista.map((tarea) => {
        const evento = eventos[tarea.id];

        let actualizada = tarea;

        if (evento && evento.type === "task_status_changed") {
          actualizada = {
            ...actualizada,
            estado: evento.estado_nuevo
              ? String(evento.estado_nuevo)
              : actualizada.estado,
            progreso:
              typeof evento.progreso === "number"
                ? String(evento.progreso)
                : actualizada.progreso,
            activo:
              typeof evento.activo === "boolean"
                ? evento.activo
                : actualizada.activo,
          };
        }

        if (actualizada.subtareas?.length) {
          actualizada = {
            ...actualizada,
            subtareas: actualizada.subtareas.map((s) => {
              const eventoSub = subtareaEventos[s.id];

              if (!eventoSub || eventoSub.type !== "subtask_status_changed") {
                return s;
              }

              return {
                ...s,
                estado: eventoSub.estado_nuevo
                  ? String(eventoSub.estado_nuevo)
                  : s.estado,
                activo:
                  typeof eventoSub.activo === "boolean"
                    ? eventoSub.activo
                    : s.activo,
              };
            }),
          };
        }

        return actualizada;
      });

    setTareasAbiertas(aplicar);
    setTareasCerradas(aplicar);
  }, [eventos, subtareaEventos]);

  const hayFiltros =
    !estadosIguales(filtroActivo, defaultActivo) || !!busqueda;

  const handleEstadoChange = (seleccion: EstadoFiltro[]) => {
    const normalizados = normalizarEstados(seleccion, opcionesActivas);
    const efectivos = normalizados.length > 0 ? normalizados : defaultActivo;

    if (esAbiertas) {
      setFiltroAbiertas(efectivos);
    } else {
      setFiltroCerradas(efectivos);
    }
  };

  const limpiarFiltros = () => {
    if (esAbiertas) {
      setFiltroAbiertas(ESTADOS_SOLICITUD_ABIERTAS_POR_DEFECTO);
    } else {
      setFiltroCerradas(ESTADOS_SOLICITUD_CERRADAS_POR_DEFECTO);
    }
    setBusqueda("");
  };

  const selected = useMemo(
    () =>
      [...tareasAbiertas, ...tareasCerradas].find(
        (t) => t.id === selectedId
      ) ?? null,
    [tareasAbiertas, tareasCerradas, selectedId]
  );

  if (cargando) {
    return <div>Cargando solicitudes…</div>;
  }

  if (error) {
    return (
      <div style={{ color: "var(--color-danger)" }}>
        Error: {error}
      </div>
    );
  }

  return (
    <div>
      {/* ENCABEZADO - patron admin */}
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: 12,
          marginBottom: 12,
        }}
      >
        <h2 className="text-lg font-medium" style={{ margin: 0 }}>Mis solicitudes</h2>
      </div>
      {caps.puedeCrearSolicitudes && (
        <div
          style={{
            display: "flex",
            justifyContent: "flex-end",
            marginBottom: 12,
          }}
        >
          <button
            onClick={() => setOpenCrear(true)}
            style={{
              background: "var(--color-brand)",
              color: "var(--color-on-accent)",
              padding: "8px 16px",
              borderRadius: "var(--radius-control)",
              border: "1px solid var(--color-brand)",
              cursor: "pointer",
              fontWeight: 700,
              fontSize: 13,
            }}
          >
            + Nueva solicitud
          </button>
        </div>
      )}

      <Tabs
        ariaLabel="Vistas de mis solicitudes"
        items={[
          { id: "abiertas", label: "Abiertas" },
          { id: "cerradas", label: "Cerradas" },
        ]}
        value={tab}
        onChange={(id) => setTab(id as Tab)}
      />

      {/* FILTROS patron admin */}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", marginTop: 12, marginBottom: 12 }}>
        <MultiSelectCheckbox
          options={opcionesActivas}
          value={filtroActivo}
          onChange={(seleccion) =>
            handleEstadoChange(seleccion as EstadoFiltro[])
          }
          textPrefix="Estado"
          buttonStyle={{ minWidth: 160 }}
        />
        <input
          value={busqueda}
          onChange={(e) => setBusqueda(e.target.value)}
          placeholder="Buscar por ticket, asunto, descripción..."
          style={{ border: "1px solid var(--color-border)", borderRadius: 8, padding: "8px 12px", fontSize: 13, minWidth: 240, flex: 1 }}
        />
        {hayFiltros && (
          <button
            onClick={limpiarFiltros}
            style={{ border: "1px solid var(--color-border)", background: "var(--color-background)", color: "var(--color-text)", borderRadius: 8, padding: "8px 12px", fontSize: 12, cursor: "pointer" }}
          >
            Limpiar
          </button>
        )}
      </div>

      <ClienteSolicitudesTable
        tareas={tareasActivas}
        onSelect={(t) => setSelectedId(t.id)}
        puedeCrearSolicitudes={caps.puedeCrearSolicitudes}
      />
      
      <CrearSolicitudModal
        open={openCrear}
        onClose={() => setOpenCrear(false)}
        onCreated={() => {
          cargar();
        }}
      />

      <TaskDetailClienteModal
        key={selected?.id ?? "none"}
        tarea={selected}
        onClose={() => setSelectedId(null)}
        onRefresh={cargar}
      />
    </div>
  );
}
