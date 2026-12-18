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
import { rangoFechasPorDefecto } from "@/lib/fechas";
import layoutStyles from "@/components/filtros/FiltersLayout.module.css";
import filterStyles from "@/components/tareas/TaskFilters.module.css";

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
  const rangoCerradasInicial = useMemo(() => rangoFechasPorDefecto(), []);
  const [desdeCerradas, setDesdeCerradas] = useState(rangoCerradasInicial.desde);
  const [hastaCerradas, setHastaCerradas] = useState(rangoCerradasInicial.hasta);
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
      defecto: EstadoFiltro[],
      fechas?: { desde: string; hasta: string }
    ) => {
      const params = new URLSearchParams();
      params.set("mis_solicitudes", "1");
      const normalizados = normalizarEstados(estados, opciones);
      const efectivos = normalizados.length > 0 ? normalizados : defecto;
      efectivos.forEach((estado) => params.append("estado", estado));
      if (fechas?.desde) params.set("desde", fechas.desde);
      if (fechas?.hasta) params.set("hasta", fechas.hasta);
      if (fechas && (fechas.desde || fechas.hasta)) {
        params.set("campo_fecha", "creacion");
      }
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
            ESTADOS_SOLICITUD_CERRADAS_POR_DEFECTO,
            { desde: desdeCerradas, hasta: hastaCerradas }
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
  }, [
    filtroAbiertas,
    filtroCerradas,
    desdeCerradas,
    hastaCerradas,
    busquedaDebounced,
    showToast,
  ]);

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
    !estadosIguales(filtroActivo, defaultActivo) ||
    !!busqueda ||
    (!esAbiertas &&
      (desdeCerradas !== rangoCerradasInicial.desde ||
        hastaCerradas !== rangoCerradasInicial.hasta));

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
      const r = rangoFechasPorDefecto();
      setDesdeCerradas(r.desde);
      setHastaCerradas(r.hasta);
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

      <div className={layoutStyles.layout} style={{ marginTop: 12 }}>
        <div className={layoutStyles.filtersContainer}>
          <section
            className={filterStyles.filters}
            aria-label="Filtros de mis solicitudes"
          >
            <div className={`${filterStyles.field} ${filterStyles.shortField}`}>
              <span className={filterStyles.label}>Estado</span>
              <MultiSelectCheckbox
                options={opcionesActivas}
                value={filtroActivo}
                onChange={(seleccion) =>
                  handleEstadoChange(seleccion as EstadoFiltro[])
                }
                textPrefix="Estado"
                className={filterStyles.control}
              />
            </div>

            {!esAbiertas && (
              <>
                <label className={`${filterStyles.field} ${filterStyles.shortField}`}>
                  <span className={filterStyles.label}>Desde</span>
                  <input
                    type="date"
                    value={desdeCerradas}
                    max={hastaCerradas || undefined}
                    onChange={(e) => setDesdeCerradas(e.target.value)}
                    className={filterStyles.control}
                  />
                </label>
                <label className={`${filterStyles.field} ${filterStyles.shortField}`}>
                  <span className={filterStyles.label}>Hasta</span>
                  <input
                    type="date"
                    value={hastaCerradas}
                    min={desdeCerradas || undefined}
                    onChange={(e) => setHastaCerradas(e.target.value)}
                    className={filterStyles.control}
                  />
                </label>
              </>
            )}

            <label className={`${filterStyles.field} ${filterStyles.searchField}`}>
              <span className={filterStyles.label}>Buscar</span>
              <input
                value={busqueda}
                onChange={(e) => setBusqueda(e.target.value)}
                placeholder="Ticket, asunto o descripción..."
                className={filterStyles.control}
              />
            </label>

            <div className={filterStyles.actions}>
              {hayFiltros && (
                <button
                  type="button"
                  onClick={limpiarFiltros}
                  className={filterStyles.clearButton}
                >
                  Limpiar filtros
                </button>
              )}
            </div>
          </section>
        </div>

        <div className={layoutStyles.content}>
          <ClienteSolicitudesTable
            tareas={tareasActivas}
            onSelect={(t) => setSelectedId(t.id)}
            puedeCrearSolicitudes={caps.puedeCrearSolicitudes}
          />
        </div>
      </div>
      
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
