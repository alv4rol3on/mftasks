"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import CrearReaperturaModal from "@/components/tareas/CrearReaperturaModal";
import CrearSolicitudModal from "@/components/cliente/CrearSolicitudModal";
import { useToast } from "@/components/ui/Toast";
import type { Reapertura, Task } from "@/lib/types";
import styles from "@/app/(dashboard)/tareas/Tareas.module.css";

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
  return Number.isNaN(valor.getTime())
    ? "-"
    : fmtFechaBandeja.format(valor).replace(",", "");
}

const ordenFechaDesc = (tareas: Task[]) =>
  [...tareas].sort(
    (a, b) =>
      new Date(b.fecha_creacion).getTime() -
      new Date(a.fecha_creacion).getTime()
  );

type Props = {
  tareas: Task[];
  titulo: string;
  cargando?: boolean;
  error?: string | null;
  onReintentar?: () => void;
  seleccionId: number | null;
  onSeleccionChange: (id: number) => void;
  filtros?: ReactNode;
  onActualizar?: () => void | Promise<void>;
  onAbrirCompleta: (tarea: Task) => void;
  textoAbrir?: string;
  accionesFooter?: (tarea: Task) => ReactNode;
  ordenar?: (tareas: Task[]) => Task[];
  mensajeVacio?: string;
};

