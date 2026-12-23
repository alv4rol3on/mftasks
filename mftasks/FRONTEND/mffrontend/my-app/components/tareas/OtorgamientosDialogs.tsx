"use client";

import { useState } from "react";
import Modal from "@/components/ui/Modal";
import type { SolicitudOtorgamiento, Subtarea } from "@/lib/types";

type OpcionMiembro = { id: number; nombre: string };

const inputStyle: React.CSSProperties = {
  border: "1px solid var(--color-border)",
  borderRadius: 8,
  padding: "10px 12px",
  fontSize: 13,
  fontFamily: "inherit",
  background: "var(--color-background)",
  color: "var(--color-text)",
  width: "100%",
  boxSizing: "border-box",
};

const botonSecundario: React.CSSProperties = {
  background: "var(--color-background)",
  color: "var(--color-text)",
  border: "1px solid var(--color-border)",
  borderRadius: 8,
  padding: "8px 14px",
  cursor: "pointer",
  fontSize: 13,
};

const botonPrimario: React.CSSProperties = {
  background: "var(--color-brand)",
  color: "var(--color-on-accent)",
  border: "none",
  borderRadius: 8,
  padding: "8px 14px",
  fontSize: 13,
  fontWeight: 700,
};

export function SolicitarOtorgamientoDialog({
  subtarea,
  opciones,
  onClose,
  onConfirmar,
}: {
  subtarea: Subtarea;
  opciones: OpcionMiembro[];
  onClose: () => void;
  onConfirmar: (motivo: string, destinatario: number | null) => Promise<void>;
}) {
  const [motivo, setMotivo] = useState("");
  const [destinatario, setDestinatario] = useState<string>("");
  const [error, setError] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  const confirmar = async () => {
    if (!motivo.trim()) {
      setError("El motivo del otorgamiento es obligatorio.");
      return;
    }
    setEnviando(true);
    setError(null);
    try {
      const destino =
        destinatario === "" || destinatario === "cualquiera"
          ? null
          : Number(destinatario);
      await onConfirmar(motivo.trim(), destino);
      onClose();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setEnviando(false);
    }
  };

  return (
    <Modal
      title="Solicitar otorgamiento"
      onClose={enviando ? () => {} : onClose}
      maxWidth={520}
      footer={
        <>
          <button type="button" onClick={onClose} disabled={enviando} style={{ ...botonSecundario, cursor: enviando ? "not-allowed" : "pointer" }}>
            Cancelar
          </button>
          <button
            type="button"
            onClick={() => void confirmar()}
            disabled={enviando}
            style={{ ...botonPrimario, cursor: enviando ? "not-allowed" : "pointer" }}
          >
            {enviando ? "Enviando…" : "Enviar solicitud"}
          </button>
        </>
      }
    >
      <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <p style={{ margin: 0, fontSize: 13 }}>
          Subtarea: <strong>{subtarea.codigo ?? `#${subtarea.id}`}</strong> — {subtarea.descripcion}
        </p>

        <label style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <span style={{ fontSize: 13, fontWeight: 600 }}>Otorgar a *</span>
          <select
            value={destinatario}
            onChange={(e) => {
              setDestinatario(e.target.value);
              setError(null);
            }}
            disabled={enviando}
            style={inputStyle}
          >
            <option value="">— Seleccionar —</option>
            <option value="cualquiera">Cualquiera</option>
            {opciones.map((o) => (
              <option key={o.id} value={String(o.id)}>
                {o.nombre}
              </option>
            ))}
          </select>
        </label>

        <label style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <span style={{ fontSize: 13, fontWeight: 600 }}>Motivo *</span>
          <textarea
            value={motivo}
            onChange={(e) => {
              setMotivo(e.target.value);
              setError(null);
            }}
            rows={4}
            maxLength={2000}
            placeholder="Explica por qué se solicita otorgar esta subtarea"
            disabled={enviando}
            style={{ ...inputStyle, resize: "vertical" }}
          />
        </label>

        {!destinatario && (
          <span style={{ fontSize: 11, color: "var(--color-text-secondary)" }}>
            Si no seleccionas un miembro, el líder o sublíder deberá asignarlo al aceptar.
          </span>
        )}

        {error && (
          <p role="alert" style={{ margin: 0, color: "var(--color-danger)", fontSize: 12 }}>
            {error}
          </p>
        )}
      </div>
    </Modal>
  );
}

