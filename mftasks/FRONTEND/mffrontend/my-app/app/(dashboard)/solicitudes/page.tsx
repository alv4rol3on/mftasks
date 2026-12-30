"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import TaskModal from "@/components/solicitudes/TaskModal";
import OutlookSolicitudes from "@/app/(dashboard)/tareas/OutlookSolicitudes";
import FiltrosDesplegables from "@/components/filtros/FiltrosDesplegables";
import { useCatalogos } from "@/components/CatalogosProvider";
import tareasStyles from "@/app/(dashboard)/tareas/Tareas.module.css";
import AdminSolicitudesTable from "@/components/solicitudes/AdminSolicitudesTable";
import FiltroCampanaSubcampana from "@/components/filtros/FiltroCampanaSubcampana";
import MultiSelectCheckbox from "@/components/ui/MultiSelectCheckbox";
import {
  ESTADOS_SOLICITUD_POR_DEFECTO,
  ESTADOS_SOLICITUD_TODOS,
  OPCIONES_ESTADO_SOLICITUD,
  estadosIguales,
  normalizarEstados,
} from "@/lib/estadosTarea";
import { apiFetch } from "@/lib/api";
import { EquipoInfo, Task } from "@/lib/types";
import type {
  AprobarReaperturaPayload,
  EstadoFiltro,
} from "@/lib/services/tareasService";
import { getUsuarioActual } from "@/lib/auth";
import { rangoFechasPorDefecto } from "@/lib/fechas";
import RefreshButton from "@/components/ui/RefreshButton";
import PageLoader from "@/components/ui/PageLoader";

