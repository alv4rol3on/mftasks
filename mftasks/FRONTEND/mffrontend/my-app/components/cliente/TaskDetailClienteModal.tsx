"use client";
import { useEffect, useState } from "react";
import { Task } from "@/lib/types";
import { apiFetch, apiFetchBlob } from "@/lib/api";
import AdjuntosTarea from "@/components/adjuntos/AdjuntosTarea";
import RichTextView from "@/components/shared/RichTextView";
import styles from "../tareas/TaskModalDesarrollo.module.css";
import HistorialTarea from "../tareas/HistorialTarea";
import TaskStatusBadge from "@/components/tareas/TaskStatusBadge";
import InformacionClientePanel from "@/components/tareas/InformacionClientePanel";
import CancelarSolicitudModal from "@/components/solicitudes/CancelarSolicitudModal";
import AgregarInformacionModal from "./AgregarInformacionModal";
import ConfirmarSolucionModal from "./ConfirmarSolucionModal";
import ReabrirSolicitudModal from "./ReabrirSolicitudModal";
import Modal from "@/components/ui/Modal";


const formatter = new Intl.DateTimeFormat("es-PE", {
  timeZone: "America/Lima",
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

const fmt = (f: string | null | undefined) => {
  if (!f) return "-";
  const d = new Date(f);
  return isNaN(d.getTime()) ? "-" : formatter.format(d);
};

const accionBtn = {
  background: "var(--color-background)",
  color: "var(--color-text)",
  border: "1px solid var(--color-border)",
  borderRadius: 8,
  padding: "7px 12px",
  cursor: "pointer",
  fontSize: 12,
  fontWeight: 600,
};

type Props = {
  tarea: Task | null;
  onClose: () => void;
  onRefresh: () => void | Promise<void>;
  soloLectura?: boolean;
};

type Accion = "cancelar" | "informacion" | "confirmar" | "reabrir" | null;

type ArchivoCierre = {
  id: number;
  nombre: string;
  url: string;
};

type CierreTarea = {
  id: number;
  contenido: string;
  autor: number | null;
  autor_nombre: string | null;
  reapertura_numero: number;
  fecha_creacion: string;
  archivos: ArchivoCierre[];
};

export default function TaskDetailClienteModal({
  tarea,
  onClose,
  onRefresh,
  soloLectura = false,
}: Props) {
  const [tab, setTab] = useState<"detalle" | "historial" | "informacion" | "cierre">("detalle");
  const [accion, setAccion] = useState<Accion>(null);
  const [descargando, setDescargando] = useState(false);
  const [descargaError, setDescargaError] = useState<string | null>(null);
  const [infoVersion, setInfoVersion] = useState(0);
  const [cierres, setCierres] = useState<CierreTarea[]>([]);
  const [cargandoCierres, setCargandoCierres] = useState(false);
  const [errorCierres, setErrorCierres] = useState<string | null>(null);
  const [archivoDescargando, setArchivoDescargando] = useState<number | null>(null);

  useEffect(() => {
    if (
      !tarea ||
      (tarea.estado !== "EN_REVISION_FINAL" &&
        tarea.estado !== "SOLUCIONADO")
    ) {
      setCierres([]);
      setCargandoCierres(false);
      setErrorCierres(null);
      return;
    }

    let vigente = true;
    setCargandoCierres(true);
    setErrorCierres(null);

    apiFetch<CierreTarea[]>(`/api/tasks/tasks/${tarea.id}/cierres/`)
      .then((data) => {
        if (vigente) setCierres(Array.isArray(data) ? data : []);
      })
      .catch((error) => {
        if (vigente) setErrorCierres((error as Error).message || "No se pudo cargar la respuesta de cierre.");
      })
      .finally(() => {
        if (vigente) setCargandoCierres(false);
      });

    return () => {
      vigente = false;
    };
  }, [tarea?.id, tarea?.estado]);

  useEffect(() => {
    if (
      tarea?.estado !== "EN_REVISION_FINAL" &&
      tarea?.estado !== "SOLUCIONADO" &&
      tab === "cierre"
    ) {
      setTab("detalle");
    }
  }, [tarea?.estado, tab]);

  if (!tarea) return null;

  const puedeVerRespuestaCierre =
    tarea.estado === "EN_REVISION_FINAL" ||
    tarea.estado === "SOLUCIONADO";

  const progresoNum = parseFloat(String(tarea.progreso ?? 0)) || 0;

  const sinAprobar =
    tarea.estado === "EN_ESPERA_SUPERIORES" ||
    tarea.estado === "EN_ESPERA_EQUIPO" ||
    tarea.estado === "RECHAZADO"

  const descargarArchivoCierre = async (archivo: ArchivoCierre) => {
    setArchivoDescargando(archivo.id);
    setErrorCierres(null);
    try {
      const blob = await apiFetchBlob(archivo.url);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = archivo.nombre || `archivo-cierre-${archivo.id}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (error) {
      setErrorCierres((error as Error).message || "No se pudo descargar el archivo.");
    } finally {
      setArchivoDescargando(null);
    }
  };

  const descargarConstancia = async () => {
    setDescargando(true);
    setDescargaError(null);
    try {
      const blob = await apiFetchBlob(
        `/api/tasks/tasks/${tarea.id}/constancia/`
      );
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `constancia-${tarea.ticket ?? tarea.id}.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (e) {
      setDescargaError((e as Error).message);
    } finally {
      setDescargando(false);
    }
  };

  const refrescar = () => {
    setAccion(null);
    setInfoVersion((v) => v + 1);
    void onRefresh();
  };

  const puedeCancelar = tarea.puede_cancelar ?? false;
  const puedeAgregarInfo = tarea.puede_agregar_informacion ?? false;
  const puedeConfirmar = tarea.puede_confirmar_solucion ?? false;
  const puedeReabrir = tarea.puede_reabrir ?? false;

  const acciones = (
    <div
      style={{
        display: "flex",
        flexWrap: "wrap",
        gap: 8,
        padding: "12px 22px 16px",
      }}
    >

      {!soloLectura &&
        puedeCancelar &&
        (tarea.estado === "EN_ESPERA_SUPERIORES" ||
          tarea.estado === "EN_ESPERA_EQUIPO") && (
          <button
            type="button"
            onClick={() => setAccion("cancelar")}
            style={{ ...accionBtn, color: "var(--color-danger)", borderColor: "var(--color-danger)" }}
          >
            Cancelar solicitud
          </button>
        )}
      {descargaError && (
        <span style={{ fontSize: 12, color: "var(--color-danger)", alignSelf: "center" }}>
          {descargaError}
        </span>
      )}
    </div>
  );

  return (
    <>
      <Modal
        header={
          <div>
            <h2>Solicitud #{tarea.ticket}</h2>
            <p>{tarea.asunto} — <TaskStatusBadge estado={tarea.estado} compact /></p>
          </div>
        }
        onClose={onClose}
        maxWidth={860}
        bodyVariant="plain"
      >
        {acciones}
        <div className={styles.modalBody}>
          <div
            className={styles.tabsBar}
            style={{ gridColumn: "1 / -1" }}
          >
            <div className={styles.tabsHeader}>
              <div className={styles.tabsNav}>
                <button
                  onClick={() => setTab("detalle")}
                  className={tab === "detalle" ? styles.tabBtnActive : styles.tabBtn}
                >
                  Detalle
                </button>

                <button
                  onClick={() => setTab("historial")}
                  className={tab === "historial" ? styles.tabBtnActive : styles.tabBtn}
                >
                  Historial
                </button>

                <button
                  onClick={() => setTab("informacion")}
                  className={tab === "informacion" ? styles.tabBtnActive : styles.tabBtn}
                >
                  Archivos adicionales
                </button>

                {puedeVerRespuestaCierre && (
                  <button
                    onClick={() => setTab("cierre")}
                    className={tab === "cierre" ? styles.tabBtnActive : styles.tabBtn}
                  >
                    Respuesta de cierre
                  </button>
                )}
              </div>

              <select
                className={styles.tabsSelect}
                value={tab}
                onChange={(e) =>
                  setTab(
                    e.target.value as
                    | "detalle"
                    | "historial"
                    | "informacion"
                    | "cierre"
                  )
                }
                aria-label="Sección de la solicitud"
              >
                <option value="detalle">Detalle / Progreso</option>
                <option value="historial">Historial</option>
                <option value="informacion">Archivos adicionales</option>
                {puedeVerRespuestaCierre && (
                  <option value="cierre">Respuesta de cierre</option>
                )}
              </select>
            </div>

            <button
              type="button"
              onClick={() => void descargarConstancia()}
              disabled={descargando}
              className={`${styles.tabBtn} ${styles.tabsDownloadBtn}`}
              style={{
                whiteSpace: "nowrap",
                opacity: descargando ? 0.6 : 1,
              }}
            >
              {descargando ? "Generando PDF…" : "Descargar constancia PDF"}
            </button>
          </div>

          {tab === "detalle" ? (
            <>
              {(tarea.estado_explicado || tarea.motivo_demora) && (
                <div
                  style={{
                    gridColumn: "1 / -1",
                    border: "1px solid var(--color-border)",
                    borderRadius: 10,
                    background: "var(--color-surface)",
                    padding: "12px 14px",
                    display: "grid",
                    gap: 4,
                  }}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                    <strong style={{ fontSize: 13 }}>Estado actual</strong>
                    <TaskStatusBadge estado={tarea.estado} compact />
                  </div>
                  {tarea.estado_explicado && (
                    <p style={{ margin: 0, fontSize: 13, color: "var(--color-text)" }}>
                      {tarea.estado_explicado}
                    </p>
                  )}
                  {tarea.motivo_demora &&
                    tarea.estado == "STAND_BY" && (
                      <p style={{ margin: 0, fontSize: 12, color: "var(--color-waiting)" }}>
                        <strong>Motivo:</strong> {tarea.motivo_demora}
                      </p>
                    )}
                  {tarea.equipo_lider_nombre && (
                    <p style={{ margin: 0, fontSize: 12, color: "var(--color-text-secondary)" }}>
                      Responsable del equipo: <strong>{tarea.equipo_lider_nombre}</strong>
                    </p>
                  )}
                  {tarea.fecha_limite_confirmacion &&
                    tarea.confirmacion_cliente === "PENDIENTE" && (
                      <p style={{ margin: 0, fontSize: 12, color: "var(--color-text-secondary)" }}>
                        Confirma o reabre antes del{" "}
                        <strong>{fmt(tarea.fecha_limite_confirmacion)}</strong>.
                      </p>
                    )}

                  {!soloLectura && (puedeConfirmar || puedeReabrir) && (
                    <div
                      style={{
                        display: "flex",
                        flexWrap: "wrap",
                        gap: 8,
                        marginTop: 10,
                        paddingTop: 10,
                        borderTop: "1px solid var(--color-border)",
                      }}
                    >
                      {puedeConfirmar && (
                        <button
                          type="button"
                          onClick={() => setAccion("confirmar")}
                          style={{
                            ...accionBtn,
                            background: "var(--color-done)",
                            color: "var(--color-on-accent)",
                            borderColor: "var(--color-done)",
                          }}
                        >
                          Confirmar solución
                        </button>
                      )}

                      {puedeReabrir && (
                        <button
                          type="button"
                          onClick={() => setAccion("reabrir")}
                          style={{
                            ...accionBtn,
                            color: "var(--color-waiting)",
                            borderColor: "var(--color-waiting)",
                          }}
                        >
                          Reabrir solicitud
                        </button>
                      )}
                    </div>
                  )}
                </div>


              )}
              <div className={styles.modalColumn}>
                <h3>Información</h3>
                <table className={styles.infoTable}>
                  <tbody>
                    <tr><td><strong>Entidad</strong></td><td>{tarea.entidad_nombre ?? tarea.cliente_nombre ?? "-"}</td></tr>
                    <tr><td><strong>Campaña</strong></td><td>{tarea.campana_nombre ?? "-"}</td></tr>
                    <tr><td><strong>Subcampaña</strong></td><td>{tarea.subcampana_nombre ?? "-"}</td></tr>
                    <tr><td><strong>Equipo</strong></td><td>{tarea.equipo_nombre}</td></tr>
                    <tr><td><strong>Estado</strong></td><td><TaskStatusBadge estado={tarea.estado} compact /></td></tr>

                    <tr><td><strong>Fecha solicitud</strong></td><td>{fmt(tarea.fecha_creacion)}</td></tr>

                    {!sinAprobar && (
                      <>
                        <tr>
                          <td><strong>Fecha inicio</strong></td>
                          <td>{fmt(tarea.fecha_inicio)}</td>
                        </tr>
                        <tr>
                          <td><strong>Entrega aprox.</strong></td>
                          <td>{fmt(tarea.fecha_entrega_aproximada)}</td>
                        </tr>
                      </>
                    )}
                  </tbody>
                </table>
              </div>
              <div className={styles.modalColumn}>
                <h3>Descripción</h3>
                <RichTextView
                  html={tarea.descripcion}
                  className={styles.descriptionBox}
                />

                {tarea.estado === "STAND_BY" && (
                  <>
                    <h3>Motivo de la pausa</h3>
                    <div className={styles.descriptionBox}>{tarea.motivo_standby}</div>
                  </>
                )}

                <AdjuntosTarea archivos={tarea.archivos} tareaId={tarea.id} ticket={tarea.ticket} titulo="Adjuntos" />
              </div>
              <div className={styles.progresoSection} style={{ gridColumn: "1 / -1" }}>
                {sinAprobar ?
                  (
                    null
                  ) : (
                    <>
                      <h3>Progreso — {progresoNum.toFixed(2)}%</h3>
                      <div style={{ background: "var(--color-border)", borderRadius: 8, height: 14, overflow: "hidden", marginBottom: 12 }}>
                        <div style={{ width: `${Math.min(100, progresoNum)}%`, background: progresoNum === 100 ? "var(--color-done)" : "var(--color-in-progress)", height: "100%", transition: "width .3s" }} />
                      </div>
                    </>
                  )

                }

                {tarea.subtareas.length === 0 ? (
                  <p className={styles.sinSubtareas}>
                    {tarea.estado === "EN_ESPERA_SUPERIORES" ||
                      tarea.estado === "EN_ESPERA_EQUIPO"
                      ? null
                      : tarea.estado === "RECHAZADO"
                        ? "Solicitud rechazada."
                        : tarea.estado === "EN_REVISION_FINAL"
                          ? "Solicitud completada, pendiente de confirmación."
                          : tarea.estado === "SOLUCIONADO"
                            ? "Solicitud completada."
                            : "Aprobada, en proceso de asignación de tareas."}
                  </p>
                ) : (
                  <div className={styles.subtareasContainer}>
                    <table className={styles.subtareasTable}>
                      <thead>
                        <tr>
                          <th>Subtarea</th>
                          <th>Estado</th>
                          <th>Peso</th>
                          <th>Asignado</th>
                        </tr>
                      </thead>

                      <tbody>
                        {tarea.subtareas.map((s) => (
                          <tr
                            key={s.id}
                            className={
                              s.estado === "SOLUCIONADO"
                                ? styles.estadoSolucionado
                                : s.estado === "EN_DESARROLLO"
                                  ? styles.estadoEnDesarrollo
                                  : s.estado === "STAND_BY"
                                    ? styles.estadoEnStandBy
                                    : styles.estadoEnEspera
                            }
                            title={s.motivo_standby || ""}
                          >
                            <td data-label="Subtarea">{s.descripcion}</td>
                            <td data-label="Estado"><TaskStatusBadge estado={s.estado} compact /></td>
                            <td data-label="Peso">{s.peso}</td>
                            <td data-label="Asignados">{(s.asignados_nombres ?? []).join(", ")}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </>
          ) : tab === "historial" ? (
            <HistorialTarea key={tarea.id} tareaId={tarea.id} />
          ) : tab === "cierre" && puedeVerRespuestaCierre ? (<div className={styles.modalColumn} style={{ gridColumn: "1 / -1", width: "100%" }}>
            <h3>Respuesta de cierre del equipo</h3>

            {cargandoCierres ? (
              <p style={{ color: "var(--color-text-secondary)", fontSize: 13 }}>Cargando respuesta de cierre…</p>
            ) : errorCierres ? (
              <p role="alert" style={{ color: "var(--color-danger)", fontSize: 13 }}>{errorCierres}</p>
            ) : cierres.length === 0 ? (
              <p style={{ color: "var(--color-text-secondary)", fontSize: 13 }}>El equipo aún no ha registrado una respuesta de cierre.</p>
            ) : (
              <div style={{ display: "grid", gap: 14 }}>
                {[...cierres].reverse().map((cierre) => (
                  <section
                    key={cierre.id}
                    style={{
                      border: "1px solid var(--color-border)",
                      borderRadius: 10,
                      padding: 14,
                      background: "var(--color-surface)",
                      display: "grid",
                      gap: 10,
                    }}
                  >
                    <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", gap: 8 }}>
                      <strong style={{ fontSize: 13 }}>{cierre.autor_nombre || "Equipo"}</strong>
                      <span style={{ fontSize: 12, color: "var(--color-text-secondary)" }}>{fmt(cierre.fecha_creacion)}</span>
                    </div>
                    {cierre.contenido ? (
                      <RichTextView
                        html={cierre.contenido}
                        className={styles.descriptionBox}
                      />
                    ) : (
                      <p style={{ margin: 0, fontSize: 13, color: "var(--color-text-secondary)" }}>
                        Sin comentario de cierre.
                      </p>
                    )}

                    {cierre.archivos?.length > 0 && (
                      <div style={{ borderTop: "1px solid var(--color-border)", paddingTop: 10, display: "grid", gap: 8 }}>
                        <strong style={{ fontSize: 12 }}>Archivos adjuntos</strong>
                        {cierre.archivos.map((archivo) => (
                          <div key={archivo.id} style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
                            <span style={{ fontSize: 12, overflowWrap: "anywhere" }}>{archivo.nombre}</span>
                            <button
                              type="button"
                              onClick={() => void descargarArchivoCierre(archivo)}
                              disabled={archivoDescargando === archivo.id}
                              style={{ ...accionBtn, opacity: archivoDescargando === archivo.id ? 0.6 : 1 }}
                            >
                              {archivoDescargando === archivo.id ? "Descargando…" : "Descargar"}
                            </button>
                          </div>
                        ))}
                      </div>
                    )}
                  </section>
                ))}
              </div>
            )}
          </div>
          ) : null}

          {tab === "informacion" && (
            <div className={styles.archivosAdicionales}>
              <InformacionClientePanel
                tareaId={tarea.id}
                refreshKey={`${tarea.id}:${infoVersion}`}
                titulo="Archivos adicionales"
                subtitulo="Notas y archivos que agregaste después de crear la solicitud."
                mostrarAutor={false}
                headerAction={
                  !soloLectura &&
                  puedeAgregarInfo &&
                  tarea.estado !== "SOLUCIONADO" ? (
                    <button
                      type="button"
                      onClick={() => setAccion("informacion")}
                      style={{
                        ...accionBtn,
                        background: "var(--color-brand)",
                        color: "var(--color-on-accent)",
                        borderColor: "var(--color-brand)",
                        whiteSpace: "nowrap",
                      }}
                    >
                      + Agregar Archivos
                    </button>
                  ) : null
                }
              />
            </div>
          )}
        </div>
      </Modal>

      {accion === "cancelar" && (
        <CancelarSolicitudModal
          tarea={tarea}
          onClose={() => setAccion(null)}
          onCancelled={refrescar}
        />
      )}
      {accion === "informacion" && (
        <AgregarInformacionModal
          tarea={tarea}
          onClose={() => setAccion(null)}
          onSaved={refrescar}
        />
      )}
      {accion === "confirmar" && (
        <ConfirmarSolucionModal
          tarea={tarea}
          onClose={() => setAccion(null)}
          onSaved={refrescar}
        />
      )}
      {accion === "reabrir" && (
        <ReabrirSolicitudModal
          tarea={tarea}
          onClose={() => setAccion(null)}
          onSaved={refrescar}
        />
      )}
    </>
  );
}
