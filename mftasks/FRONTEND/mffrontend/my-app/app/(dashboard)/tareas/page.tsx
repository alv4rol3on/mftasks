"use client";

import { useEffect, useMemo, useState } from "react";
import TaskTableEnDesarrollo from "@/components/tareas/TaskTableEnDesarrollo";
import TaskFilters from "@/components/tareas/TaskFilters";
import Tabs from "@/components/ui/Tabs";
import { useTasksWebSocket } from "@/app/providers/TasksWebSocketProvider";
import { useTareas } from "./hooks/useTareas";
import { rangoFechasPorDefecto } from "./utils/tareasFilters";
import { estadoIgnoraRangoFechas } from "@/lib/services/tareasService";
import { getUsuarioActual } from "@/lib/auth";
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
  OPCIONES_ESTADO_SOLICITUD,
  estadosIguales,
  normalizarEstados,
} from "@/lib/estadosTarea";
import type { EstadoFiltro, FiltrosTareas } from "@/lib/services/tareasService";
import type { OpcionEstado } from "@/lib/estadosTarea";
import styles from "./Tareas.module.css";



// Catálogo completo de estados para la vista de solicitudes de subordinados.
// Se agrega APROBADO porque no forma parte de OPCIONES_ESTADO_SOLICITUD.
const OPCIONES_ESTADO_SUBORDINADOS: OpcionEstado[] = [
  { value: "APROBADO", label: "Aprobado" },
  ...OPCIONES_ESTADO_SOLICITUD,
];

