"use client";

import FiltroCampanaSubcampana from "@/components/filtros/FiltroCampanaSubcampana";
import MultiSelectCheckbox from "@/components/ui/MultiSelectCheckbox";
import { useCatalogos } from "@/components/CatalogosProvider";
import { ESTADOS_TAREA } from "@/app/(dashboard)/tareas/utils/tareasFilters";
import { estadoIgnoraRangoFechas } from "@/lib/services/tareasService";
import type { EstadoFiltro } from "@/lib/services/tareasService";
import type { OpcionEstado } from "@/lib/estadosTarea";
import styles from "./TaskFilters.module.css";

type Props = {
    entidadId?: number | "";
    onEntidadChange?: (entidadId: number | "") => void;
    campanaId: number | "";
    subcampanaId: number | "";
    onCampanaChange: (next: { campanaId: number | ""; subcampanaId: number | "" }) => void;
    estado: EstadoFiltro[];
    onEstadoChange: (estado: EstadoFiltro[]) => void;
    opcionesEstado?: OpcionEstado[];
    equipoId?: number | "";
    onEquipoChange?: (equipoId: number | "") => void;
    equipos?: { id: number; nombre: string }[];
    prioridad: string;
    onPrioridadChange: (prioridad: string) => void;
    desde: string;
    onDesdeChange: (fecha: string) => void;
    hasta: string;
    onHastaChange: (fecha: string) => void;
    busqueda: string;
    onBusquedaChange: (texto: string) => void;
    onBuscar: (e: React.FormEvent) => void;
    onLimpiar: () => void;
    hayFiltros: boolean;
    compacto?: boolean;
};

const selectStyle: React.CSSProperties = {
    width: "100%",
    minWidth: 0,
    height: 36,
    border: "1px solid var(--color-border)",
    borderRadius: 8,
    padding: "0 10px",
    background: "var(--color-background)",
    color: "var(--color-text)",
    fontSize: 13,
};

export default function TaskFilters({
    entidadId,
    onEntidadChange,
    campanaId,
    subcampanaId,
    onCampanaChange,
    estado,
    onEstadoChange,
    opcionesEstado,
    equipoId,
    onEquipoChange,
    equipos,
    prioridad,
    onPrioridadChange,
    desde,
    onDesdeChange,
    hasta,
    onHastaChange,
    busqueda,
    onBusquedaChange,
    onBuscar,
    onLimpiar,
    hayFiltros,
    compacto = false,
}: Props) {
    const { prioridades } = useCatalogos();
    const fechaDeshabilitada = estadoIgnoraRangoFechas(estado);
    const tituloFecha = fechaDeshabilitada
        ? "Este estado no usa rango de fechas"
        : "Campo de fecha a filtrar";

    return (
        <section
            className={`${styles.filters} ${compacto ? styles.compact : ""}`}
            aria-label="Filtros de tareas"
        >
            <div className={`${styles.field} ${styles.campaignField}`}>
                <span className={styles.label}>Entidad, campaña y subcampaña</span>
                <div className={styles.campaignRow}>
                    <FiltroCampanaSubcampana
                        entidadId={entidadId}
                        onEntidadChange={onEntidadChange}
                        campanaId={campanaId}
                        subcampanaId={subcampanaId}
                        onChange={onCampanaChange}
                        selectStyle={selectStyle}
                        selectClassName={styles.control}
                        campanaAriaLabel="Filtrar por campaña"
                        subcampanaAriaLabel="Filtrar por subcampaña"
                    />
                </div>
            </div>

            <div className={`${styles.field} ${styles.shortField}`}>
                <span className={styles.label}>Estado</span>
                <MultiSelectCheckbox
                    options={opcionesEstado ?? ESTADOS_TAREA}
                    value={estado}
                    onChange={(seleccion) =>
                        onEstadoChange(seleccion as EstadoFiltro[])
                    }
                    className={styles.control}
                />
            </div>

            {onEquipoChange && (
                <label className={`${styles.field} ${styles.shortField}`}>
                    <span className={styles.label}>Equipo encargado</span>
                    <select
                        value={equipoId ?? ""}
                        onChange={(e) =>
                            onEquipoChange(
                                e.target.value ? Number(e.target.value) : ""
                            )
                        }
                        className={styles.control}
                        title="Filtrar por equipo encargado"
                    >
                        <option value="">Todos</option>
                        {(equipos ?? []).map((equipo) => (
                            <option key={equipo.id} value={equipo.id}>
                                {equipo.nombre}
                            </option>
                        ))}
                    </select>
                </label>
            )}

            <label className={`${styles.field} ${styles.shortField}`}>
                <span className={styles.label}>Prioridad</span>
                <select
                    value={prioridad}
                    onChange={(e) => onPrioridadChange(e.target.value)}
                    className={styles.control}
                    title="Filtrar por prioridad"
                >
                    <option value="">Todas</option>
                    {prioridades
                        .filter((opcion) => opcion.activo)
                        .map((opcion) => (
                            <option key={opcion.codigo} value={opcion.codigo}>
                                {opcion.nombre}
                            </option>
                        ))}
                </select>
            </label>

            <label className={`${styles.field} ${styles.shortField}`}>
                <span className={styles.label}>Desde</span>
                <input
                    type="date"
                    value={desde}
                    max={hasta || undefined}
                    onChange={(e) => onDesdeChange(e.target.value)}
                    className={styles.control}
                    title={tituloFecha}
                    disabled={fechaDeshabilitada}
                />
            </label>

            <label className={`${styles.field} ${styles.shortField}`}>
                <span className={styles.label}>Hasta</span>
                <input
                    type="date"
                    value={hasta}
                    min={desde || undefined}
                    onChange={(e) => onHastaChange(e.target.value)}
                    className={styles.control}
                    title={tituloFecha}
                    disabled={fechaDeshabilitada}
                />
            </label>

            {/*<form className={`${styles.field} ${styles.searchField}`} onSubmit={onBuscar} role="search">
                <label className={styles.label} htmlFor="buscar-tarea">Buscar</label>
                <div className={styles.searchRow}>
                    <input
                        id="buscar-tarea"
                        value={busqueda}
                        onChange={(e) => onBusquedaChange(e.target.value)}
                        placeholder="Ticket, asunto o descripción..."
                        className={styles.control}
                    />
                    <button type="submit" className={styles.searchButton}>Buscar</button>
                </div>
            </form>*/}

            <div className={styles.actions}>
                {hayFiltros && (
                    <button type="button" onClick={onLimpiar} className={styles.clearButton}>
                        Limpiar filtros
                    </button>
                )}
            </div>
        </section>
    );
}
