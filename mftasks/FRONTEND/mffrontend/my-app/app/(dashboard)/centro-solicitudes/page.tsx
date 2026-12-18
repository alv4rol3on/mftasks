"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import AdminSolicitudesTable from "@/components/solicitudes/AdminSolicitudesTable";
import TaskFilters from "@/components/tareas/TaskFilters";
import layoutStyles from "@/components/filtros/FiltersLayout.module.css";
import {
  ESTADOS_SOLICITUD_TODOS,
  OPCIONES_ESTADO_SOLICITUD,
  estadosIguales,
  normalizarEstados,
} from "@/lib/estadosTarea";
import { apiFetch } from "@/lib/api";
import { EquipoInfo, Task } from "@/lib/types";
import type { EstadoFiltro } from "@/lib/services/tareasService";
import { getUsuarioActual } from "@/lib/auth";
import { rangoFechasPorDefecto } from "@/lib/fechas";
import PageLoader from "@/components/ui/PageLoader";

export default function CentroSolicitudesPage() {
  const router = useRouter();
  const [tareas, setTareas] = useState<Task[]>([]);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const user = getUsuarioActual();
  const isAdmin = user?.tipo_usuario === "ADMINISTRADOR";
  const esSuperior = !isAdmin && user?.ver_solicitudes_como_superior === true;

  const [filtroEstado, setFiltroEstado] =
    useState<EstadoFiltro[]>(ESTADOS_SOLICITUD_TODOS);
  const [busqueda, setBusqueda] = useState("");
  const rangoInicial = useMemo(() => rangoFechasPorDefecto(), []);
  const [desde, setDesde] = useState(rangoInicial.desde);
  const [hasta, setHasta] = useState(rangoInicial.hasta);
  const [filtroEntidad, setFiltroEntidad] = useState<number | "">("");
  const [filtroCampana, setFiltroCampana] = useState<number | "">("");
  const [filtroSubcampana, setFiltroSubcampana] = useState<number | "">("");
  const [filtroPrioridad, setFiltroPrioridad] = useState("");
  const [filtroEquipo, setFiltroEquipo] = useState<number | "">("");
  const [equipos, setEquipos] = useState<EquipoInfo[]>([]);
  const [busquedaDebounced, setBusquedaDebounced] = useState("");

  useEffect(() => {
    const t = setTimeout(() => setBusquedaDebounced(busqueda), 350);
    return () => clearTimeout(t);
  }, [busqueda]);

  useEffect(() => {
    let cancelado = false;
    apiFetch<EquipoInfo[] | { results: EquipoInfo[] }>("/api/usuarios/equipos/")
      .then((data) => {
        if (cancelado) return;
        const lista = Array.isArray(data) ? data : data.results ?? [];
        setEquipos(
          lista
            .filter((equipo) => equipo.activo !== false)
            .sort((a, b) => a.nombre.localeCompare(b.nombre))
        );
      })
      .catch(() => {
        if (!cancelado) setEquipos([]);
      });
    return () => {
      cancelado = true;
    };
  }, []);

  useEffect(() => {
    if (!user) {
      router.replace("/");
      return;
    }
    if (!isAdmin && !esSuperior) {
      router.replace("/solicitudes");
    }
  }, [router, user, isAdmin, esSuperior]);

  const cargar = useCallback((busquedaOverride?: string) => {
    setCargando(true);
    const params = new URLSearchParams();

    if (esSuperior) {
      params.set("vista_superior", "1");
    }

    normalizarEstados(filtroEstado, OPCIONES_ESTADO_SOLICITUD).forEach(
      (estado) => params.append("estado", estado)
    );

    if (desde) params.set("desde", desde);
    if (hasta) params.set("hasta", hasta);
    if (desde || hasta) {
      params.set("campo_fecha", "creacion");
    }

    const q = (busquedaOverride ?? busquedaDebounced).trim();
    if (q) params.set("search", q);
    if (filtroEntidad) params.set("entidad", String(filtroEntidad));
    if (filtroCampana) params.set("campana", String(filtroCampana));
    if (filtroSubcampana) params.set("subcampana", String(filtroSubcampana));
    if (filtroPrioridad) params.set("prioridad", filtroPrioridad);
    if (filtroEquipo) params.set("equipo", String(filtroEquipo));

    apiFetch<Task[]>(`/api/tasks/tasks/?${params.toString()}`)
      .then((data) => {
        setError(null);
        const ordenadas = [...data].sort(
          (a, b) =>
            new Date(b.fecha_creacion).getTime() -
            new Date(a.fecha_creacion).getTime()
        );
        setTareas(ordenadas);
      })
      .catch((e) => setError((e as Error).message))
      .finally(() => setCargando(false));
  }, [
    esSuperior,
    filtroEstado,
    desde,
    hasta,
    busquedaDebounced,
    filtroEntidad,
    filtroCampana,
    filtroSubcampana,
    filtroPrioridad,
    filtroEquipo,
  ]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    cargar();
  }, [cargar]);

  const hayFiltros =
    !estadosIguales(filtroEstado, ESTADOS_SOLICITUD_TODOS) ||
    Boolean(busqueda) ||
    desde !== rangoInicial.desde ||
    hasta !== rangoInicial.hasta ||
    filtroEntidad !== "" ||
    filtroCampana !== "" ||
    filtroSubcampana !== "" ||
    filtroPrioridad !== "" ||
    filtroEquipo !== "";

  const limpiarFiltros = () => {
    setFiltroEstado(ESTADOS_SOLICITUD_TODOS);
    setBusqueda("");
    setFiltroEntidad("");
    setFiltroCampana("");
    setFiltroSubcampana("");
    setFiltroPrioridad("");
    setFiltroEquipo("");
    const r = rangoFechasPorDefecto();
    setDesde(r.desde);
    setHasta(r.hasta);
  };

  if (cargando) {
    return <PageLoader label="Cargando solicitudes…" />;
  }

  if (error) {
    return <div>Error al cargar las solicitudes: {error}</div>;
  }

  return (
    <div className="solicitudes-page">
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
        <h2 className="text-lg font-medium" style={{ margin: 0 }}>
          Centro de solicitudes
        </h2>
        <span style={{ fontSize: 12, color: "var(--color-text-secondary)" }}>
          {tareas.length} resultado{tareas.length === 1 ? "" : "s"}
        </span>
      </div>

      <div className={layoutStyles.layout}>
        <div className={layoutStyles.filtersContainer}>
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
            onEstadoChange={(seleccion) =>
              setFiltroEstado(
                normalizarEstados(seleccion, OPCIONES_ESTADO_SOLICITUD)
              )
            }
            opcionesEstado={OPCIONES_ESTADO_SOLICITUD}
            equipoId={filtroEquipo}
            onEquipoChange={setFiltroEquipo}
            equipos={equipos}
            prioridad={filtroPrioridad}
            onPrioridadChange={setFiltroPrioridad}
            desde={desde}
            onDesdeChange={setDesde}
            hasta={hasta}
            onHastaChange={setHasta}
            busqueda={busqueda}
            onBusquedaChange={setBusqueda}
            onBuscar={(e) => {
              e.preventDefault();
              void cargar(busqueda);
            }}
            onLimpiar={limpiarFiltros}
            hayFiltros={hayFiltros}
          />
        </div>

        <div className={layoutStyles.content}>
          <AdminSolicitudesTable
            tareas={tareas}
            onReload={() => void cargar()}
            soloLectura={!isAdmin}
          />
        </div>
      </div>
    </div>
  );
}
