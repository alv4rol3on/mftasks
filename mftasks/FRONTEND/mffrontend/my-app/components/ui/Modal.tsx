"use client";

import { createPortal } from "react-dom";
import styles from "./Modal.module.css";

type Props = {
  title?: string;
  header?: React.ReactNode;
  onClose: () => void;
  children: React.ReactNode;
  footer?: React.ReactNode;
  maxWidth?: number;
  ariaLabel?: string;
  bodyClassName?: string;
  bodyVariant?: "default" | "plain";
  overlayClassName?: string;
};

export default function Modal({
  title,
  header,
  onClose,
  children,
  footer,
  maxWidth,
  ariaLabel,
  bodyClassName,
  bodyVariant = "default",
  overlayClassName,
}: Props) {
  return createPortal(
    <div
      className={`${styles.overlay}${overlayClassName ? ` ${overlayClassName}` : ""}`}
      role="presentation"
    >
      <div
        className={styles.modal}
        role="dialog"
        aria-modal="true"
        aria-label={ariaLabel ?? title}
        style={maxWidth ? { maxWidth } : undefined}
        onClick={(e) => e.stopPropagation()}
      >
        {header ? (
          <div className={styles.headerAccent}>
            <div className={styles.headerContent}>{header}</div>
            <button
              type="button"
              className={styles.closeAccent}
              onClick={onClose}
              aria-label="Cerrar"
            >
              ✕
            </button>
          </div>
        ) : (
          <div className={styles.header}>
            <h3 className={styles.title}>{title}</h3>
            <button
              type="button"
              className={styles.close}
              onClick={onClose}
              aria-label="Cerrar"
            >
              ✕
            </button>
          </div>
        )}

        <div
          className={
            bodyClassName ??
            (bodyVariant === "plain" ? styles.bodyPlain : styles.body)
          }
        >
          {children}
        </div>

        {footer && <div className={styles.footer}>{footer}</div>}
      </div>
    </div>, document.body
  );
}
