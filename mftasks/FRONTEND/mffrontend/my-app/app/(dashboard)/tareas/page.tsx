"use client";

import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import TaskFilters from "@/components/tareas/TaskFilters";
import Tabs from "@/components/ui/Tabs";
import { useTasksWebSocket } from "@/app/providers/TasksWebSocketProvider";
import { useTareas } from "./hooks/useTareas";
import { rangoFechasPorDefecto } from "./utils/tareasFilters";
import { estadoIgnoraRangoFechas } from "@/lib/services/tareasService";
import { getUsuarioActual } from "@/lib/auth";
import type { Task } from "@/lib/types";
import { crearSegmentoTarea } from "@/lib/tareaUrl";
import {
  clavePersistencia,
  guardarJson,
  leerJson,
  limpiarPersistenciaLegacy,
} from "@/lib/persistencia";
import {
  ESTADOS_EN_DESARROLLO_POR_DEFECTO,
  OPCIONES_ESTADO_EN_DESARROLLO,
  ESTADOS_SOLICITUD_CERRADAS_POR_DEFECTO,
  ESTADOS_TAREA_POR_DEFECTO,
  OPCIONES_ESTADO_TAREA_CERRADAS,
  estadosIguales,
  normalizarEstados,
} from "@/lib/estadosTarea";
import type { EstadoFiltro, FiltrosTareas } from "@/lib/services/tareasService";
import styles from "./Tareas.module.css";