export default function OutlookSolicitudes({
  tareas,
  titulo,
  cargando = false,
  error,
  onReintentar,
  seleccionId,
  onSeleccionChange,
  filtros,
  onActualizar,
  onAbrirCompleta,
  textoAbrir = "Abrir solicitud completa",
  accionesFooter,
  ordenar = ordenFechaDesc,
  mensajeVacio,
}: Props) {
  const [busquedaLocal, setBusquedaLocal] = useState("");
  const [mostrarDetalleMovil, setMostrarDetalleMovil] = useState(false);
  const [menuTareaId, setMenuTareaId] = useState<number | null>(null);
  const [modalReaperturaAbierto, setModalReaperturaAbierto] = useState(false);
  const [solicitudRepetir, setSolicitudRepetir] = useState<Task | null>(null);
  const menuWrapRef = useRef<HTMLDivElement>(null);
  const { showToast } = useToast();

  const tareasFiltradas = useMemo(() => {
    const termino = busquedaLocal.trim().toLocaleLowerCase("es");
    const coincidencias = [...tareas].filter((tarea) => {
      if (!termino) return true;
      return [
        tarea.asunto,
        tarea.ticket,
        tarea.solicitante_nombre,
        tarea.equipo_nombre,
        tarea.campana_nombre,
        tarea.subcampana_nombre,
      ].some((valor) =>
        String(valor ?? "").toLocaleLowerCase("es").includes(termino)
      );
    });
    return ordenar(coincidencias);
  }, [tareas, busquedaLocal, ordenar]);

  const tareaSeleccionada =
    tareasFiltradas.find((tarea) => tarea.id === seleccionId) ??
    tareasFiltradas[0] ??
    null;

  const progreso = tareaSeleccionada
    ? Math.max(0, Math.min(100, Math.round(Number(tareaSeleccionada.progreso) || 0)))
    : 0;
  const subtareasActivas = (tareaSeleccionada?.subtareas ?? []).filter(
    (subtarea) => subtarea.activo !== false
  );
  const subtareasCompletadas = subtareasActivas.filter(
    (subtarea) => subtarea.estado === "SOLUCIONADO"
  ).length;
  const puedeCrearReapertura =
    tareaSeleccionada?.estado === "SOLUCIONADO" &&
    tareaSeleccionada?.puede_crear_reapertura === true;
  const puedeVolverSolicitar =
    tareaSeleccionada?.estado === "RECHAZADO" &&
    tareaSeleccionada?.puede_volver_solicitar === true;
  const mostrarMenu = puedeCrearReapertura || puedeVolverSolicitar;
  const menuAbierto =
    menuTareaId !== null && menuTareaId === tareaSeleccionada?.id;

  useEffect(() => {
    if (menuTareaId === null) return;

    const cerrar = (event: MouseEvent) => {
      if (!menuWrapRef.current?.contains(event.target as Node)) {
        setMenuTareaId(null);
      }
    };
    const cerrarEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMenuTareaId(null);
    };

    document.addEventListener("mousedown", cerrar);
    document.addEventListener("keydown", cerrarEscape);
    return () => {
      document.removeEventListener("mousedown", cerrar);
      document.removeEventListener("keydown", cerrarEscape);
    };
  }, [menuTareaId]);

  const handleReaperturaCreada = async (reapertura: Reapertura) => {
    showToast(
      `Reapertura creada: ${reapertura.tarea_ticket ?? `#${reapertura.tarea}`}`,
      "success"
    );
    await onActualizar?.();
  };

  return (
    <div className={styles.outlookRoot}>
      <section className={styles.outlookSection} aria-label={titulo}>
        <div
          className={`${styles.outlookLayout} ${
            mostrarDetalleMovil ? styles.outlookMobileDetailOpen : ""
          }`}
        >
          <aside
            className={styles.outlookList}
            aria-label={`Lista de ${titulo.toLowerCase()}`}
          >
            <div className={styles.outlookListHeader}>
              <strong>{titulo}</strong>
              <span>
                {tareasFiltradas.length}{" "}
                {tareasFiltradas.length === 1 ? "solicitud" : "solicitudes"}
              </span>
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
                    <button
                      type="button"
                      className={styles.retryButton}
                      onClick={onReintentar}
                    >
                      Reintentar
                    </button>
                  )}
                </div>
              ) : tareasFiltradas.length === 0 ? (
                <div className={styles.outlookEmpty}>
                  <strong>{mensajeVacio ?? "No hay solicitudes"}</strong>
                  <span>
                    {busquedaLocal
                      ? "No se encontraron coincidencias con tu búsqueda."
                      : "Esta bandeja no tiene solicitudes."}
                  </span>
                </div>
              ) : (
                tareasFiltradas.map((tarea) => {
                  const seleccionada = tareaSeleccionada?.id === tarea.id;
                  return (
                    <button
                      type="button"
                      key={tarea.id}
                      className={`${styles.outlookItem} ${
                        seleccionada ? styles.outlookItemSelected : ""
                      }`}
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
                        {tarea.solicitante_nombre ||
                          tarea.equipo_nombre ||
                          "Sin solicitante"}
                      </span>
                      <span className={styles.outlookItemBottom}>
                        <span className={styles.outlookStatus}>
                          {String(tarea.estado).replaceAll("_", " ")}
                        </span>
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
                  {mostrarMenu && (
                    <div className={styles.outlookMenuWrap} ref={menuWrapRef}>
                      <button
                        type="button"
                        className={styles.outlookMenuButton}
                        aria-label="Opciones de la solicitud"
                        aria-haspopup="menu"
                        aria-expanded={menuAbierto}
                        onClick={() =>
                          setMenuTareaId(
                            menuAbierto ? null : tareaSeleccionada?.id ?? null
                          )
                        }
                      >
                        ⋮
                      </button>
                      {menuAbierto && (
                        <div
                          className={styles.outlookMenu}
                          role="menu"
                          aria-label="Opciones de la solicitud"
                        >
                          {puedeCrearReapertura && (
                            <button
                              type="button"
                              role="menuitem"
                              className={styles.outlookMenuItem}
                              onClick={() => {
                                setMenuTareaId(null);
                                setModalReaperturaAbierto(true);
                              }}
                            >
                              Crear reapertura
                            </button>
                          )}
                          {puedeVolverSolicitar && (
                            <button
                              type="button"
                              role="menuitem"
                              className={styles.outlookMenuItem}
                              onClick={() => {
                                setMenuTareaId(null);
                                setSolicitudRepetir(tareaSeleccionada);
                              }}
                            >
                              Volver a solicitar
                            </button>
                          )}
                        </div>
                      )}
                    </div>
                  )}
                  <div className={styles.outlookDetailHeading}>
                    <span className={styles.outlookDetailTicket}>
                      {tareaSeleccionada.ticket ?? `Solicitud #${tareaSeleccionada.id}`}
                    </span>
                    <h2>{tareaSeleccionada.asunto}</h2>
                    <p>
                      {tareaSeleccionada.campana_nombre || "Sin campaña"}
                      {tareaSeleccionada.subcampana_nombre
                        ? ` / ${tareaSeleccionada.subcampana_nombre}`
                        : ""}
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
                      <div>
                        <span>Solicitante</span>
                        <strong>{tareaSeleccionada.solicitante_nombre || "No especificado"}</strong>
                      </div>
                      <div>
                        <span>Equipo asignado</span>
                        <strong>{tareaSeleccionada.equipo_nombre || "Sin equipo"}</strong>
                      </div>
                      <div>
                        <span>Fecha de solicitud</span>
                        <strong>{formatearFechaBandeja(tareaSeleccionada.fecha_creacion)}</strong>
                      </div>
                      <div>
                        <span>Fecha de entrega aproximada</span>
                        <strong>
                          {tareaSeleccionada.fecha_entrega_aproximada
                            ? new Intl.DateTimeFormat("es-PE", {
                                timeZone: "America/Lima",
                                dateStyle: "medium",
                              }).format(new Date(tareaSeleccionada.fecha_entrega_aproximada))
                            : "Sin fecha definida"}
                        </strong>
                      </div>
                      <div>
                        <span>Prioridad</span>
                        <strong>{tareaSeleccionada.prioridad || "No definida"}</strong>
                      </div>
                      <div>
                        <span>Progreso</span>
                        <strong>{progreso}%</strong>
                      </div>
                    </div>
                  </section>

                  <section className={styles.outlookInfoSection}>
                    <div className={styles.outlookSectionTitle}>
                      <h3>Progreso de la solicitud</h3>
                      <strong>{progreso}%</strong>
                    </div>
                    <div className={styles.outlookProgressTrack}>
                      <span style={{ width: `${progreso}%` }} />
                    </div>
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
                            <span
                              className={
                                subtarea.estado === "SOLUCIONADO"
                                  ? styles.outlookSubtaskDone
                                  : styles.outlookSubtaskDot
                              }
                            />
                            <span>
                              {(subtarea as { descripcion_subtarea?: string; id: number })
                                .descripcion_subtarea || `Subtarea #${subtarea.id}`}
                            </span>
                            <small>{String(subtarea.estado).replaceAll("_", " ")}</small>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className={styles.outlookMuted}>
                        Esta solicitud no tiene subtareas activas.
                      </p>
                    )}
                  </section>

                  <div className={styles.outlookDetailActions}>
                    {accionesFooter?.(tareaSeleccionada)}
                    <button
                      type="button"
                      className={styles.outlookOpenButton}
                      onClick={() => onAbrirCompleta(tareaSeleccionada)}
                    >
                      {textoAbrir}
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
        {modalReaperturaAbierto && tareaSeleccionada && (
          <CrearReaperturaModal
            tarea={tareaSeleccionada}
            onClose={() => setModalReaperturaAbierto(false)}
            onCreated={handleReaperturaCreada}
          />
        )}
        <CrearSolicitudModal
          open={solicitudRepetir !== null}
          solicitudInicial={solicitudRepetir}
          titulo="Volver a solicitar"
          textoEnviar="Enviar solicitud"
          onClose={() => setSolicitudRepetir(null)}
          onCreated={(nueva) => {
            if (nueva?.ticket) {
              showToast(`Solicitud enviada: ${nueva.ticket}`, "success");
            }
            void onActualizar?.();
          }}
        />
      </section>
    </div>
  );
}