const ESTADOS_SUBORDINADOS_POR_DEFECTO: EstadoFiltro[] =
  OPCIONES_ESTADO_SUBORDINADOS.map((opcion) => opcion.value);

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
    "aprobadas" | "desarrollo" | "cerradas" | "subordinados"
  >("desarrollo");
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

  const puedeVerSolicitudesComoSuperior =
    getUsuarioActual()?.ver_solicitudes_como_superior === true;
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

  // Filtros independientes de la pestaña "Solicitudes de subordinados".
  const [busquedaSubordinados, setBusquedaSubordinados] = useState("");
  const [filtroEstadoSubordinados, setFiltroEstadoSubordinados] =
    useState<EstadoFiltro[]>(ESTADOS_SUBORDINADOS_POR_DEFECTO);
  const [desdeSubordinados, setDesdeSubordinados] = useState(rangoInicial.desde);
  const [hastaSubordinados, setHastaSubordinados] = useState(rangoInicial.hasta);
  const [filtroEntidadSubordinados, setFiltroEntidadSubordinados] =
    useState<number | "">("");
  const [filtroCampanaSubordinados, setFiltroCampanaSubordinados] =
    useState<number | "">("");
  const [filtroSubcampanaSubordinados, setFiltroSubcampanaSubordinados] =
    useState<number | "">("");
  const [filtroPrioridadSubordinados, setFiltroPrioridadSubordinados] =
    useState("");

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

  // Consulta independiente de solicitudes de usuarios subordinados.
  const filtrosSubordinados = useMemo<FiltrosTareas>(
    () => ({
      busqueda: busquedaSubordinados,
      estado: filtroEstadoSubordinados,
      desde: desdeSubordinados,
      hasta: hastaSubordinados,
      entidad: filtroEntidadSubordinados,
      campana: filtroCampanaSubordinados,
      subcampana: filtroSubcampanaSubordinados,
      prioridad: filtroPrioridadSubordinados,
      vistaSuperior: true,
    }),
    [
      busquedaSubordinados,
      filtroEstadoSubordinados,
      desdeSubordinados,
      hastaSubordinados,
      filtroEntidadSubordinados,
      filtroCampanaSubordinados,
      filtroSubcampanaSubordinados,
      filtroPrioridadSubordinados,
    ]
  );

  const {
    tareas: tareasSubordinados,
    cargando: cargandoSubordinados,
    error: errorSubordinados,
    cargar: cargarSubordinados,
  } = useTareas(
    filtrosSubordinados,
    hidratado && puedeVerSolicitudesComoSuperior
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

  // Mantiene actualizada la tabla de cerradas aunque no se observen por WebSocket.
  useEffect(() => {
    if (
      !hidratado ||
      !puedeVerSolicitudesComoSuperior ||
      wsDisponible
    ) return;

    const intervalo = setInterval(() => {
      void cargarSubordinados();
    }, 30000);

    return () => clearInterval(intervalo);
  }, [
    hidratado,
    puedeVerSolicitudesComoSuperior,
    wsDisponible,
    cargarSubordinados,
  ]);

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

  const handleEstadoChangeSubordinados = (estado: EstadoFiltro[]) => {
    setFiltroEstadoSubordinados(
      normalizarEstados(estado, OPCIONES_ESTADO_SUBORDINADOS)
    );
  };

  const hayFiltrosSubordinados =
    !estadosIguales(
      filtroEstadoSubordinados,
      ESTADOS_SUBORDINADOS_POR_DEFECTO
    ) ||
    !!busquedaSubordinados ||
    desdeSubordinados !== rangoDefecto.desde ||
    hastaSubordinados !== rangoDefecto.hasta ||
    filtroEntidadSubordinados !== "" ||
    filtroCampanaSubordinados !== "" ||
    filtroSubcampanaSubordinados !== "" ||
    filtroPrioridadSubordinados !== "";

  const handleBuscarSubordinados = (e: React.FormEvent) => {
    e.preventDefault();
    void cargarSubordinados({
      busqueda: busquedaSubordinados,
      vistaSuperior: true,
    });
  };

  const limpiarFiltrosSubordinados = () => {
    const r = rangoFechasPorDefecto();

    setFiltroEstadoSubordinados(ESTADOS_SUBORDINADOS_POR_DEFECTO);
    setDesdeSubordinados(r.desde);
    setHastaSubordinados(r.hasta);
    setBusquedaSubordinados("");
    setFiltroEntidadSubordinados("");
    setFiltroCampanaSubordinados("");
    setFiltroSubcampanaSubordinados("");
    setFiltroPrioridadSubordinados("");

    void cargarSubordinados({
      busqueda: "",
      estado: ESTADOS_SUBORDINADOS_POR_DEFECTO,
      desde: r.desde,
      hasta: r.hasta,
      entidad: "",
      campana: "",
      subcampana: "",
      prioridad: "",
      vistaSuperior: true,
    });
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
          ...(puedeVerSolicitudesComoSuperior
            ? [{ id: "subordinados", label: "Ver solicitudes como superior" }]
            : []),
        ]}
        value={tab}
        onChange={(id) =>
          setTab(
            id as "aprobadas" | "desarrollo" | "cerradas" | "subordinados"
          )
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

          {cargandoAprobadas && tareasAprobadas.length === 0 ? (
            <div className={styles.loadingPanel} aria-label="Cargando solicitudes aprobadas">
              <span className={styles.srOnly}>Cargando solicitudes aprobadas…</span>
              <div className={styles.skeletonRow} />
              <div className={styles.skeletonRow} />
            </div>
          ) : errorAprobadas && tareasAprobadas.length === 0 ? (
            <div className={`${styles.statePanel} ${styles.errorPanel}`} role="alert">
              <div>
                <strong>No se pudieron cargar las solicitudes aprobadas</strong>
                <p>{errorAprobadas}</p>
                <button type="button" className={styles.retryButton} onClick={() => cargarAprobadas()}>
                  Reintentar
                </button>
              </div>
            </div>
          ) : tareasAprobadas.length > 0 ? (
            <TaskTableEnDesarrollo tareas={tareasAprobadas} soloAprobadas />
          ) : (
            <div className={styles.statePanel}>
              <div>
                <strong>No hay solicitudes aprobadas</strong>
                <p>Las solicitudes aprobadas aparecerán aquí mientras esperan asignación.</p>
              </div>
            </div>
          )}
        </section>
      )}

      {tab === "desarrollo" && (
        <section className={styles.taskSection}>
          <header className={styles.pageHeader}>
            <div>
              <p className={styles.subtitle}>
                Seguimiento de solicitudes, subtareas, dependencias y tiempos de entrega.
              </p>
            </div>
          </header>
          <div className={styles.taskLayout}>
            <div className={styles.filtersContainer}>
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

            <div className={styles.taskContent}>
              {error && tareas.length > 0 && (
                <div className={styles.inlineError} role="alert">
                  {error}
                </div>
              )}

              {mostrarCargando ? (
                <div className={styles.loadingPanel} aria-label="Cargando tareas">
                  <span className={styles.srOnly}>Cargando tareas…</span>
                  <div className={styles.skeletonRow} />
                  <div className={styles.skeletonRow} />
                  <div className={styles.skeletonRow} />
                  <div className={styles.skeletonRow} />
                </div>
              ) : mostrarError ? (
                <div className={`${styles.statePanel} ${styles.errorPanel}`} role="alert">
                  <div>
                    <strong>No se pudieron cargar las tareas</strong>
                    <p>{error}</p>
                    <button type="button" className={styles.retryButton} onClick={() => cargar()}>
                      Reintentar
                    </button>
                  </div>
                </div>
              ) : (
                <TaskTableEnDesarrollo tareas={tareas} />
              )}
            </div>
          </div>
        </section>
      )}

      {tab === "cerradas" && (
        <section className={styles.taskSection}>
          <header className={styles.pageHeader}>
            <div>
              <p className={styles.subtitle}>
                Solicitudes cerradas (solucionadas, rechazadas o canceladas) en el rango seleccionado.
              </p>
            </div>
          </header>
          <div className={styles.taskLayout}>
            <div className={styles.filtersContainer}>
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

            <div className={styles.taskContent}>
              {errorCerradas && tareasCerradas.length > 0 && (
                <div className={styles.inlineError} role="alert">
                  {errorCerradas}
                </div>
              )}

              {mostrarCargandoCerradas ? (
                <div className={styles.loadingPanel} aria-label="Cargando solicitudes cerradas">
                  <span className={styles.srOnly}>Cargando solicitudes cerradas…</span>
                  <div className={styles.skeletonRow} />
                  <div className={styles.skeletonRow} />
                  <div className={styles.skeletonRow} />
                  <div className={styles.skeletonRow} />
                </div>
              ) : mostrarErrorCerradas ? (
                <div className={`${styles.statePanel} ${styles.errorPanel}`} role="alert">
                  <div>
                    <strong>No se pudieron cargar las solicitudes cerradas</strong>
                    <p>{errorCerradas}</p>
                    <button type="button" className={styles.retryButton} onClick={() => void cargarCerradas()}>
                      Reintentar
                    </button>
                  </div>
                </div>
              ) : tareasCerradas.length > 0 ? (
                <TaskTableEnDesarrollo tareas={tareasCerradas} />
              ) : (
                <div className={styles.statePanel}>
                  <div>
                    <strong>No hay solicitudes cerradas</strong>
                    <p>Ajusta los filtros o el rango de fechas para ver cierres anteriores.</p>
                  </div>
                </div>
              )}
            </div>
          </div>
        </section>
      )}

      {tab === "subordinados" && puedeVerSolicitudesComoSuperior && (
        <section className={styles.taskSection}>
          <header className={styles.pageHeader}>
            <div>
              <p className={styles.subtitle}>
                Solicitudes creadas por usuarios de niveles inferiores
                dentro de tu jerarquía organizacional.
              </p>
            </div>
          </header>

          <div className={styles.taskLayout}>
            <div className={styles.filtersContainer}>
              <TaskFilters
                entidadId={filtroEntidadSubordinados}
                onEntidadChange={setFiltroEntidadSubordinados}
                campanaId={filtroCampanaSubordinados}
                subcampanaId={filtroSubcampanaSubordinados}
                onCampanaChange={({ campanaId, subcampanaId }) => {
                  setFiltroCampanaSubordinados(campanaId);
                  setFiltroSubcampanaSubordinados(subcampanaId);
                }}
                estado={filtroEstadoSubordinados}
                onEstadoChange={handleEstadoChangeSubordinados}
                opcionesEstado={OPCIONES_ESTADO_SUBORDINADOS}
                prioridad={filtroPrioridadSubordinados}
                onPrioridadChange={setFiltroPrioridadSubordinados}
                desde={desdeSubordinados}
                onDesdeChange={setDesdeSubordinados}
                hasta={hastaSubordinados}
                onHastaChange={setHastaSubordinados}
                busqueda={busquedaSubordinados}
                onBusquedaChange={setBusquedaSubordinados}
                onBuscar={handleBuscarSubordinados}
                onLimpiar={limpiarFiltrosSubordinados}
                hayFiltros={hayFiltrosSubordinados}
              />
            </div>

            <div className={styles.taskContent}>
              {errorSubordinados && tareasSubordinados.length > 0 && (
                <div className={styles.inlineError} role="alert">
                  {errorSubordinados}
                </div>
              )}

              {cargandoSubordinados && tareasSubordinados.length === 0 ? (
                <div
                  className={styles.loadingPanel}
                  aria-label="Cargando solicitudes de subordinados"
                >
                  <span className={styles.srOnly}>
                    Cargando solicitudes de subordinados…
                  </span>
                  <div className={styles.skeletonRow} />
                  <div className={styles.skeletonRow} />
                  <div className={styles.skeletonRow} />
                </div>
              ) : errorSubordinados && tareasSubordinados.length === 0 ? (
                <div
                  className={`${styles.statePanel} ${styles.errorPanel}`}
                  role="alert"
                >
                  <div>
                    <strong>
                      No se pudieron cargar las solicitudes de subordinados
                    </strong>
                    <p>{errorSubordinados}</p>
                    <button
                      type="button"
                      className={styles.retryButton}
                      onClick={() => void cargarSubordinados()}
                    >
                      Reintentar
                    </button>
                  </div>
                </div>
              ) : tareasSubordinados.length > 0 ? (
                <TaskTableEnDesarrollo
                  tareas={tareasSubordinados}
                  soloLectura
                />
              ) : (
                <div className={styles.statePanel}>
                  <div>
                    <strong>No hay solicitudes de subordinados</strong>
                    <p>
                      No se encontraron solicitudes que coincidan con los filtros seleccionados.
                    </p>
                  </div>
                </div>
              )}
            </div>
          </div>
        </section>
      )}

    </div>
  );
}
