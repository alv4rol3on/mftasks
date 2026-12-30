"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { CSSProperties } from "react";
import styles from "./SearchableSelect.module.css";

export interface SearchableSelectOption {
  value: string;
  label: string;
  sublabel?: string;
}

/** Alias compatible con los componentes que ya importan SearchableOption. */
export type SearchableOption = SearchableSelectOption;

interface Props {
  value: string;
  options: SearchableSelectOption[];
  onChange: (value: string) => void;
  placeholder: string;
  disabled?: boolean;
  style?: React.CSSProperties;
  className?: string;
  ariaLabel?: string;
  title?: string;
}

export default function SearchableSelect({
  value,
  options,
  onChange,
  placeholder,
  disabled = false,
  style,
  className,
  ariaLabel,
  title,
}: Props) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [posicion, setPosicion] = useState<CSSProperties>({});
  const containerRef = useRef<HTMLDivElement>(null);
  const dropdownRef = useRef<HTMLDivElement>(null);

  const accessibleLabel = ariaLabel ?? placeholder;
  const selected = options.find((option) => option.value === value);

  const filteredOptions = useMemo(() => {
    const query = search.trim().toLocaleLowerCase();
    if (!query) return options;
    return options.filter((option) =>
      option.label.toLocaleLowerCase().includes(query)
    );
  }, [options, search]);

  useEffect(() => {
    if (!open) return;

    const handlePointerDown = (event: PointerEvent) => {
      const objetivo = event.target as Node;
      if (
        !containerRef.current?.contains(objetivo) &&
        !dropdownRef.current?.contains(objetivo)
      ) {
        setOpen(false);
        setSearch("");
      }
    };

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        setSearch("");
      }
    };

    document.addEventListener("pointerdown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);

    return () => {
      document.removeEventListener("pointerdown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;

    const actualizarPosicion = () => {
      const container = containerRef.current;
      if (!container) return;

      const rect = container.getBoundingClientRect();
      const ancho = Math.max(rect.width, 220);
      const left = Math.max(
        8,
        Math.min(rect.left, window.innerWidth - ancho - 8)
      );
      const espacioAbajo = window.innerHeight - rect.bottom;
      const espacioArriba = rect.top;
      const mostrarAbajo =
        espacioAbajo >= 300 || espacioAbajo >= espacioArriba;
      const disponible = mostrarAbajo
        ? espacioAbajo - 8
        : espacioArriba - 8;

      setPosicion({
        position: "fixed",
        left,
        width: ancho,
        maxHeight: Math.max(160, disponible),
        overflowY: "auto",
        ...(mostrarAbajo
          ? { top: rect.bottom + 5 }
          : { bottom: window.innerHeight - rect.top + 5 }),
      });
    };

    actualizarPosicion();
    window.addEventListener("resize", actualizarPosicion);
    window.addEventListener("scroll", actualizarPosicion, true);
    return () => {
      window.removeEventListener("resize", actualizarPosicion);
      window.removeEventListener("scroll", actualizarPosicion, true);
    };
  }, [open]);

  const choose = (nextValue: string) => {
    onChange(nextValue);
    setOpen(false);
    setSearch("");
  };

  return (
    <div className={styles.container} ref={containerRef}>
      <button
        type="button"
        className={[styles.trigger, className].filter(Boolean).join(" ")}
        style={style}
        disabled={disabled}
        title={title}
        aria-label={accessibleLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((current) => !current)}
      >
        <span className={styles.selectedLabel}>
          {selected?.label ?? placeholder}
        </span>
        <span className={styles.arrow} aria-hidden="true">▾</span>
      </button>

      {open &&
        !disabled &&
        createPortal(
          <div
            ref={dropdownRef}
            className={styles.dropdown}
            style={posicion}
          >
            <div className={styles.searchWrapper}>
              <input
                autoFocus
                type="search"
                className={styles.searchInput}
                placeholder="Buscar..."
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                aria-label={`Buscar ${accessibleLabel.toLowerCase()}`}
              />
            </div>

            <div
              className={styles.options}
              role="listbox"
              aria-label={accessibleLabel}
            >
              <button
                type="button"
                className={`${styles.option} ${value === "" ? styles.optionSelected : ""}`}
                role="option"
                aria-selected={value === ""}
                onClick={() => choose("")}
              >
                {placeholder}
              </button>

              {filteredOptions.map((option) => (
                <button
                  key={option.value}
                  type="button"
                  className={`${styles.option} ${value === option.value ? styles.optionSelected : ""}`}
                  role="option"
                  aria-selected={value === option.value}
                  onClick={() => choose(option.value)}
                >
                  {option.label}
                </button>
              ))}

              {filteredOptions.length === 0 && (
                <div className={styles.empty}>No se encontraron resultados.</div>
              )}
            </div>
          </div>,
          document.body
        )}
    </div>
  );
}
