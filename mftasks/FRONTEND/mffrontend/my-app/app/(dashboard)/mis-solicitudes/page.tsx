"use client";
import { useTasksWebSocket } from "@/app/providers/TasksWebSocketProvider";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { Task } from "@/lib/types";
import { useToast } from "@/components/ui/Toast";
import CrearSolicitudModal from "@/components/cliente/CrearSolicitudModal";
import TaskDetailClienteModal from "@/components/cliente/TaskDetailClienteModal";
import OutlookSolicitudes from "@/app/(dashboard)/tareas/OutlookSolicitudes";
import FiltrosDesplegables from "@/components/filtros/FiltrosDesplegables";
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
import filterStyles from "@/components/tareas/TaskFilters.module.css";
import tareasStyles from "@/app/(dashboard)/tareas/Tareas.module.css";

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
  const [openCrear, setOpenCrear] = useState(false);
  const [seleccionesPorBandeja, setSeleccionesPorBandeja] = useState<
    Record<Tab, number | null>
  >({ abiertas: null, cerradas: null });
  const [modalId, setModalId] = useState<number | null>(null);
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

  useEffect(() => {
    const user = getUsuarioActual();

    if (!user) {
      router.replace("/");
    }
  }, [router]);

  const cargar = useCallback(async () => {
    const construirParams = (
      estados: EstadoFiltro[],
      opciones: typeof OPCIONES_ESTADO_SOLICITUD_ABIERTAS,
      defecto: EstadoFiltro[],
      fechas?: { desde: string; hasta: string }
    ) => {
      const params = new URLSearchParams();

      params.set("mis_solicitudes", "1");
      params.set("filtrar_estados", "1");

      const normalizados = normalizarEstados(estados, opciones);

      normalizados.forEach((estado) => params.append("estado", estado));
      if (fechas?.desde) params.set("desde", fechas.desde);
      if (fechas?.hasta) params.set("hasta", fechas.hasta);
      if (fechas && (fechas.desde || fechas.hasta)) {
        params.set("campo_fecha", "creacion");
      }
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
    (!esAbiertas &&
      (desdeCerradas !== rangoCerradasInicial.desde ||
        hastaCerradas !== rangoCerradasInicial.hasta));

  const handleEstadoChange = (seleccion: EstadoFiltro[]) => {
    const normalizados = normalizarEstados(seleccion, opcionesActivas);

    if (esAbiertas) {
      setFiltroAbiertas(normalizados);
    } else {
      setFiltroCerradas(normalizados);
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
  };

  const selectedModal = useMemo(
    () =>
      [...tareasAbiertas, ...tareasCerradas].find(
        (t) => t.id === modalId
      ) ?? null,
    [tareasAbiertas, tareasCerradas, modalId]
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
    <div className={tareasStyles.outlookPage}>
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

      <div className={tareasStyles.outlookFill} style={{ marginTop: 12 }}>
        <OutlookSolicitudes
          tareas={esAbiertas ? tareasAbiertas : tareasCerradas}
          titulo={esAbiertas ? "Solicitudes abiertas" : "Solicitudes cerradas"}
          error={error}
          onReintentar={() => void cargar()}
          seleccionId={seleccionesPorBandeja[tab]}
          onSeleccionChange={(id) =>
            setSeleccionesPorBandeja((actual) => ({ ...actual, [tab]: id }))
          }
          onActualizar={() => cargar()}
          onAbrirCompleta={(t) => setModalId(t.id)}
          textoAbrir="Ver detalle completo"
          mensajeVacio={
            caps.puedeCrearSolicitudes
              ? "No se han encontrado solicitudes"
              : "Debido a su nivel de usuario, no cuenta con los permisos para crear solicitudes"
          }
          filtros={
            <FiltrosDesplegables
              hayFiltros={hayFiltros}
              ariaLabel="Abrir filtros de mis solicitudes"
            >
              <section
                className={`${filterStyles.filters} ${filterStyles.compact}`}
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
            </FiltrosDesplegables>
          }
        />
      </div>

      <CrearSolicitudModal
        open={openCrear}
        onClose={() => setOpenCrear(false)}
        onCreated={() => {
          cargar();
        }}
      />

      <TaskDetailClienteModal
        key={selectedModal?.id ?? "none"}
        tarea={selectedModal}
        onClose={() => setModalId(null)}
        onRefresh={cargar}
      />
    </div>
  );
}
