"use client";

import Modal from "@/components/ui/Modal";

import type { NivelPreviewEliminacion } from "@/lib/types";

import styles from "./AdminSections.module.css";

type Props = {
  preview: NivelPreviewEliminacion;
  onClose: () => void;
  onConfirm: () => void | Promise<void>;
  confirmando?: boolean;
};

export default function NivelEliminarModal({
  preview,
  onClose,
  onConfirm,
  confirmando = false,
}: Props) {
  const nombreActualPorId = new Map<number, string>();
  const nombreNuevoPorId = new Map<number, string>();

  for (const item of preview.niveles_finales) {
    nombreActualPorId.set(item.id, item.nombre_actual);
    nombreNuevoPorId.set(item.id, item.nombre_nuevo);
  }
  nombreActualPorId.set(preview.nivel.id, preview.nivel.nombre);
  nombreNuevoPorId.set(preview.nivel.id, "Eliminado");

  const nombreSuperior = (id: number | null) => {
    if (id == null) return "Ninguno (raíz)";
    return (
      nombreActualPorId.get(id) ??
      nombreNuevoPorId.get(id) ??
      `Nivel ${id}`
    );
  };

  const nombreSuperiorNuevo = (id: number | null) => {
    if (id == null) return "Ninguno (raíz)";
    return nombreNuevoPorId.get(id) ?? nombreActualPorId.get(id) ?? `Nivel ${id}`;
  };

  const footer = (
    <>
      <button
        type="button"
        className={styles.btnSecondary}
        onClick={onClose}
        disabled={confirmando}
      >
        Cancelar
      </button>
      <button
        type="button"
        className={styles.btnDanger}
        onClick={() => void onConfirm()}
        disabled={confirmando || !preview.puede_eliminar}
      >
        {confirmando ? "Eliminando..." : "Eliminar nivel"}
      </button>
    </>
  );

  return (
    <Modal
      title={`Vista previa · Eliminar ${preview.nivel.nombre}`}
      onClose={onClose}
      maxWidth={720}
      footer={footer}
    >
      {!preview.puede_eliminar && (
        <div className={`${styles.msg} ${styles.msgError}`}>
          {preview.motivo ?? "No se puede eliminar este nivel."}
        </div>
      )}

      {preview.puede_eliminar && (
        <>
          <div className={styles.dangerBox}>
            Se eliminará <strong>{preview.nivel.nombre}</strong>.
            {preview.nuevo_superior ? (
              <>
                {" "}
                <strong>
                  {nombreSuperiorNuevo(preview.nuevo_superior.id)}
                </strong>{" "}
                pasará a ser superior directo de los niveles que dependían del
                nivel eliminado.
              </>
            ) : (
              " Los niveles que dependían del eliminado quedarán como raíz."
            )}{" "}
            Las etiquetas se renumerarán automáticamente.
          </div>

          <div className={styles.modalHint}>
            Cambios de jerarquía y nombres:
          </div>

          {preview.niveles_afectados.length === 0 ? (
            <div style={{ fontSize: 13, color: "var(--color-text-secondary)" }}>
              No hay otros niveles afectados.
            </div>
          ) : (
            <div className={styles.tableWrap}>
              <table className={styles.table}>
                <thead>
                  <tr>
                    <th>Nivel actual</th>
                    <th>Nuevo nombre</th>
                    <th>Superior actual</th>
                    <th>Nuevo superior</th>
                  </tr>
                </thead>
                <tbody style={{ backgroundColor: "var(--color-table-row)" }}>
                  {preview.niveles_afectados.map((item) => (
                    <tr key={item.id}>
                      <td style={{ fontWeight: 600 }}>{item.nombre_actual}</td>
                      <td>{item.nombre_nuevo}</td>
                      <td>{nombreSuperior(item.superior_actual)}</td>
                      <td>{nombreSuperiorNuevo(item.superior_nuevo)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {preview.equipos_afectados.length > 0 && (
            <>
              <div className={styles.modalHint} style={{ marginTop: 14 }}>
                Equipos que serán reasignados:
              </div>
              <div className={styles.tableWrap}>
                <table className={styles.table}>
                  <thead>
                    <tr>
                      <th>Equipo</th>
                      <th>Nivel actual</th>
                      <th>Nuevo nivel</th>
                    </tr>
                  </thead>
                  <tbody style={{ backgroundColor: "var(--color-table-row)" }}>
                    {preview.equipos_afectados.map((equipo) => (
                      <tr key={equipo.id}>
                        <td style={{ fontWeight: 600 }}>{equipo.nombre}</td>
                        <td>{equipo.nivel_actual}</td>
                        <td>{equipo.nivel_nuevo ?? "Sin nivel"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </>
      )}
    </Modal>
  );
}
