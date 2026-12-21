"use client";

import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "@/lib/api";
import type { CampanaInfo, SubCampanaInfo } from "@/lib/types";
import SearchableSelect, {
  type SearchableSelectOption,
} from "@/components/ui/SearchableSelect";

interface Props {
  campanaId: number | "";
  subcampanaId: number | "";
  entidadId?: number | "";
  onEntidadChange?: (entidadId: number | "") => void;
  onChange: (next: { campanaId: number | ""; subcampanaId: number | "" }) => void;
  selectStyle?: React.CSSProperties;
  selectClassName?: string;
  campanaAriaLabel?: string;
  subcampanaAriaLabel?: string;
}

/**
 * Filtro controlado de campaña/subcampaña. Carga las campañas visibles para el
 * usuario y las subcampañas de la campaña elegida.
 */
export default function FiltroCampanaSubcampana({
  campanaId,
  subcampanaId,
  entidadId,
  onEntidadChange,
  onChange,
  selectStyle,
  selectClassName,
  campanaAriaLabel = "Filtrar por campaña",
  subcampanaAriaLabel = "Filtrar por subcampaña",
}: Props) {
  const [campanas, setCampanas] = useState<CampanaInfo[]>([]);
  const [subcampanas, setSubcampanas] = useState<SubCampanaInfo[]>([]);

  const entidades = useMemo(() => {
    const map = new Map<number, string>();
    for (const campana of campanas) {
      if (typeof campana.entidad === "number") {
        map.set(
          campana.entidad,
          campana.entidad_nombre ?? `Entidad ${campana.entidad}`
        );
      }
    }
    return Array.from(map.entries())
      .map(([id, nombre]) => ({ id, nombre }))
      .sort((a, b) => a.nombre.localeCompare(b.nombre));
  }, [campanas]);

  const campanasVisibles = useMemo(
    () =>
      entidadId === undefined || entidadId === ""
        ? campanas
        : campanas.filter((campana) => campana.entidad === entidadId),
    [campanas, entidadId]
  );

  useEffect(() => {
    let cancel = false;
    apiFetch<CampanaInfo[] | { results: CampanaInfo[] }>("/api/campanas/campanas/")
      .then((data) => {
        if (cancel) return;
        const arr = Array.isArray(data)
          ? data
          : (data as { results: CampanaInfo[] }).results ?? [];
        setCampanas(arr.filter((c) => c.activo));
      })
      .catch(() => {
        if (!cancel) setCampanas([]);
      });
    return () => {
      cancel = true;
    };
  }, []);

  useEffect(() => {
    let cancel = false;
    if (!campanaId) {
      setSubcampanas([]);
      return () => {
        cancel = true;
      };
    }

    apiFetch<SubCampanaInfo[] | { results: SubCampanaInfo[] }>(
      `/api/campanas/subcampanas/?campana_id=${campanaId}`
    )
      .then((data) => {
        if (cancel) return;
        const arr = Array.isArray(data)
          ? data
          : (data as { results: SubCampanaInfo[] }).results ?? [];
        setSubcampanas(arr.filter((s) => s.activo));
      })
      .catch(() => {
        if (!cancel) setSubcampanas([]);
      });
    return () => {
      cancel = true;
    };
  }, [campanaId]);

  const entidadesOptions: SearchableSelectOption[] = entidades.map((entidad) => ({
    value: String(entidad.id),
    label: entidad.nombre,
  }));

  const campanasOptions: SearchableSelectOption[] = campanasVisibles.map((campana) => ({
    value: String(campana.id),
    label: campana.nombre,
  }));

  const subcampanasOptions: SearchableSelectOption[] = subcampanas.map((subcampana) => ({
    value: String(subcampana.id),
    label: subcampana.nombre,
  }));

  const base: React.CSSProperties = {
    border: "1px solid var(--color-border)",
    borderRadius: 8,
    padding: "8px 12px",
    fontSize: 13,
    background: "var(--color-select)",
    minWidth: 170,
    ...selectStyle,
  };

  return (
    <>
      {onEntidadChange && (
        <SearchableSelect
          value={entidadId === undefined ? "" : String(entidadId)}
          options={entidadesOptions}
          placeholder="--Seleccionar Entidad--"
          onChange={(nextValue) => {
            onEntidadChange(nextValue ? Number(nextValue) : "");
            onChange({ campanaId: "", subcampanaId: "" });
          }}
          style={base}
          className={selectClassName}
          title="Filtrar por entidad"
          ariaLabel="Filtrar por entidad"
        />
      )}

      <SearchableSelect
        value={campanaId === "" ? "" : String(campanaId)}
        options={campanasOptions}
        placeholder="--Seleccionar campaña--"
        onChange={(nextValue) =>
          onChange({
            campanaId: nextValue ? Number(nextValue) : "",
            subcampanaId: "",
          })
        }
        style={base}
        className={selectClassName}
        title="Filtrar por campaña"
        ariaLabel={campanaAriaLabel}
      />

      <SearchableSelect
        value={subcampanaId === "" ? "" : String(subcampanaId)}
        options={subcampanasOptions}
        placeholder="--Seleccionar subcampaña--"
        onChange={(nextValue) =>
          onChange({
            campanaId,
            subcampanaId: nextValue ? Number(nextValue) : "",
          })
        }
        style={base}
        className={selectClassName}
        disabled={!campanaId}
        title="Filtrar por subcampaña"
        ariaLabel={subcampanaAriaLabel}
      />
    </>
  );
}
