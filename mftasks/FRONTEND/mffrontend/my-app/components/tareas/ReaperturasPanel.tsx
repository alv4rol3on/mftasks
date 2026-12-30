"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Modal from "@/components/ui/Modal";
import { apiFetchBlob } from "@/lib/api";
import { crearSegmentoTarea } from "@/lib/tareaUrl";
import type { Reapertura } from "@/lib/types";
import styles from "./ReaperturasPanel.module.css";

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
  if (Number.isNaN(date.getTime())) return "-";
  return formatter.format(date);
};

type Props = {
  reaperturas: Reapertura[];
};

export default function ReaperturasPanel({ reaperturas }: Props) {
  const router = useRouter();
  const [imagenUrl, setImagenUrl] = useState<string | null>(null);
  const [imagenError, setImagenError] = useState<string | null>(null);
  const [cargandoImagenId, setCargandoImagenId] = useState<number | null>(null);

  useEffect(() => {
    return () => {
      if (imagenUrl) URL.revokeObjectURL(imagenUrl);
    };
  }, [imagenUrl]);

  const verImagen = async (reapertura: Reapertura) => {
    if (!reapertura.imagen_url) return;
    setCargandoImagenId(reapertura.id);
    setImagenError(null);
    try {
      const blob = await apiFetchBlob(reapertura.imagen_url);
      setImagenUrl(URL.createObjectURL(blob));
    } catch (e) {
      setImagenError((e as Error).message);
    } finally {
      setCargandoImagenId(null);
    }
  };

  const cerrarImagen = () => {
    if (imagenUrl) URL.revokeObjectURL(imagenUrl);
    setImagenUrl(null);
  };

  const verSolicitud = (reapertura: Reapertura) => {
    router.push(
      `/tareas/${crearSegmentoTarea(reapertura.tarea_asunto, reapertura.tarea)}`
    );
  };

  return (
    <div className={styles.panel}>
      {imagenError && (
        <p className={styles.error} role="alert">
          {imagenError}
        </p>
      )}

      <ul className={styles.list}>
        {reaperturas.map((reapertura) => (
          <li key={reapertura.id} className={styles.item}>
            <div className={styles.itemHeader}>
              <div>
                <span className={styles.ticket}>
                  {reapertura.tarea_ticket ?? `#${reapertura.tarea}`}
                </span>
                <h3 className={styles.subject}>{reapertura.tarea_asunto}</h3>
              </div>
              <span className={styles.status}>
                {reapertura.tarea_estado_nombre ??
                  String(reapertura.tarea_estado).replaceAll("_", " ")}
              </span>
            </div>

            <p className={styles.motive}>
              <strong>Motivo:</strong> {reapertura.motivo_reapertura}
            </p>

            <div className={styles.meta}>
              <span>
                Creada: <strong>{formatearFecha(reapertura.fecha_creacion)}</strong>
              </span>
              <span>
                Usuario:{" "}
                <strong>{reapertura.creado_por_nombre ?? "No especificado"}</strong>
              </span>
            </div>

            <div className={styles.actions}>
              <button
                type="button"
                className={styles.primaryButton}
                onClick={() => verSolicitud(reapertura)}
              >
                Ver solicitud de reapertura
              </button>
              {reapertura.imagen_url && (
                <button
                  type="button"
                  className={styles.secondaryButton}
                  onClick={() => void verImagen(reapertura)}
                  disabled={cargandoImagenId === reapertura.id}
                >
                  {cargandoImagenId === reapertura.id
                    ? "Cargando imagen…"
                    : "Ver imagen adjunta"}
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>

      {imagenUrl && (
        <Modal title="Imagen de la reapertura" onClose={cerrarImagen} maxWidth={720}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={imagenUrl}
            alt="Imagen adjunta de la reapertura"
            style={{ display: "block", maxWidth: "100%", height: "auto", margin: "0 auto" }}
          />
        </Modal>
      )}
    </div>
  );
}