export default function SolicitudesPage() {
  const router = useRouter();
  const [tareas, setTareas] = useState<Task[]>([]);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [seleccionId, setSeleccionId] = useState<number | null>(null);
  const [modalId, setModalId] = useState<number | null>(null);
  const { prioridadOrdenMap } = useCatalogos();

  const user = getUsuarioActual();
  const isAdmin = user?.tipo_usuario === "ADMINISTRADOR";

  // filtros
  const estadoPorDefecto = isAdmin
    ? ESTADOS_SOLICITUD_TODOS
    : ESTADOS_SOLICITUD_POR_DEFECTO;
  const [filtroEstado, setFiltroEstado] =
    useState<EstadoFiltro[]>(estadoPorDefecto);
  const [campoFecha, setCampoFecha] = useState<"solicitud" | "entrega">("solicitud");
  const rangoInicial = useMemo(() => rangoFechasPorDefecto(), []);
  const [desde, setDesde] = useState(rangoInicial.desde);
  const [hasta, setHasta] = useState(rangoInicial.hasta);
  const [filtroEntidad, setFiltroEntidad] = useState<number | "">("");
  const [filtroCampana, setFiltroCampana] = useState<number | "">("");
  const [filtroSubcampana, setFiltroSubcampana] = useState<number | "">("");
  const [perteneceEquipo, setPerteneceEquipo] = useState<boolean | null>(null);
  const [cargandoEquipo, setCargandoEquipo] = useState(true);

  // La protección de acceso la resuelve el guard central (redirige a perfil).
  useEffect(() => {
    if (!getUsuarioActual()) {
      router.replace("/");
      return;
    }
    if (isAdmin) {
      router.replace("/centro-solicitudes");
    }
  }, [router, isAdmin]);

  useEffect(() => {
    if (!user || isAdmin) {
      setPerteneceEquipo(true);
      setCargandoEquipo(false);
      return;
    }

    apiFetch<EquipoInfo[] | { results: EquipoInfo[] }>(
      "/api/usuarios/equipos/"
    )
      .then((data) => {
        const equipos = Array.isArray(data)
          ? data
          : data.results ?? [];

        const pertenece = equipos.some((equipo) => {
          if (!equipo.activo) return false;

          // Verificar pertenencia activa
          if (equipo.mi_estado === "ACTIVO") return true;

          return equipo.miembros?.some(
            (m) =>
              m.id_usuario === user.id &&
              m.estado === "ACTIVO"
          ) ?? false;
        });

        setPerteneceEquipo(pertenece);
      })
      .catch((e) => {
        setError((e as Error).message);
      })
      .finally(() => {
        setCargandoEquipo(false);
      });
  }, [user?.id, isAdmin]);


  const cargar = useCallback(() => {
    if (isAdmin) return;
    setCargando(true);
    const params = new URLSearchParams();
    // La bandeja de aprobación (no-admin) muestra solicitudes nuevas y
    // reaperturas pendientes. El Centro de solicitudes (admin) filtra por
    // estado y rango de fechas directamente en el servidor.
    if (!isAdmin) {
      params.set("bandeja", "1");
    } else {
      normalizarEstados(filtroEstado, OPCIONES_ESTADO_SOLICITUD).forEach(
        (estado) => params.append("estado", estado)
      );
    }

    if (isAdmin) {
      if (desde) params.set("desde", desde);
      if (hasta) params.set("hasta", hasta);
      if (desde || hasta) {
        params.set(
          "campo_fecha",
          campoFecha === "entrega" ? "entrega" : "creacion"
        );
      }
    }

    if (filtroEntidad) params.set("entidad", String(filtroEntidad));
    if (filtroCampana) params.set("campana", String(filtroCampana));
    if (filtroSubcampana) params.set("subcampana", String(filtroSubcampana));
    apiFetch<Task[]>(`/api/tasks/tasks/?${params.toString()}`)
      .then((data) => {
        setError(null);
        const ordenadas = [...data].sort((a, b) => new Date(b.fecha_creacion).getTime() - new Date(a.fecha_creacion).getTime());
        setTareas(ordenadas);
      })
      .catch((e) => setError((e as Error).message))
      .finally(() => setCargando(false));
  }, [
    filtroEntidad,
    filtroCampana,
    filtroSubcampana,
    isAdmin,
    filtroEstado,
    campoFecha,
    desde,
    hasta,
  ]);

  {/*const aprobar = async (tarea: Task) => {
    setError(null);
    try {
      await apiFetch(`/api/tasks/tasks/${tarea.id}/aprobar/`, { method: "POST" });
      await cargar();
    } catch (e) {
      const msg = (e as Error).message;
      setError(msg);
      throw e;
    }
  };*/}

  const aprobar = async (tarea: Task) => {
    setError(null);

    try {
      await apiFetch(`/api/tasks/tasks/${tarea.id}/aprobar/`, {
        method: "POST",
      });
    } catch (e) {
      const msg = (e as Error).message;
      setError(msg);
      throw e;
    }
  };

  {/*const rechazar = async (tarea: Task, motivo: string) => {
    setError(null);
    try {
      await apiFetch(`/api/tasks/tasks/${tarea.id}/rechazar/`, {
        method: "POST",
        body: JSON.stringify({ motivo_rechazo: motivo }),
      });
      await cargar();
    } catch (e) {
      const msg = (e as Error).message;
      setError(msg);
      throw e;
    }
  };*/}

  const rechazar = async (tarea: Task, motivo: string) => {
    setError(null);

    try {
      await apiFetch(`/api/tasks/tasks/${tarea.id}/rechazar/`, {
        method: "POST",
        body: JSON.stringify({
          motivo_rechazo: motivo,
        }),
      });
    } catch (e) {
      const msg = (e as Error).message;
      setError(msg);
      throw e;
    }
  };

  const aprobarReapertura = async (
    tarea: Task,
    payload: AprobarReaperturaPayload
  ) => {
    setError(null);

    try {
      await apiFetch(`/api/tasks/tasks/${tarea.id}/aprobar-reapertura/`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
    } catch (e) {
      const msg = (e as Error).message;
      setError(msg);
      throw e;
    }
  };

  const rechazarReapertura = async (tarea: Task, motivo: string) => {
    setError(null);

    try {
      await apiFetch(`/api/tasks/tasks/${tarea.id}/rechazar-reapertura/`, {
        method: "POST",
        body: JSON.stringify({ motivo }),
      });
    } catch (e) {
      const msg = (e as Error).message;
      setError(msg);
      throw e;
    }
  };

  useEffect(() => {
    cargar();
  }, [cargar]);

  const hayFiltros =
    !estadosIguales(filtroEstado, estadoPorDefecto) ||
    (isAdmin &&
      (campoFecha !== "solicitud" ||
        desde !== rangoInicial.desde ||
        hasta !== rangoInicial.hasta)) ||
    filtroEntidad !== "" ||
    filtroCampana !== "" ||
    filtroSubcampana !== "";

  const limpiarFiltros = () => {
    setFiltroEstado(estadoPorDefecto);
    setCampoFecha("solicitud");
    setFiltroEntidad("");
    setFiltroCampana("");
    setFiltroSubcampana("");
    const r = rangoFechasPorDefecto();
    setDesde(r.desde);
    setHasta(r.hasta);
  };

  const ordenarSolicitudes = useCallback(
    (lista: Task[]) =>
      [...lista].sort((a, b) => {
        const pa = prioridadOrdenMap[String(a.prioridad ?? "MEDIA")] ?? 0;
        const pb = prioridadOrdenMap[String(b.prioridad ?? "MEDIA")] ?? 0;
        if (pa !== pb) return pb - pa;
        return (
          new Date(b.fecha_creacion).getTime() -
          new Date(a.fecha_creacion).getTime()
        );
      }),
    [prioridadOrdenMap]
  );

  const selectedModal = useMemo(
    () => tareas.find((t) => t.id === modalId) ?? null,
    [tareas, modalId]
  );

  const filtrosContenido = (
    <div style={{ display: "grid", gap: 10, minWidth: 0, padding: "0 12px 12px" }}>
      <FiltroCampanaSubcampana
        entidadId={filtroEntidad}
        onEntidadChange={setFiltroEntidad}
        campanaId={filtroCampana}
        subcampanaId={filtroSubcampana}
        onChange={({ campanaId, subcampanaId }) => {
          setFiltroCampana(campanaId);
          setFiltroSubcampana(subcampanaId);
        }}
        selectStyle={{ width: "100%", minWidth: 0 }}
      />
      {isAdmin && (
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
      )}
      {isAdmin && (
        <>
          <select
            value={campoFecha}
            onChange={(e) => setCampoFecha(e.target.value as "solicitud" | "entrega")}
            title="Campo de fecha a filtrar"
            aria-label="Campo de fecha a filtrar"
            style={{
              border: "1px solid var(--color-border)", borderRadius: 8, padding: "8px 12px", fontSize: 13, minWidth: 160, background: "var(--color-select)",
              color: "var(--color-text)",
              colorScheme: "light dark"
            }}
          >
            <option value="solicitud">Fecha de solicitud</option>
            <option value="entrega">Fecha de entrega</option>
          </select>
          <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12, color: "var(--color-text-secondary)" }}>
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
                colorScheme: "light dark"
              }} />
          </label>
          <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12, color: "var(--color-text-secondary)" }}>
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
                colorScheme: "light dark"
              }} />
          </label>
        </>
      )}
      {hayFiltros && (
        <button
          onClick={limpiarFiltros}
          style={{ border: "1px solid var(--color-border)", background: "var(--color-background)", color: "var(--color-text)", borderRadius: 8, padding: "8px 12px", fontSize: 12, cursor: "pointer", width: "100%" }}
        >
          Limpiar
        </button>
      )}
    </div>
  );


  if (cargando || cargandoEquipo) {
    return <PageLoader label="Cargando solicitudes…" />;
  } if (error) return <div>Error al cargar las solicitudes: {error}</div>;

  if (isAdmin) {
    return (
      <div className="solicitudes-page">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 12, marginBottom: 12 }}>
          <h2 className="text-lg font-medium" style={{ margin: 0 }}>Centro de solicitudes</h2>
          <span style={{ fontSize: 12, color: "var(--color-text-secondary)" }}>{tareas.length} resultado{tareas.length === 1 ? "" : "s"} · Solo lectura</span>
        </div>
        <div style={{ marginBottom: 12 }}>{filtrosContenido}</div>
        <AdminSolicitudesTable tareas={tareas} onReload={cargar} />
      </div>
    );
  }

  return (
    <div className={`solicitudes-page ${tareasStyles.outlookPage}`}>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          marginBottom: 12,
        }}
      >
        <h2 className="mb-4 text-lg font-medium" style={{ margin: 0 }}>
          Solicitudes recibidas
        </h2>

        <RefreshButton onClick={cargar} loading={cargando} variant="solid" />
      </div>

      {!isAdmin && tareas.length === 0 && !perteneceEquipo ? (
        <div
          style={{
            padding: 24,
            textAlign: "center",
            border: "1px solid var(--color-border)",
            borderRadius: 12,
            background: "var(--color-background)",
          }}
        >
          <p
            style={{
              color: "var(--color-text-secondary)",
              fontSize: 14,
              margin: 0,
            }}
          >
            Debes ser líder o parte de un equipo para recibir tareas.
          </p>
        </div>
      ) : (
        <>
          <OutlookSolicitudes
            tareas={tareas}
            titulo="Solicitudes recibidas"
            cargando={cargando}
            error={error}
            onReintentar={() => void cargar()}
            seleccionId={seleccionId}
            onSeleccionChange={setSeleccionId}
            onActualizar={() => cargar()}
            onAbrirCompleta={(t) => setModalId(t.id)}
            textoAbrir="Revisar solicitud"
            ordenar={ordenarSolicitudes}
            filtros={
              <FiltrosDesplegables hayFiltros={hayFiltros}>
                {filtrosContenido}
              </FiltrosDesplegables>
            }
            mensajeVacio="Por el momento no hay solicitudes pendientes para su revisión"
          />
          <TaskModal
            tarea={selectedModal}
            onClose={() => setModalId(null)}
            onAprobar={aprobar}
            onRechazar={rechazar}
            onAprobarReapertura={aprobarReapertura}
            onRechazarReapertura={rechazarReapertura}
            onReload={cargar}
          />
        </>
      )}
    </div>
  );
}
