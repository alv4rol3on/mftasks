"use client";

import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "@/lib/api";
import {
    esDiaLaborable,
    fechaHoraEnHorario,
    horasValidasParaFecha,
    obtenerCalendarioLaboral,
    type CalendarioPorFecha,
} from "@/lib/calendarioLaboral";
import { EquipoInfo, EquipoMiembro, EquipoMiembroDetallado, Task } from "@/lib/types";
import { useCatalogos } from "@/components/CatalogosProvider";
import MultiSelectCheckbox from "@/components/ui/MultiSelectCheckbox";
import styles from "./TaskIniciarForm.module.css";

interface SubtareaForm {
    key: string;
    descripcion: string;
    asignados: number[];
    peso: number;
    dependeDe: string;
}

export interface DependenciaPayload {
    bloqueada: number;
    bloqueadora: number;
}

export type IniciarTareaPayload = {
    fecha_inicio: string;
    fecha_entrega_aproximada: string;
    prioridad: string;
    subtareas: { descripcion: string; asignados: number[]; peso: number }[];
    dependencias: DependenciaPayload[];
};

type Props = {
    tarea: Task;
    accionando?: boolean;
    onCancel: () => void;
    onSubmit: (tarea: Task, payload: IniciarTareaPayload) => void | Promise<void>;
};

const pad = (n: number) => String(n).padStart(2, "0");

