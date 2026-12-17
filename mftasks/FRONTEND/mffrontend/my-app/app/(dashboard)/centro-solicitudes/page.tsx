"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import AdminSolicitudesTable from "@/components/solicitudes/AdminSolicitudesTable";
import FiltroCampanaSubcampana from "@/components/filtros/FiltroCampanaSubcampana";
import MultiSelectCheckbox from "@/components/ui/MultiSelectCheckbox";
import {
  ESTADOS_SOLICITUD_TODOS,
  OPCIONES_ESTADO_SOLICITUD,
  estadosIguales,
  normalizarEstados,
} from "@/lib/estadosTarea";
import { apiFetch } from "@/lib/api";
import { Task } from "@/lib/types";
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
  const [campoFecha, setCampoFecha] = useState<"solicitud" | "entrega">("solicitud");
  const rangoInicial = useMemo(() => rangoFechasPorDefecto(), []);
  const [desde, setDesde] = useState(rangoInicial.desde);
  const [hasta, setHasta] = useState(rangoInicial.hasta);
  const [filtroEntidad, setFiltroEntidad] = useState<number | "">("");
  const [filtroCampana, setFiltroCampana] = useState<number | "">("");
  const [filtroSubcampana, setFiltroSubcampana] = useState<number | "">("");
  const [busquedaDebounced, setBusquedaDebounced] = useState("");

  useEffect(() => {
    const t = setTimeout(() => setBusquedaDebounced(busqueda), 350);
    return () => clearTimeout(t);
  }, [busqueda]);

  useEffect(() => {
    if (!user) {
      router.replace("/");
      return;
    }
    if (!isAdmin && !esSuperior) {
      router.replace("/solicitudes");
    }
  }, [router, user, isAdmin, esSuperior]);

  const cargar = useCallback(() => {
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
      params.set(
        "campo_fecha",
        campoFecha === "entrega" ? "entrega" : "creacion"
      );
    }

    const q = busquedaDebounced.trim();
    if (q) params.set("search", q);
    if (filtroEntidad) params.set("entidad", String(filtroEntidad));
    if (filtroCampana) params.set("campana", String(filtroCampana));
    if (filtroSubcampana) params.set("subcampana", String(filtroSubcampana));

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
    campoFecha,
    busquedaDebounced,
    filtroEntidad,
    filtroCampana,
    filtroSubcampana,
  ]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    cargar();
  }, [cargar]);

  const hayFiltros =
    !estadosIguales(filtroEstado, ESTADOS_SOLICITUD_TODOS) ||
    Boolean(busqueda) ||
    campoFecha !== "solicitud" ||
    desde !== rangoInicial.desde ||
    hasta !== rangoInicial.hasta ||
    filtroEntidad !== "" ||
    filtroCampana !== "" ||
    filtroSubcampana !== "";

  const limpiarFiltros = () => {
    setFiltroEstado(ESTADOS_SOLICITUD_TODOS);
    setBusqueda("");
    setCampoFecha("solicitud");
    setFiltroEntidad("");
    setFiltroCampana("");
    setFiltroSubcampana("");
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
          {tareas.length} resultado{tareas.length === 1 ? "" : "s"} · Solo
          lectura
        </span>
      </div>

      <div
        style={{
          display: "flex",
          gap: 8,
          flexWrap: "wrap",
          alignItems: "center",
          marginBottom: 12,
        }}
      >
        <FiltroCampanaSubcampana
          entidadId={filtroEntidad}
          onEntidadChange={setFiltroEntidad}
          campanaId={filtroCampana}
          subcampanaId={filtroSubcampana}
          onChange={({ campanaId, subcampanaId }) => {
            setFiltroCampana(campanaId);
            setFiltroSubcampana(subcampanaId);
          }}
        />
        <MultiSelectCheckbox
          options={OPCIONES_ESTADO_SOLICITUD}
          value={filtroEstado}
          onChange={(seleccion) =>
            setFiltroEstado(
              normalizarEstados(
                seleccion as EstadoFiltro[],
                OPCIONES_ESTADO_SOLICITUD
              )
            )
          }
          textPrefix="Estado"
          buttonStyle={{ minWidth: 160 }}
        />
        <select
          value={campoFecha}
          onChange={(e) =>
            setCampoFecha(e.target.value as "solicitud" | "entrega")
          }
          title="Campo de fecha a filtrar"
          aria-label="Campo de fecha a filtrar"
          style={{
            border: "1px solid var(--color-border)",
            borderRadius: 8,
            padding: "8px 12px",
            fontSize: 13,
            minWidth: 160,
            background: "var(--color-select)",
            color: "var(--color-text)",
            colorScheme: "light dark",
          }}
        >
          <option value="solicitud">Fecha de solicitud</option>
          <option value="entrega">Fecha de entrega</option>
        </select>
        <label
          style={{
            display: "flex",
            alignItems: "center",
            gap: 6,
            fontSize: 12,
            color: "var(--color-text-secondary)",
          }}
        >
          Desde
          <input
            type="date"
            value={desde}
            max={hasta || undefined}
            onChange={(e) => setDesde(e.target.value)}
            style={{
              border: "1px solid var(--color-border)",
              borderRadius: 8,
              padding: "8px 12px",
              fontSize: 13,
              background: "var(--color-select)",
              color: "var(--color-text)",
              colorScheme: "light dark",
            }}
          />
        </label>
        <label
          style={{
            display: "flex",
            alignItems: "center",
            gap: 6,
            fontSize: 12,
            color: "var(--color-text-secondary)",
          }}
        >
          Hasta
          <input
            type="date"
            value={hasta}
            min={desde || undefined}
            onChange={(e) => setHasta(e.target.value)}
            style={{
              border: "1px solid var(--color-border)",
              borderRadius: 8,
              padding: "8px 12px",
              fontSize: 13,
              background: "var(--color-select)",
              color: "var(--color-text)",
              colorScheme: "light dark",
            }}
          />
        </label>
        <input
          value={busqueda}
          onChange={(e) => setBusqueda(e.target.value)}
          placeholder="Buscar por ticket, asunto, descripción..."
          style={{
            border: "1px solid var(--color-border)",
            borderRadius: 8,
            padding: "8px 12px",
            fontSize: 13,
            minWidth: 240,
            flex: 1,
          }}
        />
        {hayFiltros && (
          <button
            onClick={limpiarFiltros}
            style={{
              border: "1px solid var(--color-border)",
              background: "var(--color-background)",
              color: "var(--color-text)",
              borderRadius: 8,
              padding: "8px 12px",
              fontSize: 12,
              cursor: "pointer",
            }}
          >
            Limpiar
          </button>
        )}
      </div>

      <AdminSolicitudesTable
        tareas={tareas}
        onReload={cargar}
        soloLectura={!isAdmin}
      />
    </div>
  );
}
