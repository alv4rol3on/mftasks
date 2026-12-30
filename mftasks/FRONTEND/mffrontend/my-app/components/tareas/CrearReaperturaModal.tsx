"use client";

import { useRef, useState } from "react";
import { useCatalogos } from "@/components/CatalogosProvider";
import Modal from "@/components/ui/Modal";
import { crearReapertura } from "@/lib/services/tareasService";
import { formatearBytes, mbABytes } from "@/lib/archivos";
import type { Reapertura, Task } from "@/lib/types";

type Props = {
  tarea: Task;
  onClose: () => void;
  onCreated: (reapertura: Reapertura) => void | Promise<void>;
};

const EXTENSIONES_IMAGEN = ["png", "jpg", "jpeg", "gif", "webp"];

export default function CrearReaperturaModal({
  tarea,
  onClose,
  onCreated,
}: Props) {
  const { maxAdjuntoMb } = useCatalogos();
  const [motivo, setMotivo] = useState("");
  const [imagen, setImagen] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const seleccionarImagen = (files: FileList | null) => {
    const archivo = files?.[0] ?? null;
    if (!archivo) return;

    const extension = archivo.name.includes(".")
      ? archivo.name.split(".").pop()!.toLowerCase()
      : "";

    if (!EXTENSIONES_IMAGEN.includes(extension)) {
      setError("Formato no permitido. Usa png, jpg, jpeg, gif o webp.");
      return;
    }

    if (archivo.size > mbABytes(maxAdjuntoMb)) {
      setError(`La imagen no puede superar los ${maxAdjuntoMb} MB.`);
      return;
    }

    setImagen(archivo);
    setError(null);
  };

  const crear = async () => {
    if (!motivo.trim()) {
      setError("El motivo de reapertura es obligatorio.");
      return;
    }

    setEnviando(true);
    setError(null);
    try {
      const reapertura = await crearReapertura(tarea.id, motivo, imagen);
      await onCreated(reapertura);
      onClose();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setEnviando(false);
    }
  };

  return (
    <Modal
      title="Crear reapertura"
      onClose={enviando ? () => {} : onClose}
      maxWidth={560}
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            disabled={enviando}
            style={{
              background: "var(--color-background)",
              color: "var(--color-text)",
              border: "1px solid var(--color-border)",
              borderRadius: 8,
              padding: "8px 14px",
              cursor: enviando ? "not-allowed" : "pointer",
              fontSize: 13,
            }}
          >
            Cancelar
          </button>
          <button
            type="button"
            onClick={() => void crear()}
            disabled={enviando}
            style={{
              background: "var(--color-brand)",
              color: "var(--color-on-accent)",
              border: "none",
              borderRadius: 8,
              padding: "8px 14px",
              cursor: enviando ? "not-allowed" : "pointer",
              fontSize: 13,
              fontWeight: 700,
            }}
          >
            {enviando ? "Creando…" : "Crear reapertura"}
          </button>
        </>
      }
    >
      <p style={{ margin: 0, fontSize: 13, color: "var(--color-text)" }}>
        Se creará una nueva solicitud independiente a partir de{" "}
        <strong>{tarea.ticket ?? `#${tarea.id}`}</strong>. La solicitud
        original conservará su estado y su historial.
      </p>
      {typeof tarea.reaperturas_restantes === "number" && (
        <p
          style={{
            margin: "8px 0 12px",
            fontSize: 12,
            color: "var(--color-text-secondary)",
          }}
        >
          Reaperturas restantes: <strong>{tarea.reaperturas_restantes}</strong>
        </p>
      )}

      <label style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <span style={{ fontSize: 13, fontWeight: 600 }}>
          Motivo de reapertura *
        </span>
        <textarea
          value={motivo}
          onChange={(e) => {
            setMotivo(e.target.value);
            setError(null);
          }}
          rows={4}
          maxLength={2000}
          placeholder="Explica por qué se requiere una nueva solicitud de trabajo"
          style={{
            border: "1px solid var(--color-border)",
            borderRadius: 8,
            padding: "10px 12px",
            fontSize: 13,
            fontFamily: "inherit",
            resize: "vertical",
            background: "var(--color-background)",
            color: "var(--color-text)",
          }}
          disabled={enviando}
        />
      </label>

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
          + Adjuntar imagen (opcional)
        </button>
        <input
          ref={inputRef}
          type="file"
          accept={EXTENSIONES_IMAGEN.map((ext) => `.${ext}`).join(",")}
          style={{ display: "none" }}
          onChange={(e) => {
            seleccionarImagen(e.target.files);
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
          Máx. {maxAdjuntoMb} MB
        </span>

        {imagen && (
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              gap: 8,
              marginTop: 10,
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
              {imagen.name}{" "}
              <span style={{ color: "var(--color-text-secondary)" }}>
                ({formatearBytes(imagen.size)})
              </span>
            </span>
            <button
              type="button"
              onClick={() => setImagen(null)}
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
          </div>
        )}
      </div>

      {error && (
        <p
          role="alert"
          style={{
            margin: "10px 0 0",
            color: "var(--color-danger)",
            fontSize: 12,
          }}
        >
          {error}
        </p>
      )}
    </Modal>
  );
}
