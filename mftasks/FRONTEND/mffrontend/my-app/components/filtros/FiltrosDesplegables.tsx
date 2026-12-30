"use client";

import type { ReactNode } from "react";
import styles from "@/app/(dashboard)/tareas/Tareas.module.css";

type Props = {
  hayFiltros: boolean;
  children: ReactNode;
  ariaLabel?: string;
};

export default function FiltrosDesplegables({
  hayFiltros,
  children,
  ariaLabel = "Abrir filtros de solicitudes",
}: Props) {
  return (
    <details className={styles.filtersDisclosure}>
      <summary aria-label={ariaLabel}>
        <span className={styles.filterIcon} aria-hidden="true">
          ☷
        </span>
        <span className={styles.filterSummaryText}>Filtros</span>
        <span className={styles.filtersDisclosureHint}>
          {hayFiltros ? "Aplicados" : "Filtrar"}
        </span>
      </summary>
      <div className={styles.filtersDisclosureContent}>{children}</div>
    </details>
  );
}