export function AceptarOtorgamientoDialog({
  solicitud,
  opciones,
  onClose,
  onConfirmar,
}: {
  solicitud: SolicitudOtorgamiento;
  opciones: OpcionMiembro[];
  onClose: () => void;
  onConfirmar: (motivo: string, usuarioId?: number) => Promise<void>;
}) {
  const [usuarioId, setUsuarioId] = useState("");
  const [motivo, setMotivo] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  const confirmar = async () => {
    if (solicitud.es_cualquiera && !usuarioId) {
      setError("Selecciona el miembro que recibirá la subtarea.");
      return;
    }
    if (!motivo.trim()) {
      setError("El motivo de aceptación es obligatorio.");
      return;
    }
    setEnviando(true);
    setError(null);
    try {
      await onConfirmar(
        motivo.trim(),
        solicitud.es_cualquiera ? Number(usuarioId) : undefined
      );
      onClose();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setEnviando(false);
    }
  };

  return (
    <Modal
      title={solicitud.es_cualquiera ? "Asignar otorgamiento" : "Aceptar otorgamiento"}
      onClose={enviando ? () => {} : onClose}
      maxWidth={480}
      footer={
        <>
          <button type="button" onClick={onClose} disabled={enviando} style={{ ...botonSecundario, cursor: enviando ? "not-allowed" : "pointer" }}>
            Cancelar
          </button>
          <button
            type="button"
            onClick={() => void confirmar()}
            disabled={enviando || (solicitud.es_cualquiera && opciones.length === 0)}
            style={{
              ...botonPrimario,
              cursor: enviando || (solicitud.es_cualquiera && opciones.length === 0) ? "not-allowed" : "pointer",
              opacity: enviando || (solicitud.es_cualquiera && opciones.length === 0) ? 0.6 : 1,
            }}
          >
            {enviando ? "Aceptando…" : "Aceptar otorgamiento"}
          </button>
        </>
      }
    >
      <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <p style={{ margin: 0, fontSize: 13 }}>
          Subtarea{" "}
          <strong>{solicitud.subtarea_codigo ?? `#${solicitud.subtarea}`}</strong>
          {" · "}
          {solicitud.es_cualquiera ? (
            <>Otorgar a <strong>Cualquiera</strong></>
          ) : (
            <>Otorgar a <strong>{solicitud.destinatario_nombre ?? `Usuario #${solicitud.destinatario}`}</strong></>
          )}
        </p>
        <p style={{ margin: 0, fontSize: 12, color: "var(--color-text-secondary)" }}>
          Motivo de la solicitud: {solicitud.motivo}
        </p>
        {solicitud.es_cualquiera && (
          <label style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            <span style={{ fontSize: 13, fontWeight: 600 }}>Asignar a *</span>
            <select
              value={usuarioId}
              onChange={(e) => {
                setUsuarioId(e.target.value);
                setError(null);
              }}
              disabled={enviando}
              style={inputStyle}
            >
              <option value="">— Seleccionar miembro —</option>
              {opciones.map((o) => (
                <option key={o.id} value={String(o.id)}>
                  {o.nombre}
                </option>
              ))}
            </select>
          </label>
        )}
        <label style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <span style={{ fontSize: 13, fontWeight: 600 }}>Motivo de aceptación *</span>
          <textarea
            value={motivo}
            onChange={(e) => {
              setMotivo(e.target.value);
              setError(null);
            }}
            rows={3}
            maxLength={1000}
            placeholder="Explica por qué se acepta el otorgamiento"
            disabled={enviando}
            style={{ ...inputStyle, resize: "vertical" }}
          />
        </label>
        {error && (
          <p role="alert" style={{ margin: 0, color: "var(--color-danger)", fontSize: 12 }}>
            {error}
          </p>
        )}
      </div>
    </Modal>
  );
}

export function RechazarOtorgamientoDialog({
  solicitud,
  onClose,
  onConfirmar,
}: {
  solicitud: SolicitudOtorgamiento;
  onClose: () => void;
  onConfirmar: (motivo: string) => Promise<void>;
}) {
  const [motivo, setMotivo] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  const confirmar = async () => {
    if (!motivo.trim()) {
      setError("El motivo de rechazo es obligatorio.");
      return;
    }
    setEnviando(true);
    setError(null);
    try {
      await onConfirmar(motivo.trim());
      onClose();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setEnviando(false);
    }
  };

  return (
    <Modal
      title="Rechazar otorgamiento"
      onClose={enviando ? () => {} : onClose}
      maxWidth={480}
      footer={
        <>
          <button type="button" onClick={onClose} disabled={enviando} style={{ ...botonSecundario, cursor: enviando ? "not-allowed" : "pointer" }}>
            Cancelar
          </button>
          <button
            type="button"
            onClick={() => void confirmar()}
            disabled={enviando}
            style={{
              ...botonPrimario,
              background: "var(--color-danger)",
              cursor: enviando ? "not-allowed" : "pointer",
            }}
          >
            {enviando ? "Rechazando…" : "Rechazar solicitud"}
          </button>
        </>
      }
    >
      <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <p style={{ margin: 0, fontSize: 13 }}>
          Subtarea <strong>{solicitud.subtarea_codigo ?? `#${solicitud.subtarea}`}</strong>.
          Solicitado por <strong>{solicitud.solicitante_nombre ?? `Usuario #${solicitud.solicitante}`}</strong>.
        </p>
        <label style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <span style={{ fontSize: 13, fontWeight: 600 }}>Motivo de rechazo *</span>
          <textarea
            value={motivo}
            onChange={(e) => {
              setMotivo(e.target.value);
              setError(null);
            }}
            rows={3}
            maxLength={1000}
            placeholder="Explica por qué se rechaza el otorgamiento"
            disabled={enviando}
            style={{ ...inputStyle, resize: "vertical" }}
          />
        </label>
        {error && (
          <p role="alert" style={{ margin: 0, color: "var(--color-danger)", fontSize: 12 }}>
            {error}
          </p>
        )}
      </div>
    </Modal>
  );
}
