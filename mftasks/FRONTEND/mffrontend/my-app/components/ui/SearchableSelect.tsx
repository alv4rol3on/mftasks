"use client";

import { useEffect, useMemo, useRef, useState } from "react";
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
  const containerRef = useRef<HTMLDivElement>(null);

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
      if (
        containerRef.current &&
        !containerRef.current.contains(event.target as Node)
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

      {open && !disabled && (
        <div className={styles.dropdown}>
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

          <div className={styles.options} role="listbox" aria-label={accessibleLabel}>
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
        </div>
      )}
    </div>
  );
}
