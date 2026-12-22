"use client";

import { useEffect, useRef, useState } from "react";
import { apiFetchBlob } from "@/lib/api";
import {
  crearCierre,
  fetchCierres,
  type CierreResponse,
} from "@/lib/services/tareasService";
import type { CierreTarea, Task } from "@/lib/types";
import {
  ACCEPT_ARCHIVOS,
  extensionDe,
  formatearBytes,
  mbABytes,
  validarArchivos,
} from "@/lib/archivos";
import { useCatalogos } from "@/components/CatalogosProvider";
import RichTextEditor from "@/components/shared/RichTextEditor";
import RichTextView from "@/components/shared/RichTextView";
import RefreshButton from "@/components/ui/RefreshButton";
import styles from "./TareaDetalle.module.css";

type Props = {
  tarea: Task;
  onCreado?: (res: CierreResponse) => void;
  soloLectura?: boolean;
};

const formatter = new Intl.DateTimeFormat("es-PE", {
  timeZone: "America/Lima",
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

const formatearFecha = (fecha: string | null | undefined) => {
  if (!fecha) return "-";
  const date = new Date(fecha);
  if (isNaN(date.getTime())) return "-";
  return formatter.format(date);
};

export default function CierrePanel({
  tarea,
  onCreado,
  soloLectura = false,
}: Props) {
  const { maxAdjuntoMb } = useCatalogos();
  const [cierres, setCierres] = useState<CierreTarea[] | null>(null);
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [contenido, setContenido] = useState("");
  const [archivos, setArchivos] = useState<File[]>([]);
  const [enviando, setEnviando] = useState(false);
  const [descargandoId, setDescargandoId] = useState<number | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const cargar = async () => {
    setCargando(true);
    setError(null);
    try {
      const data = await fetchCierres(tarea.id);
      setCierres(data);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setCargando(false);
    }
  };

  useEffect(() => {
    let cancelado = false;
    fetchCierres(tarea.id)
      .then((data) => {
        if (!cancelado) {
          setCierres(data);
          setError(null);
        }
      })
      .catch((e) => {
        if (!cancelado) setError((e as Error).message);
      });
    return () => {
      cancelado = true;
    };
  }, [tarea.id, tarea.estado, tarea.tiene_cierres]);

  const agregarArchivos = (files: FileList | null) => {
    if (!files || files.length === 0) return;
    const { validos, errores } = validarArchivos(
      Array.from(files),
      archivos,
      mbABytes(maxAdjuntoMb)
    );
    setArchivos((prev) => [...prev, ...validos]);
    setError(errores.length ? `No se agregaron: ${errores.join(", ")}.` : null);
  };

  const enviar = async () => {
    if (!contenido.trim() && archivos.length === 0) {
      setError("Agrega el texto del cierre o al menos un archivo.");
      return;
    }

    setEnviando(true);
    setError(null);
    try {
      const res = await crearCierre(tarea.id, contenido, archivos);
      setContenido("");
      setArchivos([]);
      setCierres(null);
      await cargar();
      onCreado?.(res);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setEnviando(false);
    }
  };

  const descargarArchivo = async (archivo: {
    id: number;
    nombre: string;
    url: string | null;
  }) => {
    if (!archivo.url) return;
    setError(null);
    setDescargandoId(archivo.id);
    try {
      const blob = await apiFetchBlob(archivo.url);
      const objectUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = objectUrl;
      a.download = archivo.nombre || `archivo-${archivo.id}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(objectUrl);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setDescargandoId(null);
    }
  };

  const hayCierres = !!cierres && cierres.length > 0;

  return (
    <div>
      <div className={styles.historyHeader}>
        <div>
          <h3 className={styles.sectionTitle}>Cierre de la solicitud</h3>
          <p className={styles.sectionHint}>
            Registra el informe final del equipo y adjunta la evidencia del
            trabajo realizado (máximo {maxAdjuntoMb} MB en total).
          </p>
        </div>

        <RefreshButton
          onClick={cargar}
          loading={cargando}
          variant="outline"
          title="Recargar cierres"
        />
      </div>

      {error && <p className={styles.errorNotice}>{error}</p>}

      {!cierres && !error && (
        <p className={styles.sinSubtareas}>Cargando cierres…</p>
      )}

      {cierres && !hayCierres && (
        <div className={styles.historyEmpty}>
          <strong>Sin cierre registrado</strong>
          <p>
            {tarea.puede_cerrar
              ? "El trabajo está terminado. Registra el cierre para finalizar la solicitud."
              : "Cuando el equipo registre el cierre aparecerá en esta sección."}
          </p>
        </div>
      )}

      {hayCierres && (
        <ol className={styles.historyList} aria-label="Cierres de la solicitud">
          {cierres!.map((cierre) => (
            <li key={cierre.id} className={styles.historyItem}>
              <span
                className={`${styles.historyDot} ${styles.historyDotTask}`}
                aria-hidden="true"
              />
              <div className={styles.historyBody}>
                <div className={styles.historyTop}>
                  <span className={styles.historyEvent}>
                    Cierre{cierre.reapertura_numero > 0
                      ? ` · ciclo de reapertura ${cierre.reapertura_numero}`
                      : ""}
                  </span>
                  <time
                    className={styles.historyDate}
                    dateTime={cierre.fecha_creacion}
                  >
                    {formatearFecha(cierre.fecha_creacion)}
                  </time>
                </div>

                <div className={styles.historyMeta}>
                  <span className={styles.historyUser}>
                    {cierre.autor_nombre ?? "Equipo"}
                  </span>
                  <span className={styles.historyEntity}>Equipo</span>
                </div>

                <div className={styles.historyDescription}>
                  <RichTextView html={cierre.contenido} emptyLabel="Sin texto." />
                </div>

                {cierre.archivos.length > 0 && (
                  <div className={styles.historyFiles}>
                    <div className={styles.historyFilesTitle}>
                      <span>Archivos adjuntos</span>
                      <span className={styles.historyFilesCount}>
                        {cierre.archivos.length}
                      </span>
                    </div>

                    <ul className={styles.historyFileList}>
                      {cierre.archivos.map((archivo) => (
                        <li key={archivo.id} className={styles.historyFile}>
                          <div className={styles.historyFileInfo}>
                            <span
                              className={styles.historyFileIcon}
                              aria-hidden="true"
                            >
                              📄
                            </span>
                            <div className={styles.historyFileDetails}>
                              <span className={styles.historyFileName}>
                                {archivo.nombre}
                              </span>
                              <span className={styles.historyFileMeta}>
                                {formatearFecha(archivo.fecha_subida)}
                                {archivo.subido_por_nombre
                                  ? ` · ${archivo.subido_por_nombre}`
                                  : ""}
                              </span>
                            </div>
                          </div>

                          {archivo.url && (
                            <button
                              type="button"
                              onClick={() => descargarArchivo(archivo)}
                              disabled={descargandoId === archivo.id}
                              className={styles.historyDownload}
                              style={{
                                cursor:
                                  descargandoId === archivo.id
                                    ? "wait"
                                    : "pointer",
                                fontFamily: "inherit",
                              }}
                            >
                              <span aria-hidden="true">
                                {descargandoId === archivo.id
                                  ? "Descargando…"
                                  : "Descargar ↓"}
                              </span>
                            </button>
                          )}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            </li>
          ))}
        </ol>
      )}

      {tarea.puede_cerrar && !soloLectura && (
        <div style={{ marginTop: 16 }}>
          <RichTextEditor
            value={contenido}
            onChange={setContenido}
            placeholder="Describe el cierre de la solicitud"
            disabled={enviando}
            permitirImagenes={false}
          />

          <div style={{ marginTop: 12 }}>
            <button
              type="button"
              onClick={() => inputRef.current?.click()}
              disabled={enviando}
              style={{
                background: "var(--color-surface)",
                color: "var(--color-text)",
                border: "1px dashed var(--color-border)",
                borderRadius: 8,
                padding: "8px 12px",
                cursor: enviando ? "not-allowed" : "pointer",
                fontSize: 12,
                fontWeight: 600,
              }}
            >
              + Agregar archivo
            </button>
            <input
              ref={inputRef}
              type="file"
              multiple
              accept={ACCEPT_ARCHIVOS}
              style={{ display: "none" }}
              onChange={(e) => {
                agregarArchivos(e.target.files);
                e.currentTarget.value = "";
              }}
            />
            <span
              style={{
                marginLeft: 8,
                fontSize: 11,
                color: "var(--color-text-secondary)",
              }}
            >
              Máx. {maxAdjuntoMb} MB en total
            </span>

            {archivos.length > 0 && (
              <ul
                style={{
                  listStyle: "none",
                  margin: "10px 0 0",
                  padding: 0,
                  display: "grid",
                  gap: 6,
                }}
              >
                {archivos.map((archivo, index) => (
                  <li
                    key={`${archivo.name}-${index}`}
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: 8,
                      border: "1px solid var(--color-border)",
                      borderRadius: 6,
                      padding: "6px 10px",
                      fontSize: 12,
                    }}
                  >
                    <span
                      style={{
                        overflow: "hidden",
                        textOverflow: "ellipsis",
                        whiteSpace: "nowrap",
                      }}
                    >
                      {archivo.name}{" "}
                      <span style={{ color: "var(--color-text-secondary)" }}>
                        ({extensionDe(archivo.name).toUpperCase()} ·{" "}
                        {formatearBytes(archivo.size)})
                      </span>
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        setArchivos((prev) =>
                          prev.filter((_, i) => i !== index)
                        )
                      }
                      disabled={enviando}
                      style={{
                        background: "transparent",
                        border: "none",
                        color: "var(--color-danger)",
                        cursor: "pointer",
                        fontSize: 12,
                        fontWeight: 700,
                      }}
                    >
                      Quitar
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div
            style={{
              marginTop: 14,
              display: "flex",
              justifyContent: "flex-end",
            }}
          >
            <button
              type="button"
              onClick={() => void enviar()}
              disabled={enviando}
              style={{
                background: "var(--color-brand)",
                color: "var(--color-on-accent)",
                border: "none",
                borderRadius: 8,
                padding: "9px 16px",
                cursor: enviando ? "not-allowed" : "pointer",
                fontSize: 13,
                fontWeight: 700,
              }}
            >
              {enviando ? "Guardando…" : "Registrar cierre"}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
