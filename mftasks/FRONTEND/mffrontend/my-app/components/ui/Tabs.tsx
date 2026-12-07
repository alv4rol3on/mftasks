"use client";

import styles from "./Tabs.module.css";

export type TabItem = {
  id: string;
  label: string;
};

type Props = {
  items: TabItem[];
  value: string;
  onChange: (id: string) => void;
  ariaLabel?: string;
  className?: string;
};

export default function Tabs({
  items,
  value,
  onChange,
  ariaLabel,
  className,
}: Props) {
  return (
    <div
      role="tablist"
      aria-label={ariaLabel}
      className={`${styles.tabs}${className ? ` ${className}` : ""}`}
    >
      {items.map((item) => {
        const active = item.id === value;

        return (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={active}
            className={`${styles.tabBtn}${active ? ` ${styles.tabBtnActive}` : ""}`}
            onClick={() => onChange(item.id)}
          >
            {item.label}
          </button>
        );
      })}
    </div>
  );
}
