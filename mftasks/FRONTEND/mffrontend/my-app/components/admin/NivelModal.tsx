"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";

import Modal from "@/components/ui/Modal";
import Switch from "@/components/ui/Switch";

import type { NivelInfo } from "@/lib/types";

import styles from "./AdminSections.module.css";

type Props = {
  nivel: NivelInfo | null;
  onClose: () => void;
  onSaved: (msg: string) => void | Promise<void>;
};

type FormNivel = {
  descripcion: string;
  puede_liderar: boolean;
  auto_aprobar: boolean;
  puede_aprobar_superior: boolean;
  puede_crear_solicitudes: boolean;
  ver_solicitudes_como_superior: boolean;
  activo: boolean;
  color: string;
};

const HEX_RE = /^#(?:[0-9a-fA-F]{6})$/;

function InfoHint({ text }: { text: string }) {
  return (
    <span className={styles.hint} title={text} aria-label={text} role="img">
      ?
    </span>
  );
}

export default function NivelModal({
  nivel,
  onClose,
  onSaved,
}: Props) {
  const [form, setForm] = useState<FormNivel>({
    descripcion: nivel?.descripcion ?? "",
    puede_liderar: nivel?.puede_liderar ?? false,
    auto_aprobar: nivel?.auto_aprobar ?? false,
    puede_aprobar_superior: nivel?.puede_aprobar_superior ?? false,
    puede_crear_solicitudes: nivel?.puede_crear_solicitudes ?? false,
    ver_solicitudes_como_superior: nivel?.ver_solicitudes_como_superior ?? false,
    activo: nivel?.activo ?? true,
    color: nivel?.color ?? "",
  });
  const [guardando, setGuardando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const esEdicion = nivel != null;
  const esNivelMinimo = esEdicion && nivel?.tiene_subordinados === false;

  const guardar = async () => {
    const color = form.color.trim();
    if (color && !HEX_RE.test(color)) {
      setError("El color debe tener formato #RRGGBB.");
      return;
    }

    const payload = {
      descripcion: form.descripcion.trim(),
      puede_liderar: esNivelMinimo ? false : form.puede_liderar,
      auto_aprobar: form.auto_aprobar,
      puede_aprobar_superior:
        esNivelMinimo ||
          !form.auto_aprobar
          ? false
          : form.puede_aprobar_superior,
      puede_crear_solicitudes: form.puede_crear_solicitudes,
      ver_solicitudes_como_superior: form.ver_solicitudes_como_superior,
      activo: form.activo,
      color,
    };

    setGuardando(true);
    setError(null);

    try {
      if (esEdicion && nivel) {
        await apiFetch(`/api/usuarios/niveles/${nivel.id}/`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
        await onSaved("Nivel actualizado");
      } else {
        await apiFetch("/api/usuarios/niveles/", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        await onSaved("Nivel creado");
      }
      onClose();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setGuardando(false);
    }
  };

  const footer = (
    <>
      <button
        type="button"
        className={styles.btnSecondary}
        onClick={onClose}
        disabled={guardando}
      >
        Cancelar
      </button>
      <button
        type="button"
        className={styles.btnPrimary}
        onClick={guardar}
        disabled={guardando}
      >
        {guardando
          ? "Guardando..."
          : esEdicion
            ? "Guardar cambios"
            : "Crear nivel"}
      </button>
    </>
  );

  return (
    <Modal
      title={esEdicion ? `Editar ${nivel?.nombre ?? "nivel"}` : "Crear nuevo nivel"}
      onClose={onClose}
      footer={footer}
    >

      <label className={styles.field} style={{ marginTop: 12 }}>
        <span>Descripción</span>
        <input
          className={styles.input}
          placeholder="Descripción del nivel (opcional)"
          value={form.descripcion}
          onChange={(e) => setForm({ ...form, descripcion: e.target.value })}
        />
      </label>

      <div className={styles.formGrid} style={{ marginTop: 12 }}>
        <label className={styles.field}>
          <span>
            Puede liderar equipos{" "}
            <InfoHint text="Permite asignar usuarios con este nivel como líderes de equipo. No disponible en el nivel más bajo." />
          </span>
          <div style={{ display: "flex", alignItems: "center", gap: 8, minHeight: 36 }}>
            <Switch
              checked={form.puede_liderar && !esNivelMinimo}
              onChange={(v) => setForm({ ...form, puede_liderar: v })}
              disabled={esNivelMinimo}
              label="Puede liderar equipos"
              title="Permite asignar usuarios con este nivel como líderes de equipo"
            />
            <span style={{ fontSize: 12, color: "var(--color-text)" }}>
              {form.puede_liderar && !esNivelMinimo ? "Sí" : "No"}
            </span>
          </div>
        </label>

        <label className={styles.field}>
          <span>
            Autoaprobación{" "}
            <InfoHint text="Si un usuario de este nivel (superior al del equipo destino) crea una solicitud, se omite la fase de aprobadores y pasa directo a revisión del líder." />
          </span>
          <div style={{ display: "flex", alignItems: "center", gap: 8, minHeight: 36 }}>
            <Switch
              checked={form.auto_aprobar}
              onChange={(v) =>
                setForm({
                  ...form,
                  auto_aprobar: v,
                  puede_aprobar_superior: v
                    ? form.puede_aprobar_superior
                    : false,
                })
              }
              label="Autoaprobación"
              title="Si un usuario de este nivel (superior al del equipo destino) crea una solicitud, se omite la fase de aprobadores y pasa directo a revisión del líder."
            />
            <span style={{ fontSize: 12, color: "var(--color-text)" }}>
              {form.auto_aprobar ? "Sí" : "No"}
            </span>
          </div>
        </label>

        <label className={styles.field}>
          <span>
            Aprobación como superior{" "}
            <InfoHint text="Permite a los usuarios de este nivel aprobar solicitudes de equipos cuyo líder tenga un nivel inferior. No disponible en el nivel más bajo." />
          </span>
          <div style={{ display: "flex", alignItems: "center", gap: 8, minHeight: 36 }}>
            <Switch
              checked={
                form.puede_aprobar_superior &&
                form.auto_aprobar &&
                !esNivelMinimo
              }
              onChange={(v) =>
                setForm({
                  ...form,
                  puede_aprobar_superior: v,
                })
              }
              disabled={!form.auto_aprobar || esNivelMinimo}
              label="Aprobación como superior"
              title="Requiere tener habilitada la autoaprobación y no pertenecer al nivel mínimo"
            />
            <span style={{ fontSize: 12, color: "var(--color-text)" }}>
              {form.puede_aprobar_superior &&
                form.auto_aprobar &&
                !esNivelMinimo
                ? "Sí"
                : "No"}
            </span>
          </div>
        </label>

        <label className={styles.field}>
          <span>
            Puede crear solicitudes{" "}
            <InfoHint text="Permite a los usuarios de este nivel crear solicitudes." />
          </span>

          <div style={{ display: "flex", alignItems: "center", gap: 8, minHeight: 36 }}>
            <Switch
              checked={form.puede_crear_solicitudes}
              onChange={(v) =>
                setForm({ ...form, puede_crear_solicitudes: v })
              }
              label="Puede crear solicitudes"
              title="Permite a los usuarios de este nivel acceder a Mis solicitudes y crear solicitudes."
            />

            <span style={{ fontSize: 12, color: "var(--color-text)" }}>
              {form.puede_crear_solicitudes ? "Sí" : "No"}
            </span>
          </div>
        </label>

        <label className={styles.field}>
          <span>
            Ver solicitudes como superior{" "}
            <InfoHint text="Permite visualizar las solicitudes creadas por usuarios de todos los niveles descendientes de este nivel. No concede permisos para aprobar ni modificar solicitudes." />
          </span>

          <div style={{
            display: "flex",
            alignItems: "center",
            gap: 8,
            minHeight: 36
          }}>
            <Switch
              checked={form.ver_solicitudes_como_superior}
              onChange={(v) =>
                setForm({
                  ...form,
                  ver_solicitudes_como_superior: v
                })
              }
              label="Ver solicitudes como superior"
              title="Permite consultar solicitudes de niveles inferiores."
            />

            <span style={{
              fontSize: 12,
              color: "var(--color-text)"
            }}>
              {form.ver_solicitudes_como_superior ? "Sí" : "No"}
            </span>
          </div>
        </label>
      </div>



      <label className={styles.field} style={{ marginTop: 12 }}>
        <span>Color</span>
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <input
            type="color"
            aria-label="Selector de color"
            value={HEX_RE.test(form.color) ? form.color : "var(--color-sidebar)"}
            onChange={(e) => setForm({ ...form, color: e.target.value })}
            style={{ width: 44, height: 36, padding: 2, border: "1px solid var(--color-border)", borderRadius: 8, background: "var(--color-background)", cursor: "pointer" }}
          />
          <input
            className={styles.input}
            placeholder="#RRGGBB (vacío = neutro)"
            value={form.color}
            maxLength={7}
            onChange={(e) => setForm({ ...form, color: e.target.value })}
            style={{ width: 160, fontFamily: "monospace" }}
          />
          <span
            aria-label="Vista previa del color"
            title="Vista previa"
            style={{
              width: 28,
              height: 28,
              borderRadius: 999,
              border: "1px solid var(--color-border)",
              background: HEX_RE.test(form.color) ? form.color : "var(--color-sidebar)",
            }}
          />
          {form.color && (
            <button
              type="button"
              className={styles.btnSecondary}
              style={{ padding: "6px 10px", fontSize: 12 }}
              onClick={() => setForm({ ...form, color: "" })}
            >
              Quitar color
            </button>
          )}
        </div>
      </label>

      {error && (
        <div className={`${styles.msg} ${styles.msgError}`} style={{ marginTop: 12 }}>
          {error}
        </div>
      )}
    </Modal>
  );
}