const aFechaInput = (d: Date) =>
    `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

const combinarFechaHora = (fecha: string, hora: string) => `${fecha}T${hora}`;

let contadorFila = 1;

const crearFila = (): SubtareaForm => ({
    key: `s${contadorFila++}`,
    descripcion: "",
    asignados: [],
    peso: 1,
    dependeDe: "",
});

export default function TaskIniciarForm({
    tarea,
    accionando,
    onCancel,
    onSubmit,
}: Props) {
    const { prioridades } = useCatalogos();
    const [miembros, setMiembros] = useState<EquipoMiembro[]>([]);
    const [prioridad, setPrioridad] = useState("");
    const [horarios, setHorarios] = useState<CalendarioPorFecha>({});
    const [cargandoHorarios, setCargandoHorarios] = useState(true);
    const [fechaInicioDia, setFechaInicioDia] = useState("");
    const [horaInicio, setHoraInicio] = useState("");
    const [fechaEntregaDia, setFechaEntregaDia] = useState("");
    const [horaEntrega, setHoraEntrega] = useState("");
    const [subtareas, setSubtareas] = useState<SubtareaForm[]>(() => [crearFila()]);
    const [error, setError] = useState<string | null>(null);
    const [enviando, setEnviando] = useState(false);

    useEffect(() => {
        apiFetch<EquipoInfo>(`/api/usuarios/equipos/${tarea.equipo}/`)
            .then((equipo) => {
                const miembrosRaw = equipo.miembros as unknown as (EquipoMiembro | EquipoMiembroDetallado)[];
                const normalizados: EquipoMiembro[] = miembrosRaw
                    .map((m) => {
                        const det = m as EquipoMiembroDetallado;
                        if ("id_usuario" in det) {
                            if (det.estado && det.estado !== "ACTIVO") return null;
                            return {
                                id: det.id_usuario,
                                email: det.email,
                                nombres: det.nombres,
                                apellidos: det.apellidos,
                                cargo: det.cargo,
                            } as EquipoMiembro;
                        }
                        return m as EquipoMiembro;
                    })
                    .filter(Boolean) as EquipoMiembro[];

                const todos: EquipoMiembro[] = [...normalizados];
                if (equipo.lider && !todos.some((m) => m.id === equipo.lider!.id)) {
                    todos.unshift(equipo.lider);
                }
                setMiembros(todos);
            })
            .catch((e: Error) => setError(e.message));
    }, [tarea.equipo]);

    useEffect(() => {
        const hoy = new Date();
        const hasta = new Date(hoy);
        hasta.setDate(hasta.getDate() + 400);
        obtenerCalendarioLaboral(aFechaInput(hoy), aFechaInput(hasta))
            .then(setHorarios)
            .catch((e: Error) =>
                setError(`No se pudo cargar el calendario laboral: ${e.message}`)
            )
            .finally(() => setCargandoHorarios(false));
    }, []);

    const limitesInicio = useMemo(() => {
        const hoy = new Date();
        const max = new Date(hoy);
        max.setDate(max.getDate() + 5);
        return { min: aFechaInput(hoy), max: aFechaInput(max) };
    }, []);

    const fechaInicio = useMemo(
        () =>
            fechaInicioDia && horaInicio
                ? combinarFechaHora(fechaInicioDia, horaInicio)
                : "",
        [fechaInicioDia, horaInicio]
    );

    const fechaEntrega = useMemo(
        () =>
            fechaEntregaDia && horaEntrega
                ? combinarFechaHora(fechaEntregaDia, horaEntrega)
                : "",
        [fechaEntregaDia, horaEntrega]
    );

    const horasInicioDisponibles = useMemo(
        () =>
            fechaInicioDia
                ? horasValidasParaFecha(horarios, fechaInicioDia, false)
                : [],
        [horarios, fechaInicioDia]
    );

    const horasEntregaDisponibles = useMemo(() => {
        if (!fechaEntregaDia) return [];

        const horas = horasValidasParaFecha(horarios, fechaEntregaDia, true);

        if (fechaEntregaDia === fechaInicioDia && horaInicio) {
            return horas.filter((hora) => hora > horaInicio);
        }

        return horas;
    }, [horarios, fechaEntregaDia, fechaInicioDia, horaInicio]);

    const seleccionarFechaInicio = (fecha: string) => {
        if (!fecha || !esDiaLaborable(horarios, fecha)) {
            setFechaInicioDia("");
            setHoraInicio("");
            setError("La fecha de inicio debe corresponder a un día laborable.");
            return;
        }

        setError(null);
        setFechaInicioDia(fecha);

        const opciones = horasValidasParaFecha(horarios, fecha, false);
        const nuevaHora = opciones.includes(horaInicio)
            ? horaInicio
            : opciones[0] ?? "";

        setHoraInicio(nuevaHora);

        if (fechaEntregaDia && fechaEntregaDia < fecha) {
            setFechaEntregaDia("");
            setHoraEntrega("");
        } else if (
            fechaEntregaDia === fecha &&
            horaEntrega &&
            nuevaHora &&
            horaEntrega <= nuevaHora
        ) {
            const opciones = horasValidasParaFecha(horarios, fecha, true).filter(
                (hora) => hora > nuevaHora
            );
            setHoraEntrega(opciones[0] ?? "");
        }
    };

    const seleccionarFechaEntrega = (fecha: string) => {
        if (!fecha || !esDiaLaborable(horarios, fecha)) {
            setFechaEntregaDia("");
            setHoraEntrega("");
            setError("La fecha de entrega debe corresponder a un día laborable.");
            return;
        }

        setError(null);
        setFechaEntregaDia(fecha);

        let opciones = horasValidasParaFecha(horarios, fecha, true);

        if (fecha === fechaInicioDia && horaInicio) {
            opciones = opciones.filter((hora) => hora > horaInicio);
        }

        setHoraEntrega(
            opciones.includes(horaEntrega) ? horaEntrega : opciones[0] ?? ""
        );
    };

    const seleccionarHoraInicio = (hora: string) => {
        if (!fechaHoraEnHorario(horarios, fechaInicioDia, hora)) {
            setError("La hora de inicio debe estar dentro del horario laboral del día seleccionado.");
            return;
        }

        setError(null);
        setHoraInicio(hora);

        if (
            fechaEntregaDia === fechaInicioDia &&
            horaEntrega &&
            horaEntrega <= hora
        ) {
            const opciones = horasValidasParaFecha(
                horarios,
                fechaEntregaDia,
                true
            ).filter((h) => h > hora);
            setHoraEntrega(opciones[0] ?? "");
        }
    };

    const actualizar = (index: number, campo: keyof SubtareaForm, valor: string | number) => {
        setSubtareas((prev) =>
            prev.map((s, i) => (i === index ? { ...s, [campo]: valor } : s))
        );
    };

    const actualizarAsignados = (index: number, ids: string[]) => {
        setSubtareas((prev) =>
            prev.map((s, i) =>
                i === index ? { ...s, asignados: ids.map(Number) } : s
            )
        );
    };

    const opcionesMiembros = useMemo(
        () =>
            miembros.map((m) => ({
                value: String(m.id),
                label: `${m.nombres} ${m.apellidos}`.trim(),
            })),
        [miembros]
    );

    const agregar = () => {
        setSubtareas((prev) => [...prev, crearFila()]);
    };

    const quitar = (index: number) => {
        const key = subtareas[index]?.key;
        setSubtareas((prev) =>
            prev
                .filter((_, i) => i !== index)
                .map((s) => (s.dependeDe === key ? { ...s, dependeDe: "" } : s))
        );
    };

    const confirmar = async () => {
        if (!fechaInicio || !fechaEntrega) {
            setError("Debe indicar la fecha de inicio y de entrega aproximada.");
            return;
        }

        if (!prioridad) {
            setError("Debe seleccionar la prioridad de la solicitud.");
            return;
        }

        if (cargandoHorarios) {
            setError("Espera a que se cargue el calendario laboral.");
            return;
        }

        if (Object.keys(horarios).length === 0) {
            setError("No se pudo cargar el calendario laboral configurado.");
            return;
        }

        if (
            fechaInicioDia < limitesInicio.min ||
            fechaInicioDia > limitesInicio.max
        ) {
            setError("La fecha de inicio debe estar entre hoy y 5 días después.");
            return;
        }

        if (!fechaHoraEnHorario(horarios, fechaInicioDia, horaInicio)) {
            setError(
                "La hora de inicio debe estar dentro del horario laboral del día seleccionado."
            );
            return;
        }

        if (!fechaHoraEnHorario(horarios, fechaEntregaDia, horaEntrega, true)) {
            setError(
                "La hora de entrega debe estar dentro del horario laboral del día seleccionado."
            );
            return;
        }

        if (fechaEntrega <= fechaInicio) {
            setError("La fecha de entrega aproximada debe ser posterior a la fecha de inicio.");
            return;
        }

        const validas = subtareas.filter(
            (s) => s.descripcion.trim() && s.asignados.length > 0
        );

        if (validas.length === 0) {
            setError("Debe asignar al menos una subtarea completa.");
            return;
        }

        const clavesValidas = new Set(validas.map((s) => s.key));

        const depMap = new Map<string, string>();
        for (const s of validas) {
            if (s.dependeDe && clavesValidas.has(s.dependeDe)) {
                depMap.set(s.key, s.dependeDe);
            }
        }

        const enCamino = new Set<string>();
        const visitados = new Set<string>();
        const hayCiclo = (key: string): boolean => {
            if (enCamino.has(key)) return true;
            if (visitados.has(key)) return false;
            enCamino.add(key);
            const siguiente = depMap.get(key);
            if (siguiente && hayCiclo(siguiente)) return true;
            enCamino.delete(key);
            visitados.add(key);
            return false;
        };

        for (const s of validas) {
            if (hayCiclo(s.key)) {
                setError("Las dependencias forman un ciclo.");
                return;
            }
        }

        const dependencias: DependenciaPayload[] = validas
            .filter((s) => s.dependeDe && clavesValidas.has(s.dependeDe))
            .map((s) => ({
                bloqueada: validas.findIndex((v) => v.key === s.key),
                bloqueadora: validas.findIndex((v) => v.key === s.dependeDe),
            }));

        setError(null);
        setEnviando(true);
        try {
            await onSubmit(tarea, {
                fecha_inicio: fechaInicio,
                fecha_entrega_aproximada: fechaEntrega,
                prioridad,
                subtareas: validas.map((s) => ({
                    descripcion: s.descripcion.trim(),
                    asignados: s.asignados,
                    peso: Number(s.peso) || 1,
                })),
                dependencias,
            });
        } catch (e) {
            setError((e as Error).message);
        } finally {
            setEnviando(false);
        }
    };

    const ocupado = !!accionando || enviando;

    return (
        <form
            className={styles.form}
            onSubmit={(e) => {
                e.preventDefault();
                void confirmar();
            }}
        >
            <section className={styles.section}>
                <div className={styles.sectionHeader}>
                    <h2 className={styles.sectionTitle}>Fechas de la solicitud</h2>
                </div>

                <label className={styles.field} style={{ maxWidth: 320, marginBottom: 12 }}>
                    <span>Prioridad</span>
                    <select
                        value={prioridad}
                        onChange={(e) => setPrioridad(e.target.value)}
                        className={styles.input}
                        disabled={ocupado}
                        aria-label="Prioridad de la solicitud"
                    >
                        <option value="">— Seleccionar prioridad —</option>
                        {prioridades
                            .filter((opcion) => opcion.activo)
                            .map((opcion) => (
                                <option key={opcion.codigo} value={opcion.codigo}>
                                    {opcion.nombre}
                                </option>
                            ))}
                    </select>
                    <small>La define el receptor de la solicitud al iniciar la tarea.</small>
                </label>

                <div className={styles.datesRow}>
                    <label className={styles.field}>
                        <span>Fecha de inicio</span>
                        <div className={styles.dateTimeFields}>
                            <input
                                type="date"
                                value={fechaInicioDia}
                                min={limitesInicio.min}
                                max={limitesInicio.max}
                                onChange={(e) =>
                                    seleccionarFechaInicio(e.target.value)
                                }
                                className={styles.input}
                                disabled={ocupado}
                            />

                            <input
                                type="time"
                                step={60}
                                value={horaInicio}
                                onChange={(e) => seleccionarHoraInicio(e.target.value)}
                                className={styles.input}
                                disabled={ocupado || !fechaInicioDia}
                                aria-label="Hora de inicio"
                            />

                        </div>
                        <small>
                            Entre hoy y el {limitesInicio.max}. Solo horas del
                            horario laboral.
                        </small>
                        {fechaInicioDia &&
                            Object.keys(horarios).length > 0 &&
                            horasInicioDisponibles.length === 0 && (
                                <small>El día seleccionado no es laborable.</small>
                            )}
                    </label>

                    <label className={styles.field}>
                        <span>Fecha de entrega aproximada</span>
                        <div className={styles.dateTimeFields}>
                            <input
                                type="date"
                                value={fechaEntregaDia}
                                min={fechaInicioDia || limitesInicio.min}
                                onChange={(e) =>
                                    seleccionarFechaEntrega(e.target.value)
                                }
                                className={styles.input}
                                disabled={ocupado}
                            />

                            <input
                                type="time"
                                step={60}
                                value={horaEntrega}
                                onChange={(e) => {
                                    const hora = e.target.value;
                                    if (!hora) {
                                        setHoraEntrega("");
                                        return;
                                    }
                                    if (
                                        !fechaHoraEnHorario(horarios, fechaEntregaDia, hora, true) ||
                                        (fechaEntregaDia === fechaInicioDia && horaInicio && hora <= horaInicio)
                                    ) {
                                        setError("La hora de entrega debe ser posterior al inicio y estar dentro del horario laboral.");
                                        return;
                                    }
                                    setError(null);
                                    setHoraEntrega(hora);
                                }}
                                className={styles.input}
                                disabled={ocupado || !fechaEntregaDia}
                                aria-label="Hora de entrega"
                            />

                        </div>
                        <small>
                            Debe ser posterior al inicio y dentro del horario
                            laboral.
                        </small>
                        {fechaEntregaDia &&
                            Object.keys(horarios).length > 0 &&
                            horasEntregaDisponibles.length === 0 && (
                                <small>El día seleccionado no es laborable.</small>
                            )}
                    </label>
                </div>
            </section>

            <section className={styles.section}>
                <div className={styles.sectionHeader}>
                    <h2 className={styles.sectionTitle}>Subtareas</h2>
                    <p className={styles.sectionHint}>Asigna responsables, peso y dependencias. La última columna permite eliminar una fila.</p>
                </div>

                <div className={styles.subtaskHeader} aria-hidden="true">
                    <span>Descripción</span>
                    <span>Asignados</span>
                    <span>Peso</span>
                    <span>Depende de</span>
                    <span></span>
                </div>

                <div className={styles.subtaskList}>
                    {subtareas.map((subtarea, index) => (
                        <div key={subtarea.key} className={styles.subtaskRow}>
                            <input
                                type="text"
                                placeholder="Descripción de la subtarea"
                                value={subtarea.descripcion}
                                onChange={(e) => actualizar(index, "descripcion", e.target.value)}
                                className={styles.input}
                                disabled={ocupado}
                                aria-label={`Descripción de la subtarea ${index + 1}`}
                            />

                            <MultiSelectCheckbox
                                options={opcionesMiembros}
                                value={subtarea.asignados.map(String)}
                                onChange={(ids) => actualizarAsignados(index, ids)}
                                textPrefix=""
                                emptyLabel="Asignar a…"
                                allLabel="Todos asignados"
                                itemPluralLabel="asignados"
                                buttonStyle={{ width: "100%", minWidth: 0, height: 37 }}
                            />

                            <input
                                type="number"
                                min={1}
                                max={10}
                                defaultValue={1}
                                value={subtarea.peso}
                                aria-label={`Peso de la subtarea ${index + 1}`}
                                placeholder="Peso"
                                onChange={(e) => actualizar(index, "peso", Number(e.target.value))}
                                className={styles.input}
                                disabled={ocupado}
                            />

                            <select
                                value={subtarea.dependeDe}
                                aria-label={`Dependencia de la subtarea ${index + 1}`}
                                onChange={(e) => actualizar(index, "dependeDe", e.target.value)}
                                className={styles.input}
                                disabled={ocupado || index === 0}
                                title={
                                    index === 0
                                        ? "La primera subtarea no puede tener dependencias"
                                        : "Subtarea que debe solucionarse antes"
                                }
                            >
                                <option value="">— Sin dependencia —</option>

                                {index > 0 &&
                                    subtareas
                                        .filter((s) => s.key !== subtarea.key)
                                        .map((s) => (
                                            <option key={s.key} value={s.key}>
                                                {s.descripcion.trim() ||
                                                    `Subtarea ${subtareas.findIndex((x) => x.key === s.key) + 1}`}
                                            </option>
                                        ))}
                            </select>

                            <button
                                type="button"
                                onClick={() => quitar(index)}
                                disabled={subtareas.length === 1 || ocupado}
                                className={styles.removeButton}
                                aria-label={`Eliminar subtarea ${index + 1}`}
                                title="Eliminar subtarea"
                            >
                                ✕
                            </button>
                        </div>
                    ))}
                </div>

                <button type="button" onClick={agregar} className={styles.addButton} disabled={ocupado}>
                    + Agregar subtarea
                </button>
            </section>

            {error && <p className={styles.error} role="alert">{error}</p>}

            <div className={styles.actions}>
                <button type="button" onClick={onCancel} className={styles.cancelButton} disabled={ocupado}>
                    Cancelar
                </button>
                <button type="submit" className={styles.submitButton} disabled={ocupado}>
                    {ocupado ? "Iniciando…" : "Iniciar tarea"}
                </button>
            </div>
        </form>
    );
}