const fmtFechaBandeja = new Intl.DateTimeFormat("es-PE", {
  timeZone: "America/Lima",
  day: "2-digit",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

function formatearFechaBandeja(fecha: string | null | undefined): string {
  if (!fecha) return "-";
  const valor = new Date(fecha);
  return Number.isNaN(valor.getTime()) ? "-" : fmtFechaBandeja.format(valor).replace(",", "");
}

function OutlookTareas({
  tareas,
  titulo,
  cargando = false,
  error,
  onReintentar,
  seleccionId,
  onSeleccionChange,
  filtros,
}: {
  tareas: Task[];
  titulo: string;
  cargando?: boolean;
  error?: string | null;
  onReintentar?: () => void;
  seleccionId: number | null;
  onSeleccionChange: (id: number) => void;
  filtros?: ReactNode;
}) {
  const [busquedaLocal, setBusquedaLocal] = useState("");
  const [mostrarDetalleMovil, setMostrarDetalleMovil] = useState(false);

  const tareasFiltradas = useMemo(() => {
    const termino = busquedaLocal.trim().toLocaleLowerCase("es");
    return [...tareas]
      .filter((tarea) => {
        if (!termino) return true;
        return [
          tarea.asunto,
          tarea.ticket,
          tarea.solicitante_nombre,
          tarea.equipo_nombre,
          tarea.campana_nombre,
          tarea.subcampana_nombre,
        ].some((valor) => String(valor ?? "").toLocaleLowerCase("es").includes(termino));
      })
      .sort((a, b) => new Date(b.fecha_creacion).getTime() - new Date(a.fecha_creacion).getTime());
  }, [tareas, busquedaLocal]);

  const tareaSeleccionada =
    tareasFiltradas.find((tarea) => tarea.id === seleccionId) ??
    tareasFiltradas[0] ??
    null;

  const progreso = tareaSeleccionada
    ? Math.max(0, Math.min(100, Math.round(Number(tareaSeleccionada.progreso) || 0)))
    : 0;
  const subtareasActivas = (tareaSeleccionada?.subtareas ?? []).filter((subtarea) => subtarea.activo !== false);
  const subtareasCompletadas = subtareasActivas.filter((subtarea) => subtarea.estado === "SOLUCIONADO").length;

  return (
    <section className={styles.outlookSection} aria-label={titulo}>
      <div className={`${styles.outlookLayout} ${mostrarDetalleMovil ? styles.outlookMobileDetailOpen : ""}`}>
        <aside className={styles.outlookList} aria-label={`Lista de ${titulo.toLowerCase()}`}>
          <div className={styles.outlookListHeader}>
            <strong>{titulo}</strong>
            <span>{tareasFiltradas.length} {tareasFiltradas.length === 1 ? "solicitud" : "solicitudes"}</span>
          </div>

          {filtros}

          <label className={styles.outlookSearch}>
            <span className={styles.srOnly}>Buscar en esta bandeja</span>
            <span aria-hidden="true">⌕</span>
            <input
              type="search"
              value={busquedaLocal}
              onChange={(event) => setBusquedaLocal(event.target.value)}
              placeholder="Buscar solicitud..."
            />
          </label>

          <div className={styles.outlookItems}>
            {cargando && tareas.length === 0 ? (
              <div className={styles.outlookEmpty}>Cargando solicitudes...</div>
            ) : error && tareas.length === 0 ? (
              <div className={styles.outlookEmpty} role="alert">
                <strong>No se pudieron cargar las solicitudes</strong>
                <span>{error}</span>
                {onReintentar && (
                  <button type="button" className={styles.retryButton} onClick={onReintentar}>
                    Reintentar
                  </button>
                )}
              </div>
            ) : tareasFiltradas.length === 0 ? (
              <div className={styles.outlookEmpty}>
                <strong>No hay solicitudes</strong>
                <span>{busquedaLocal ? "No se encontraron coincidencias con tu búsqueda." : "Esta bandeja no tiene solicitudes."}</span>
              </div>
            ) : (
              tareasFiltradas.map((tarea) => {
                const seleccionada = tareaSeleccionada?.id === tarea.id;
                return (
                  <button
                    type="button"
                    key={tarea.id}
                    className={`${styles.outlookItem} ${seleccionada ? styles.outlookItemSelected : ""}`}
                    onClick={() => {
                      onSeleccionChange(tarea.id);
                      setMostrarDetalleMovil(true);
                    }}
                    aria-pressed={seleccionada}
                  >
                    <span className={styles.outlookItemTop}>
                      <strong>{tarea.ticket ?? `#${tarea.id}`}</strong>
                      <span>{formatearFechaBandeja(tarea.fecha_creacion)}</span>
                    </span>
                    <span className={styles.outlookItemSubject}>{tarea.asunto}</span>
                    <span className={styles.outlookItemMeta}>
                      {tarea.solicitante_nombre || tarea.equipo_nombre || "Sin solicitante"}
                    </span>
                    <span className={styles.outlookItemBottom}>
                      <span className={styles.outlookStatus}>{String(tarea.estado).replaceAll("_", " ")}</span>
                      <span>{tarea.prioridad || "Sin prioridad"}</span>
                    </span>
                  </button>
                );
              })
            )}
          </div>
        </aside>

        <article className={styles.outlookDetail} aria-live="polite">
          {tareaSeleccionada ? (
            <>
              <header className={styles.outlookDetailHeader}>
                <button
                  type="button"
                  className={styles.outlookBackButton}
                  onClick={() => setMostrarDetalleMovil(false)}
                  aria-label="Volver a la lista de solicitudes"
                >
                  <span aria-hidden="true">←</span> Bandeja
                </button>
                <div className={styles.outlookDetailHeading}>
                  <span className={styles.outlookDetailTicket}>
                    {tareaSeleccionada.ticket ?? `Solicitud #${tareaSeleccionada.id}`}
                  </span>
                  <h2>{tareaSeleccionada.asunto}</h2>
                  <p>
                    {tareaSeleccionada.campana_nombre || "Sin campaña"}
                    {tareaSeleccionada.subcampana_nombre ? ` / ${tareaSeleccionada.subcampana_nombre}` : ""}
                  </p>
                </div>
                <span className={styles.outlookStatusLarge}>
                  {String(tareaSeleccionada.estado).replaceAll("_", " ")}
                </span>
              </header>

              <div className={styles.outlookDetailBody}>
                <section className={styles.outlookInfoSection}>
                  <h3>Información general</h3>
                  <div className={styles.outlookInfoGrid}>
                    <div><span>Solicitante</span><strong>{tareaSeleccionada.solicitante_nombre || "No especificado"}</strong></div>
                    <div><span>Equipo asignado</span><strong>{tareaSeleccionada.equipo_nombre || "Sin equipo"}</strong></div>
                    <div><span>Fecha de solicitud</span><strong>{formatearFechaBandeja(tareaSeleccionada.fecha_creacion)}</strong></div>
                    <div>
                      <span>Fecha de entrega aproximada</span>
                      <strong>{tareaSeleccionada.fecha_entrega_aproximada
                        ? new Intl.DateTimeFormat("es-PE", { timeZone: "America/Lima", dateStyle: "medium" }).format(new Date(tareaSeleccionada.fecha_entrega_aproximada))
                        : "Sin fecha definida"}</strong>
                    </div>
                    <div><span>Prioridad</span><strong>{tareaSeleccionada.prioridad || "No definida"}</strong></div>
                    <div><span>Progreso</span><strong>{progreso}%</strong></div>
                  </div>
                </section>

                <section className={styles.outlookInfoSection}>
                  <div className={styles.outlookSectionTitle}>
                    <h3>Progreso de la solicitud</h3>
                    <strong>{progreso}%</strong>
                  </div>
                  <div className={styles.outlookProgressTrack}><span style={{ width: `${progreso}%` }} /></div>
                  <p className={styles.outlookSubtaskSummary}>
                    {subtareasCompletadas} de {subtareasActivas.length} subtareas completadas
                  </p>
                </section>

                <section className={styles.outlookInfoSection}>
                  <h3>Descripción</h3>
                  <p className={styles.outlookDescription}>
                    {(tareaSeleccionada as Task & { descripcion?: string }).descripcion?.trim() ||
                      "No hay una descripción disponible para esta solicitud."}
                  </p>
                </section>

                <section className={styles.outlookInfoSection}>
                  <h3>Subtareas</h3>
                  {subtareasActivas.length > 0 ? (
                    <ul className={styles.outlookSubtaskList}>
                      {subtareasActivas.map((subtarea) => (
                        <li key={subtarea.id}>
                          <span className={subtarea.estado === "SOLUCIONADO" ? styles.outlookSubtaskDone : styles.outlookSubtaskDot} />
                          <span>{(subtarea as { descripcion_subtarea?: string; id: number }).descripcion_subtarea || `Subtarea #${subtarea.id}`}</span>
                          <small>{String(subtarea.estado).replaceAll("_", " ")}</small>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className={styles.outlookMuted}>Esta solicitud no tiene subtareas activas.</p>
                  )}
                </section>

                <div className={styles.outlookDetailActions}>
                  <button
                    type="button"
                    className={styles.outlookOpenButton}
                    onClick={() => window.location.assign(`/tareas/${crearSegmentoTarea(tareaSeleccionada.asunto, tareaSeleccionada.id)}`)}
                  >
                    Abrir solicitud completa
                  </button>
                </div>
              </div>
            </>
          ) : (
            <div className={styles.outlookDetailEmpty}>
              <span aria-hidden="true">▤</span>
              <strong>Selecciona una solicitud</strong>
              <p>Su información aparecerá en este panel.</p>
            </div>
          )}
        </article>
      </div>
    </section>
  );
}

type FiltrosGuardados = {
  version: 2;
  usuarioId: number | null;
  rangoPersonalizado: boolean;
  busqueda: string;
  estado: EstadoFiltro[];
  desde: string;
  hasta: string;
  entidad: number | "";
  campana: number | "";
  subcampana: number | "";
  prioridad: string;
};

export default function TareasPage() {
  const { eventos, subtareaEventos, observarTarea, dejarDeObservarTarea, wsDisponible } = useTasksWebSocket();
  const [tab, setTab] = useState<
    "aprobadas" | "desarrollo" | "cerradas"
  >("desarrollo");
  const [seleccionesPorBandeja, setSeleccionesPorBandeja] = useState<Record<"aprobadas" | "desarrollo" | "cerradas", number | null>>({
    aprobadas: null,
    desarrollo: null,
    cerradas: null,
  });
  const [busqueda, setBusqueda] = useState("");
  const [filtroEstado, setFiltroEstado] = useState<EstadoFiltro[]>(
    ESTADOS_EN_DESARROLLO_POR_DEFECTO
  );
  const rangoInicial = useMemo(() => rangoFechasPorDefecto(), []);
  const [desde, setDesde] = useState(rangoInicial.desde);
  const [hasta, setHasta] = useState(rangoInicial.hasta);
  const [filtroEntidad, setFiltroEntidad] = useState<number | "">("");
  const [filtroCampana, setFiltroCampana] = useState<number | "">("");
  const [filtroSubcampana, setFiltroSubcampana] = useState<number | "">("");
  const [filtroPrioridad, setFiltroPrioridad] = useState("");
  const [hidratado, setHidratado] = useState(false);

  const usuarioId = useMemo(() => getUsuarioActual()?.id ?? null, []);
  const claveFiltros = useMemo(
    () => clavePersistencia("tareas:filtros", usuarioId),
    [usuarioId]
  );

  // Filtros independientes de la pestaña "Cerradas" (guardados aparte).
  const [busquedaCerradas, setBusquedaCerradas] = useState("");
  const [filtroEstadoCerradas, setFiltroEstadoCerradas] = useState<EstadoFiltro[]>(
    ESTADOS_SOLICITUD_CERRADAS_POR_DEFECTO
  );
  const [desdeCerradas, setDesdeCerradas] = useState(rangoInicial.desde);
  const [hastaCerradas, setHastaCerradas] = useState(rangoInicial.hasta);
  const [filtroEntidadCerradas, setFiltroEntidadCerradas] = useState<number | "">("");
  const [filtroCampanaCerradas, setFiltroCampanaCerradas] = useState<number | "">("");
  const [filtroSubcampanaCerradas, setFiltroSubcampanaCerradas] = useState<number | "">("");
  const [filtroPrioridadCerradas, setFiltroPrioridadCerradas] = useState("");
  const [hidratadoCerradas, setHidratadoCerradas] = useState(false);
  const claveFiltrosCerradas = useMemo(
    () => clavePersistencia("tareas:filtros:cerradas", usuarioId),
    [usuarioId]
  );

  const filtros = useMemo<FiltrosTareas>(
    () => ({
      busqueda,
      estado: filtroEstado,
      desde,
      hasta,
      entidad: filtroEntidad,
      campana: filtroCampana,
      subcampana: filtroSubcampana,
      prioridad: filtroPrioridad
    }),
    [
      busqueda,
      filtroEstado,
      desde,
      hasta,
      filtroEntidad,
      filtroCampana,
      filtroSubcampana,
      filtroPrioridad,
    ]
  );
  const { tareas, cargando, error, cargar, setTareas } = useTareas(
    filtros,
    hidratado
  );

  const filtrosCerradas = useMemo<FiltrosTareas>(
    () => ({
      busqueda: busquedaCerradas,
      estado: filtroEstadoCerradas,
      desde: desdeCerradas,
      hasta: hastaCerradas,
      entidad: filtroEntidadCerradas,
      campana: filtroCampanaCerradas,
      subcampana: filtroSubcampanaCerradas,
      prioridad: filtroPrioridadCerradas,
    }),
    [
      busquedaCerradas,
      filtroEstadoCerradas,
      desdeCerradas,
      hastaCerradas,
      filtroEntidadCerradas,
      filtroCampanaCerradas,
      filtroSubcampanaCerradas,
      filtroPrioridadCerradas,
    ]
  );
  const {
    tareas: tareasAprobadas,
    cargando: cargandoAprobadas,
    error: errorAprobadas,
    cargar: cargarAprobadas,
  } = useTareas({ estado: ["APROBADO"] }, hidratado);

  const {
    tareas: tareasCerradas,
    cargando: cargandoCerradas,
    error: errorCerradas,
    cargar: cargarCerradas,
  } = useTareas(filtrosCerradas, hidratado && hidratadoCerradas);

  // Mantiene actualizada la tabla de aprobadas incluso cuando los WebSockets
  // están disponibles; así se reflejan los cambios de estado sin esperar
  // a que el usuario modifique los filtros.
  useEffect(() => {
    if (!hidratado) return;
    const intervalo = setInterval(() => {
      void cargarAprobadas();
    }, 30000);
    return () => clearInterval(intervalo);
  }, [hidratado, cargarAprobadas]);

  useEffect(() => {
    if (!hidratado || wsDisponible) return;
    const intervalo = setInterval(() => {
      void cargar();
    }, 30000);
    return () => clearInterval(intervalo);
  }, [hidratado, wsDisponible, cargar]);

  // Restaura los filtros del usuario actual al montar o cambiar de cuenta.
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    setHidratado(false);
    limpiarPersistenciaLegacy();

    const r = rangoFechasPorDefecto();
    setBusqueda("");
    setFiltroEstado(ESTADOS_EN_DESARROLLO_POR_DEFECTO);
    setDesde(r.desde);
    setHasta(r.hasta);
    setFiltroEntidad("");
    setFiltroCampana("");
    setFiltroSubcampana("");
    setFiltroPrioridad("");

    const guardados = leerJson<Partial<FiltrosGuardados>>(claveFiltros);

    if (
      guardados &&
      guardados.version === 2 &&
      guardados.usuarioId === usuarioId
    ) {
      if (typeof guardados.busqueda === "string") setBusqueda(guardados.busqueda);

      if (Array.isArray(guardados.estado)) {
        setFiltroEstado(
          normalizarEstados(
            guardados.estado,
            OPCIONES_ESTADO_EN_DESARROLLO
          )
        );
      }

      // Las fechas solo se restauran si el usuario las personalizó; si no,
      // se usa el rango móvil actual (ayer/hoy cambian con el tiempo).
      if (guardados.rangoPersonalizado === true) {
        if (typeof guardados.desde === "string") setDesde(guardados.desde);
        if (typeof guardados.hasta === "string") setHasta(guardados.hasta);
      }

      if (typeof guardados.entidad === "number" || guardados.entidad === "") setFiltroEntidad(guardados.entidad);
      if (typeof guardados.campana === "number" || guardados.campana === "") setFiltroCampana(guardados.campana);
      if (typeof guardados.subcampana === "number" || guardados.subcampana === "") setFiltroSubcampana(guardados.subcampana);
      if (typeof guardados.prioridad === "string") setFiltroPrioridad(guardados.prioridad);
    }

    setHidratado(true);
  }, [claveFiltros, usuarioId]);
  /* eslint-enable react-hooks/set-state-in-effect */

  useEffect(() => {
    if (!hidratado) return;

    const r = rangoFechasPorDefecto();
    const rangoPersonalizado = desde !== r.desde || hasta !== r.hasta;

    const guardados: FiltrosGuardados = {
      version: 2,
      usuarioId,
      rangoPersonalizado,
      busqueda,
      estado: filtroEstado,
      desde,
      hasta,
      entidad: filtroEntidad,
      campana: filtroCampana,
      subcampana: filtroSubcampana,
      prioridad: filtroPrioridad,
    };

    guardarJson(claveFiltros, guardados);
  }, [hidratado, claveFiltros, usuarioId, busqueda, filtroEstado, desde, hasta, filtroEntidad, filtroCampana, filtroSubcampana, filtroPrioridad]);

  // Restaura los filtros de la pestaña Cerradas.
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    setHidratadoCerradas(false);

    const r = rangoFechasPorDefecto();
    setBusquedaCerradas("");
    setFiltroEstadoCerradas(ESTADOS_SOLICITUD_CERRADAS_POR_DEFECTO);
    setDesdeCerradas(r.desde);
    setHastaCerradas(r.hasta);
    setFiltroEntidadCerradas("");
    setFiltroCampanaCerradas("");
    setFiltroSubcampanaCerradas("");
    setFiltroPrioridadCerradas("");

    const guardados = leerJson<Partial<FiltrosGuardados>>(claveFiltrosCerradas);

    if (
      guardados &&
      guardados.version === 2 &&
      guardados.usuarioId === usuarioId
    ) {
      if (typeof guardados.busqueda === "string") setBusquedaCerradas(guardados.busqueda);

      if (Array.isArray(guardados.estado)) {
        setFiltroEstadoCerradas(
          normalizarEstados(guardados.estado, OPCIONES_ESTADO_TAREA_CERRADAS)
        );
      }

      if (guardados.rangoPersonalizado === true) {
        if (typeof guardados.desde === "string") setDesdeCerradas(guardados.desde);
        if (typeof guardados.hasta === "string") setHastaCerradas(guardados.hasta);
      }

      if (typeof guardados.entidad === "number" || guardados.entidad === "") setFiltroEntidadCerradas(guardados.entidad);
      if (typeof guardados.campana === "number" || guardados.campana === "") setFiltroCampanaCerradas(guardados.campana);
      if (typeof guardados.subcampana === "number" || guardados.subcampana === "") setFiltroSubcampanaCerradas(guardados.subcampana);
      if (typeof guardados.prioridad === "string") setFiltroPrioridadCerradas(guardados.prioridad);
    }

    setHidratadoCerradas(true);
  }, [claveFiltrosCerradas, usuarioId]);
  /* eslint-enable react-hooks/set-state-in-effect */

  useEffect(() => {
    if (!hidratadoCerradas) return;

    const r = rangoFechasPorDefecto();
    const rangoPersonalizado =
      desdeCerradas !== r.desde || hastaCerradas !== r.hasta;

    const guardados: FiltrosGuardados = {
      version: 2,
      usuarioId,
      rangoPersonalizado,
      busqueda: busquedaCerradas,
      estado: filtroEstadoCerradas,
      desde: desdeCerradas,
      hasta: hastaCerradas,
      entidad: filtroEntidadCerradas,
      campana: filtroCampanaCerradas,
      subcampana: filtroSubcampanaCerradas,
      prioridad: filtroPrioridadCerradas,
    };

    guardarJson(claveFiltrosCerradas, guardados);
  }, [hidratadoCerradas, claveFiltrosCerradas, usuarioId, busquedaCerradas, filtroEstadoCerradas, desdeCerradas, hastaCerradas, filtroEntidadCerradas, filtroCampanaCerradas, filtroSubcampanaCerradas, filtroPrioridadCerradas]);

  const idsTareas = useMemo(
    () =>
      tareas
        .filter((tarea) =>
          tarea.estado === "EN_DESARROLLO" ||
          tarea.estado === "REAPERTURA_PENDIENTE" ||
          tarea.estado === "EN_REVISION_FINAL"
        )
        .map((tarea) => tarea.id),
    [tareas]
  );
  const idsTareasKey = idsTareas.join(",");
  const rangoDefecto = rangoFechasPorDefecto();
  const usaRangoFechas = !estadoIgnoraRangoFechas(filtroEstado);
  const hayFiltros =
    !estadosIguales(filtroEstado, ESTADOS_EN_DESARROLLO_POR_DEFECTO) ||
    !!busqueda ||
    (usaRangoFechas && (desde !== rangoDefecto.desde || hasta !== rangoDefecto.hasta)) ||
    filtroEntidad !== "" ||
    filtroCampana !== "" ||
    filtroSubcampana !== "" ||
    filtroPrioridad !== "";

  const limpiarFiltros = () => {
    const r = rangoFechasPorDefecto();
    setFiltroEstado(ESTADOS_EN_DESARROLLO_POR_DEFECTO);
    setDesde(r.desde);
    setHasta(r.hasta);
    setBusqueda("");
    setFiltroEntidad("");
    setFiltroCampana("");
    setFiltroSubcampana("");
    setFiltroPrioridad("");
    cargar({ busqueda: "", estado: ESTADOS_TAREA_POR_DEFECTO, desde: r.desde, hasta: r.hasta, entidad: "", campana: "", subcampana: "", prioridad: "" });
  };

  const handleEstadoChange = (estado: EstadoFiltro[]) => {
    setFiltroEstado(normalizarEstados(estado, OPCIONES_ESTADO_EN_DESARROLLO));
  };

  const hayFiltrosCerradas =
    !estadosIguales(filtroEstadoCerradas, ESTADOS_SOLICITUD_CERRADAS_POR_DEFECTO) ||
    !!busquedaCerradas ||
    desdeCerradas !== rangoDefecto.desde ||
    hastaCerradas !== rangoDefecto.hasta ||
    filtroEntidadCerradas !== "" ||
    filtroCampanaCerradas !== "" ||
    filtroSubcampanaCerradas !== "" ||
    filtroPrioridadCerradas !== "";

  const limpiarFiltrosCerradas = () => {
    const r = rangoFechasPorDefecto();
    setFiltroEstadoCerradas(ESTADOS_SOLICITUD_CERRADAS_POR_DEFECTO);
    setDesdeCerradas(r.desde);
    setHastaCerradas(r.hasta);
    setBusquedaCerradas("");
    setFiltroEntidadCerradas("");
    setFiltroCampanaCerradas("");
    setFiltroSubcampanaCerradas("");
    setFiltroPrioridadCerradas("");
    void cargarCerradas({
      busqueda: "",
      estado: ESTADOS_SOLICITUD_CERRADAS_POR_DEFECTO,
      desde: r.desde,
      hasta: r.hasta,
      entidad: "",
      campana: "",
      subcampana: "",
      prioridad: "",
    });
  };

  const handleEstadoChangeCerradas = (estado: EstadoFiltro[]) => {
    setFiltroEstadoCerradas(
      normalizarEstados(estado, OPCIONES_ESTADO_TAREA_CERRADAS)
    );
  };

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

    setTareas((actuales) =>
      actuales.map((tarea) => {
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
            confirmacion_cliente:
              evento.confirmacion_cliente !== undefined
                ? evento.confirmacion_cliente
                : actualizada.confirmacion_cliente,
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
      })
    );
  }, [eventos, subtareaEventos, setTareas]);

  const handleBuscar = (e: React.FormEvent) => {
    e.preventDefault();
    cargar({ busqueda });
  };

  const handleBuscarCerradas = (e: React.FormEvent) => {
    e.preventDefault();
    void cargarCerradas({ busqueda: busquedaCerradas });
  };

  const mostrarCargando = cargando && tareas.length === 0;
  const mostrarError = !!error && tareas.length === 0;
  const mostrarCargandoCerradas = cargandoCerradas && tareasCerradas.length === 0;
  const mostrarErrorCerradas = !!errorCerradas && tareasCerradas.length === 0;

  return (
    <div className={styles.page}>
      <Tabs
        ariaLabel="Vistas de tareas"
        items={[
          { id: "aprobadas", label: "Solicitudes aprobadas" },
          { id: "desarrollo", label: "En desarrollo" },
          { id: "cerradas", label: "Cerradas" },
        ]}
        value={tab}
        onChange={(id) =>
          setTab(id as "aprobadas" | "desarrollo" | "cerradas")
        }
      />

      {tab === "aprobadas" && (
        <section aria-label="Solicitudes aprobadas" className={styles.taskSection}>
          <header className={styles.pageHeader}>
            <div>
              <p className={styles.subtitle}>
                Solicitudes que ya fueron aprobadas y aún están pendientes de asignación.
              </p>
            </div>
          </header>

          {errorAprobadas && tareasAprobadas.length > 0 && (
            <div className={styles.inlineError} role="alert">
              No se pudo actualizar la lista de aprobadas: {errorAprobadas}
            </div>
          )}

          <OutlookTareas
            tareas={tareasAprobadas}
            titulo="Solicitudes aprobadas"
            cargando={cargandoAprobadas}
            error={errorAprobadas}
            onReintentar={() => void cargarAprobadas()}
            seleccionId={seleccionesPorBandeja.aprobadas}
            onSeleccionChange={(id) => setSeleccionesPorBandeja((actual) => ({ ...actual, aprobadas: id }))}
          />
        </section>
      )}

      {tab === "desarrollo" && (
        <section className={styles.taskSection}>
          <header className={styles.pageHeader}>
            <div>
              <p className={styles.subtitle}>
                Seguimiento de las solicitudes abiertas, sus subtareas asignadas y tiempos de entrega.
              </p>
            </div>
          </header>
          <div className={styles.taskContent}>
            {error && tareas.length > 0 && (
              <div className={styles.inlineError} role="alert">{error}</div>
            )}
            <OutlookTareas
              tareas={tareas}
              titulo="Solicitudes en desarrollo"
              cargando={cargando}
              error={error}
              onReintentar={() => void cargar()}
              seleccionId={seleccionesPorBandeja.desarrollo}
              onSeleccionChange={(id) => setSeleccionesPorBandeja((actual) => ({ ...actual, desarrollo: id }))}
              filtros={
                <details className={styles.filtersDisclosure}>
                  <summary aria-label="Abrir filtros de solicitudes">
                    <span className={styles.filterIcon} aria-hidden="true">☷</span>
                    <span className={styles.filterSummaryText}>Filtros</span>
                    <span className={styles.filtersDisclosureHint}>
                      {hayFiltros ? "Aplicados" : "Filtrar"}
                    </span>
                  </summary>
                  <div className={styles.filtersDisclosureContent}>
                    <TaskFilters
                      entidadId={filtroEntidad}
                      onEntidadChange={setFiltroEntidad}
                      campanaId={filtroCampana}
                      subcampanaId={filtroSubcampana}
                      onCampanaChange={({ campanaId, subcampanaId }) => {
                        setFiltroCampana(campanaId);
                        setFiltroSubcampana(subcampanaId);
                      }}
                      estado={filtroEstado}
                      onEstadoChange={handleEstadoChange}
                      opcionesEstado={OPCIONES_ESTADO_EN_DESARROLLO}
                      prioridad={filtroPrioridad}
                      onPrioridadChange={setFiltroPrioridad}
                      desde={desde}
                      onDesdeChange={setDesde}
                      hasta={hasta}
                      onHastaChange={setHasta}
                      busqueda={busqueda}
                      onBusquedaChange={setBusqueda}
                      onBuscar={handleBuscar}
                      onLimpiar={limpiarFiltros}
                      hayFiltros={hayFiltros}
                    />
                  </div>
                </details>
              }
            />
          </div>
        </section>
      )}

      {tab === "cerradas" && (
        <section className={styles.taskSection}>
          <header className={styles.pageHeader}>
            <div>
              <p className={styles.subtitle}>
                Solicitudes cerradas (solucionadas, rechazadas o canceladas).
              </p>
            </div>
          </header>
          <div className={styles.taskContent}>
            {errorCerradas && tareasCerradas.length > 0 && (
              <div className={styles.inlineError} role="alert">{errorCerradas}</div>
            )}
            <OutlookTareas
              tareas={tareasCerradas}
              titulo="Solicitudes cerradas"
              cargando={cargandoCerradas}
              error={errorCerradas}
              onReintentar={() => void cargarCerradas()}
              seleccionId={seleccionesPorBandeja.cerradas}
              onSeleccionChange={(id) => setSeleccionesPorBandeja((actual) => ({ ...actual, cerradas: id }))}
              filtros={
                <details className={styles.filtersDisclosure}>
                  <summary aria-label="Abrir filtros de solicitudes">
                    <span className={styles.filterIcon} aria-hidden="true">☷</span>
                    <span className={styles.filterSummaryText}>Filtros</span>
                    <span className={styles.filtersDisclosureHint}>
                      {hayFiltrosCerradas ? "Aplicados" : "Filtrar"}
                    </span>
                  </summary>
                  <div className={styles.filtersDisclosureContent}>
                    <TaskFilters
                      entidadId={filtroEntidadCerradas}
                      onEntidadChange={setFiltroEntidadCerradas}
                      campanaId={filtroCampanaCerradas}
                      subcampanaId={filtroSubcampanaCerradas}
                      onCampanaChange={({ campanaId, subcampanaId }) => {
                        setFiltroCampanaCerradas(campanaId);
                        setFiltroSubcampanaCerradas(subcampanaId);
                      }}
                      estado={filtroEstadoCerradas}
                      onEstadoChange={handleEstadoChangeCerradas}
                      opcionesEstado={OPCIONES_ESTADO_TAREA_CERRADAS}
                      prioridad={filtroPrioridadCerradas}
                      onPrioridadChange={setFiltroPrioridadCerradas}
                      desde={desdeCerradas}
                      onDesdeChange={setDesdeCerradas}
                      hasta={hastaCerradas}
                      onHastaChange={setHastaCerradas}
                      busqueda={busquedaCerradas}
                      onBusquedaChange={setBusquedaCerradas}
                      onBuscar={handleBuscarCerradas}
                      onLimpiar={limpiarFiltrosCerradas}
                      hayFiltros={hayFiltrosCerradas}
                    />
                  </div>
                </details>
              }
            />
          </div>
        </section>
      )}

    </div>
  );
}
