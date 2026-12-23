"use client";

import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "@/lib/api";
import {
    aceptarOtorgamiento as apiAceptarOtorgamiento,
    crearOtorgamiento as apiCrearOtorgamiento,
    rechazarOtorgamiento as apiRechazarOtorgamiento,
    reabrirSubtarea as apiReabrirSubtarea,
} from "@/lib/services/tareasService";
import {
    EquipoInfo,
    EquipoMiembroDetallado,
    SolicitudOtorgamiento,
    Subtarea,
    Task,
} from "@/lib/types";
import { useCatalogos } from "@/components/CatalogosProvider";
import IconButton from "@/components/ui/IconButton";
import RefreshButton from "@/components/ui/RefreshButton";
import ReabrirSubtareaDialog from "./ReabrirSubtareaDialog";
import {
    AceptarOtorgamientoDialog,
    RechazarOtorgamientoDialog,
    SolicitarOtorgamientoDialog,
} from "./OtorgamientosDialogs";
import styles from "./TaskModalDesarrollo.module.css";

type Props = {
    tarea: Task;
    puedeOperar: boolean;
    onAgregarAsignado?: (tareaId: number, subtareaId: number, usuarioId: number) => Promise<void>;
    onQuitarAsignado?: (tareaId: number, subtareaId: number, usuarioId: number) => Promise<void>;
    onCambiarPrioridad?: (tareaId: number, prioridad: string) => Promise<void>;
    onInactivarSubtarea?: (tareaId: number, subtareaId: number) => Promise<void>;
    onReactivarSubtarea?: (tareaId: number, subtareaId: number) => Promise<void>;
    onReabrirSubtarea?: (tareaId: number, subtareaId: number, motivo: string) => Promise<void>;
    onCrearOtorgamiento?: (
        tareaId: number,
        subtareaId: number,
        payload: { motivo: string; destinatario: number | null }
    ) => Promise<void>;
    onAceptarOtorgamiento?: (
        tareaId: number,
        otorgamientoId: number,
        motivo: string,
        usuarioId?: number
    ) => Promise<void>;
    onRechazarOtorgamiento?: (
        tareaId: number,
        otorgamientoId: number,
        motivo: string
    ) => Promise<void>;
    onTareaMutated?: () => void | Promise<void>;
};

export default function AssignmentPanel({
    tarea,
    puedeOperar,
    onAgregarAsignado,
    onQuitarAsignado,
    onCambiarPrioridad,
    onInactivarSubtarea,
    onReactivarSubtarea,
    onReabrirSubtarea,
    onCrearOtorgamiento,
    onAceptarOtorgamiento,
    onRechazarOtorgamiento,
    onTareaMutated,
}: Props) {
    const { prioridades } = useCatalogos();
    const [miembros, setMiembros] = useState<EquipoMiembroDetallado[]>([]);
    const [liderInfo, setLiderInfo] = useState<{ id: number; nombres: string; apellidos: string } | null>(null);
    const [miembrosLoading, setMiembrosLoading] = useState(false);
    const [miembrosError, setMiembrosError] = useState<string | null>(null);
    const [draftAgregar, setDraftAgregar] = useState<Record<number, number | "">>({});
    const [procesandoAsignacion, setProcesandoAsignacion] = useState<number | null>(null);
    const [prioridadDraft, setPrioridadDraft] = useState<string>(tarea.prioridad ?? "");
    const [guardandoPrioridad, setGuardandoPrioridad] = useState(false);
    const [inactivandoId, setInactivandoId] = useState<number | null>(null);
    const [asigMsg, setAsigMsg] = useState<string | null>(null);
    const [asigErr, setAsigErr] = useState<string | null>(null);
    const [reabrirTarget, setReabrirTarget] = useState<Subtarea | null>(null);
    const [renombrarTarget, setRenombrarTarget] = useState<Subtarea | null>(null);
    const [nuevoNombre, setNuevoNombre] = useState("");
    const [renombrando, setRenombrando] = useState(false);
    const [otorgarTarget, setOtorgarTarget] = useState<Subtarea | null>(null);
    const [aceptarOtorgamientoTarget, setAceptarOtorgamientoTarget] =
        useState<SolicitudOtorgamiento | null>(null);
    const [rechazarOtorgamientoTarget, setRechazarOtorgamientoTarget] =
        useState<SolicitudOtorgamiento | null>(null);
    const [procesandoOtorgamiento, setProcesandoOtorgamiento] = useState<number | null>(null);

    // No se permite activar ni desactivar subtareas durante estos estados.
    const bloquearActivacionSubtareas = [
        "EN_REVISION_FINAL",
        "STAND_BY",
        "REAPERTURA_PENDIENTE",
    ].includes(tarea.estado);

    const cargarMiembros = async () => {
        setMiembrosLoading(true);
        setMiembrosError(null);
        try {
            const data = await apiFetch<EquipoInfo>(`/api/usuarios/equipos/${tarea.equipo}/`);
            setMiembros(data.miembros ?? []);
            if (data.lider) {
                setLiderInfo({ id: data.lider.id, nombres: data.lider.nombres, apellidos: data.lider.apellidos });
            }
        } catch (e) {
            setMiembrosError((e as Error).message);
        } finally {
            setMiembrosLoading(false);
        }
    };

    useEffect(() => {
        // eslint-disable-next-line react-hooks/set-state-in-effect
        void cargarMiembros();
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [tarea.equipo]);

    useEffect(() => {
        // eslint-disable-next-line react-hooks/set-state-in-effect
        setDraftAgregar({});
        setPrioridadDraft(tarea.prioridad ?? "");
        setAsigMsg(null);
        setAsigErr(null);
        setOtorgarTarget(null);
        setAceptarOtorgamientoTarget(null);
        setRechazarOtorgamientoTarget(null);
    }, [tarea.id, tarea.prioridad]);

    const solicitudesOtorgamiento = useMemo(() => {
        const pendientes: SolicitudOtorgamiento[] = [];
        for (const subtarea of tarea.subtareas) {
            for (const solicitud of subtarea.solicitudes_otorgamiento ?? []) {
                if (solicitud.estado === "PENDIENTE") pendientes.push(solicitud);
            }
        }
        return pendientes.sort(
            (a, b) =>
                new Date(b.fecha_creacion).getTime() -
                new Date(a.fecha_creacion).getTime()
        );
    }, [tarea.subtareas]);

    {/*const opcionesAsignables = useMemo(() => {
        const map = new Map<number, string>();
        if (liderInfo) map.set(liderInfo.id, `${liderInfo.nombres} ${liderInfo.apellidos} (Líder)`);
        miembros.forEach((m) => {
            if (m.estado === "ACTIVO") {
                map.set(m.usuario.id, `${m.usuario.nombres} ${m.usuario.apellidos}`);
            }
        });
        return Array.from(map.entries()).map(([id, nombre]) => ({ id, nombre }));
    }, [miembros, liderInfo]);*/}

    const opcionesAsignables = useMemo(() => {
        const map = new Map<number, string>();

        if (
            liderInfo &&
            miembros.some(
                (m) =>
                    m.id_usuario === liderInfo.id &&
                    m.estado === "ACTIVO" &&
                    m.disponibilidad?.estado === "DISPONIBLE"
            )
        ) {
            map.set(
                liderInfo.id,
                `${liderInfo.nombres} ${liderInfo.apellidos} (Líder)`
            );
        }

        miembros.forEach((m) => {
            const idUsuario = m.id_usuario;

            if (
                typeof idUsuario === "number" &&
                m.estado === "ACTIVO" &&
                m.disponibilidad?.estado === "DISPONIBLE"
            ) {
                const nombres = m.nombres ?? m.usuario?.nombres ?? "";
                const apellidos = m.apellidos ?? m.usuario?.apellidos ?? "";

                map.set(idUsuario, `${nombres} ${apellidos}`.trim());
            }
        });

        return Array.from(map.entries()).map(([id, nombre]) => ({
            id,
            nombre,
        }));
    }, [miembros, liderInfo]);

    const hayCambioPrioridad =
        !!prioridadDraft && prioridadDraft !== (tarea.prioridad ?? "");

    const guardarPrioridad = async () => {
        if (!hayCambioPrioridad) return;
        setAsigErr(null);
        setAsigMsg(null);
        setGuardandoPrioridad(true);
        try {
            if (onCambiarPrioridad) {
                await onCambiarPrioridad(tarea.id, prioridadDraft);
            } else {
                await apiFetch(`/api/tasks/tasks/${tarea.id}/prioridad/`, {
                    method: "POST",
                    body: JSON.stringify({ prioridad: prioridadDraft }),
                });
            }
            setAsigMsg("Prioridad actualizada.");
            await onTareaMutated?.();
        } catch (e) {
            setAsigErr((e as Error).message);
        } finally {
            setGuardandoPrioridad(false);
        }
    };

    const handleAgregarAsignado = async (subtareaId: number) => {
        const usuarioId = draftAgregar[subtareaId];
        if (typeof usuarioId !== "number") return;
        setAsigErr(null);
        setAsigMsg(null);
        setProcesandoAsignacion(subtareaId);
        try {
            if (onAgregarAsignado) {
                await onAgregarAsignado(tarea.id, subtareaId, usuarioId);
            } else {
                await apiFetch(`/api/tasks/tasks/${tarea.id}/subtareas/${subtareaId}/asignados/agregar/`, {
                    method: "POST",
                    body: JSON.stringify({ usuario: usuarioId }),
                });
            }
            setDraftAgregar((prev) => ({ ...prev, [subtareaId]: "" }));
            setAsigMsg("Usuario agregado a la subtarea.");
            await onTareaMutated?.();
        } catch (e) {
            setAsigErr((e as Error).message);
        } finally {
            setProcesandoAsignacion(null);
        }
    };

    const handleQuitarAsignado = async (subtareaId: number, usuarioId: number) => {
        setAsigErr(null);
        setAsigMsg(null);
        setProcesandoAsignacion(subtareaId);
        try {
            if (onQuitarAsignado) {
                await onQuitarAsignado(tarea.id, subtareaId, usuarioId);
            } else {
                await apiFetch(`/api/tasks/tasks/${tarea.id}/subtareas/${subtareaId}/asignados/quitar/`, {
                    method: "POST",
                    body: JSON.stringify({ usuario: usuarioId }),
                });
            }
            setAsigMsg("Usuario quitado de la subtarea.");
            await onTareaMutated?.();
        } catch (e) {
            setAsigErr((e as Error).message);
        } finally {
            setProcesandoAsignacion(null);
        }
    };

    const handleInactivar = async (subtareaId: number) => {
        if (bloquearActivacionSubtareas) return;

        const ok = confirm("¿Inactivar subtarea? No contará en el progreso y se eliminarán sus dependencias. Se puede reactivar.");
        if (!ok) return;
        setAsigErr(null);
        setAsigMsg(null);
        setInactivandoId(subtareaId);
        try {
            if (onInactivarSubtarea) {
                await onInactivarSubtarea(tarea.id, subtareaId);
            } else {
                await apiFetch(`/api/tasks/tasks/${tarea.id}/subtareas/${subtareaId}/inactivar/`, { method: "POST" });
            }
            setAsigMsg(`Subtarea #${subtareaId} inactivada`);
            await onTareaMutated?.();
        } catch (e) {
            setAsigErr((e as Error).message);
        } finally {
            setInactivandoId(null);
        }
    };

    const handleReactivar = async (subtareaId: number) => {
        if (bloquearActivacionSubtareas) return;

        setAsigErr(null);
        setAsigMsg(null);
        setInactivandoId(subtareaId);
        try {
            if (onReactivarSubtarea) {
                await onReactivarSubtarea(tarea.id, subtareaId);
            } else {
                await apiFetch(`/api/tasks/tasks/${tarea.id}/subtareas/${subtareaId}/reactivar/`, { method: "POST" });
            }
            setAsigMsg(`Subtarea #${subtareaId} reactivada`);
            await onTareaMutated?.();
        } catch (e) {
            setAsigErr((e as Error).message);
        } finally {
            setInactivandoId(null);
        }
    };

    const handleReabrir = async (motivo: string) => {
        if (!reabrirTarget) return;
        setAsigErr(null);
        setAsigMsg(null);
        if (onReabrirSubtarea) {
            await onReabrirSubtarea(tarea.id, reabrirTarget.id, motivo);
        } else {
            await apiReabrirSubtarea(tarea.id, reabrirTarget.id, motivo);
        }
        setAsigMsg(`Subtarea #${reabrirTarget.id} reabierta`);
        await onTareaMutated?.();
    };

    const handleCrearOtorgamiento = async (
        motivo: string,
        destinatario: number | null
    ) => {
        if (!otorgarTarget) return;
        setAsigErr(null);
        setAsigMsg(null);
        try {
            if (onCrearOtorgamiento) {
                await onCrearOtorgamiento(tarea.id, otorgarTarget.id, {
                    motivo,
                    destinatario,
                });
            } else {
                await apiCrearOtorgamiento(tarea.id, otorgarTarget.id, {
                    motivo,
                    destinatario,
                });
            }
            setAsigMsg("Solicitud de otorgamiento enviada.");
            await onTareaMutated?.();
        } catch (e) {
            setAsigErr((e as Error).message);
            throw e;
        }
    };

    const handleAceptarOtorgamiento = async (
        solicitud: SolicitudOtorgamiento,
        motivo: string,
        usuarioId?: number
    ) => {
        setAsigErr(null);
        setAsigMsg(null);
        setProcesandoOtorgamiento(solicitud.id);
        try {
            if (onAceptarOtorgamiento) {
                await onAceptarOtorgamiento(tarea.id, solicitud.id, motivo, usuarioId);
            } else {
                await apiAceptarOtorgamiento(tarea.id, solicitud.id, motivo, usuarioId);
            }
            setAsigMsg("Otorgamiento aceptado.");
            await onTareaMutated?.();
        } catch (e) {
            setAsigErr((e as Error).message);
            throw e;
        } finally {
            setProcesandoOtorgamiento(null);
        }
    };

    const handleRechazarOtorgamiento = async (
        solicitud: SolicitudOtorgamiento,
        motivo: string
    ) => {
        setAsigErr(null);
        setAsigMsg(null);
        setProcesandoOtorgamiento(solicitud.id);
        try {
            if (onRechazarOtorgamiento) {
                await onRechazarOtorgamiento(tarea.id, solicitud.id, motivo);
            } else {
                await apiRechazarOtorgamiento(tarea.id, solicitud.id, motivo);
            }
            setAsigMsg("Otorgamiento rechazado.");
            await onTareaMutated?.();
        } catch (e) {
            setAsigErr((e as Error).message);
            throw e;
        } finally {
            setProcesandoOtorgamiento(null);
        }
    };

    const handleRenombrar = async () => {
        if (!renombrarTarget) return;

        const nombre = nuevoNombre.trim();

        if (!nombre) {
            setAsigErr("El nombre de la subtarea no puede estar vacío.");
            return;
        }

        if (nombre === renombrarTarget.descripcion.trim()) {
            setRenombrarTarget(null);
            return;
        }

        setAsigErr(null);
        setAsigMsg(null);
        setRenombrando(true);

        try {
            await apiFetch(
                `/api/tasks/tasks/${tarea.id}/subtareas/${renombrarTarget.id}/renombrar/`,
                {
                    method: "POST",
                    body: JSON.stringify({
                        descripcion_subtarea: nombre,
                    }),
                }
            );

            setAsigMsg("Nombre de la subtarea actualizado correctamente.");
            setRenombrarTarget(null);
            setNuevoNombre("");

            await onTareaMutated?.();

        } catch (e) {
            setAsigErr((e as Error).message);
        } finally {
            setRenombrando(false);
        }
    };

    return (
        <div>
            <div className={styles.assignmentHeader}>
                <div>
                    <h3 className={styles.sectionTitle}>Asignaciones</h3>
                    <p className={styles.sectionHint}>Agrega o quita asignados, solicita otorgamientos, cambia la prioridad, renombra o reabre subtareas.</p>
                </div>
                <div className={styles.assignmentActions}>
                    <RefreshButton onClick={cargarMiembros} loading={miembrosLoading} variant="outline" title="Recargar equipo" />
                </div>
            </div>

            <div
                style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 8,
                    flexWrap: "wrap",
                    marginBottom: 12,
                }}
            >
                <span style={{ fontSize: 12, fontWeight: 700 }}>Prioridad de la solicitud:</span>
                <select
                    value={prioridadDraft}
                    onChange={(e) => setPrioridadDraft(e.target.value)}
                    className={styles.estadoSelect}
                    disabled={!puedeOperar || guardandoPrioridad}
                    aria-label="Prioridad de la solicitud"
                    style={{ minWidth: 160 }}
                >
                    <option value="">— Seleccionar —</option>
                    {prioridades
                        .filter((opcion) => opcion.activo)
                        .map((opcion) => (
                            <option key={opcion.codigo} value={opcion.codigo}>
                                {opcion.nombre}
                            </option>
                        ))}
                </select>
                <button
                    type="button"
                    onClick={() => void guardarPrioridad()}
                    disabled={!hayCambioPrioridad || guardandoPrioridad || !puedeOperar}
                    className={styles.saveButton}
                >
                    {guardandoPrioridad ? "Guardando…" : "Cambiar prioridad"}
                </button>
            </div>

            {miembrosError && <p className={styles.errorNotice}>{miembrosError}</p>}
            {asigErr && <p className={styles.errorNotice}>{asigErr}</p>}
            {asigMsg && <p className={styles.successNotice}>{asigMsg}</p>}

            {solicitudesOtorgamiento.length > 0 && (
                <div style={{ marginBottom: 18 }}>
                    <h4 style={{ margin: "0 0 8px", fontSize: 13 }}>Otorgamientos pendientes</h4>
                    <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                        {solicitudesOtorgamiento.map((solicitud) => (
                            <div
                                key={solicitud.id}
                                style={{
                                    border: "1px solid var(--color-border)",
                                    borderRadius: 8,
                                    padding: "10px 12px",
                                    display: "flex",
                                    justifyContent: "space-between",
                                    gap: 12,
                                    flexWrap: "wrap",
                                    alignItems: "center",
                                }}
                            >
                                <div style={{ minWidth: 220, flex: 1 }}>
                                    <div style={{ fontSize: 12, fontWeight: 700 }}>
                                        {solicitud.subtarea_codigo ? `${solicitud.subtarea_codigo} — ` : ""}
                                        {solicitud.subtarea_descripcion ?? `Subtarea #${solicitud.subtarea}`}
                                    </div>
                                    <div style={{ fontSize: 12, marginTop: 3 }}>
                                        <strong>Solicita:</strong>{" "}
                                        {solicitud.solicitante_nombre ?? `Usuario #${solicitud.solicitante}`}
                                        {" · "}
                                        <strong>Otorgar a:</strong>{" "}
                                        {solicitud.es_cualquiera
                                            ? "Cualquiera"
                                            : solicitud.destinatario_nombre ?? `Usuario #${solicitud.destinatario}`}
                                    </div>
                                    <div style={{ fontSize: 12, marginTop: 3, color: "var(--color-text-secondary)" }}>
                                        <strong>Motivo:</strong> {solicitud.motivo}
                                    </div>
                                </div>
                                {solicitud.puede_resolver && (
                                    <div style={{ display: "flex", gap: 6 }}>
                                        <button
                                            type="button"
                                            className={styles.saveButton}
                                            disabled={!puedeOperar || procesandoOtorgamiento === solicitud.id}
                                            onClick={() => setAceptarOtorgamientoTarget(solicitud)}
                                        >
                                            Aceptar
                                        </button>
                                        <button
                                            type="button"
                                            className={styles.btnSecondary}
                                            disabled={!puedeOperar || procesandoOtorgamiento === solicitud.id}
                                            onClick={() => setRechazarOtorgamientoTarget(solicitud)}
                                            style={{ padding: "6px 10px", fontSize: 12 }}
                                        >
                                            Rechazar
                                        </button>
                                    </div>
                                )}
                            </div>
                        ))}
                    </div>
                </div>
            )}

            {tarea.subtareas.length === 0 ? (
                <p className={styles.sinSubtareas}>Sin subtareas para asignar.</p>
            ) : (
                <div className={styles.subtareasContainer} style={{ maxHeight: 360 }}>
                    <table className={styles.subtareasTable}>
                        <thead>
                            <tr>
                                <th>Subtarea</th>
                                <th>Asignados actuales</th>
                                {puedeOperar && <th>Agregar asignado</th>}
                                <th>Acciones</th>
                            </tr>
                        </thead>
                        <tbody>
                            {tarea.subtareas.map((subtarea) => {
                                const inactiva = subtarea.activo === false;
                                const esSolucionada = subtarea.estado === "SOLUCIONADO";
                                const tieneOtorgamientoPendiente =
                                    (subtarea.solicitudes_otorgamiento?.length ?? 0) > 0;
                                const editableAsignados =
                                    puedeOperar &&
                                    !inactiva &&
                                    !esSolucionada &&
                                    (tarea.estado === "EN_DESARROLLO" || tarea.estado === "STAND_BY");
                                const disponiblesAgregar = opcionesAsignables.filter(
                                    (o) => !(subtarea.asignados ?? []).includes(o.id)
                                );
                                return (
                                    <tr key={subtarea.id} style={inactiva ? { opacity: 0.7, background: "var(--color-surface)" } : undefined}>
                                        <td data-label="Subtarea">
                                            <div className={styles.subtaskTitle}>
                                                {subtarea.codigo && <span className={styles.subtaskCode}>{subtarea.codigo}</span>}
                                                <span>{subtarea.descripcion}</span>
                                                {inactiva && <span className={styles.blockedBadge}>Inactiva</span>}
                                                {esSolucionada && <span className={styles.doneText}>Solucionada</span>}
                                                {tieneOtorgamientoPendiente && (
                                                    <span className={styles.blockedBadge}>Otorgamiento pendiente</span>
                                                )}
                                            </div>
                                            <div className={styles.subtaskMeta}>Peso {subtarea.peso} · Estado {subtarea.estado}</div>
                                        </td>
                                        <td data-label="Asignados actuales">
                                            <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                                                {(subtarea.asignados ?? []).map((usuarioId, idx) => (
                                                    <span
                                                        key={usuarioId}
                                                        style={{
                                                            display: "inline-flex",
                                                            alignItems: "center",
                                                            gap: 6,
                                                            padding: "3px 8px",
                                                            borderRadius: 999,
                                                            border: "1px solid var(--color-border)",
                                                            fontSize: 12,
                                                        }}
                                                    >
                                                        {subtarea.asignados_nombres?.[idx] ?? `Usuario #${usuarioId}`}
                                                        <button
                                                            type="button"
                                                            onClick={() => void handleQuitarAsignado(subtarea.id, usuarioId)}
                                                            disabled={
                                                                !editableAsignados ||
                                                                (subtarea.asignados ?? []).length <= 1 ||
                                                                procesandoAsignacion === subtarea.id
                                                            }
                                                            title={
                                                                (subtarea.asignados ?? []).length <= 1
                                                                    ? "La subtarea debe conservar al menos un asignado"
                                                                    : "Quitar asignado"
                                                            }
                                                            aria-label={`Quitar a ${subtarea.asignados_nombres?.[idx] ?? usuarioId}`}
                                                            style={{
                                                                border: "none",
                                                                background: "transparent",
                                                                color: "var(--color-danger)",
                                                                cursor: "pointer",
                                                                fontWeight: 700,
                                                                padding: 0,
                                                                lineHeight: 1,
                                                            }}
                                                        >
                                                            ×
                                                        </button>
                                                    </span>
                                                ))}
                                            </div>
                                        </td>
                                        {puedeOperar && <td data-label="Agregar asignado">
                                            {!editableAsignados ? (
                                                <span className={styles.mutedText}>
                                                    {inactiva ? "Reactivar para asignar" : esSolucionada ? "No reasignable" : "No editable"}
                                                </span>
                                            ) : disponiblesAgregar.length === 0 ? (
                                                <span className={styles.mutedText}>Todos asignados</span>
                                            ) : (
                                                <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                                                    <select
                                                        value={draftAgregar[subtarea.id] ?? ""}
                                                        onChange={(e) =>
                                                            setDraftAgregar((prev) => ({
                                                                ...prev,
                                                                [subtarea.id]: e.target.value ? Number(e.target.value) : "",
                                                            }))
                                                        }
                                                        className={styles.estadoSelect}
                                                        aria-label={`Agregar asignado a ${subtarea.descripcion}`}
                                                    >
                                                        <option value="">— seleccionar —</option>
                                                        {disponiblesAgregar.map((o) => (
                                                            <option key={o.id} value={o.id}>{o.nombre}</option>
                                                        ))}
                                                    </select>
                                                    <button
                                                        type="button"
                                                        onClick={() => void handleAgregarAsignado(subtarea.id)}
                                                        disabled={
                                                            typeof draftAgregar[subtarea.id] !== "number" ||
                                                            procesandoAsignacion === subtarea.id
                                                        }
                                                        className={styles.saveButton}
                                                    >
                                                        Agregar
                                                    </button>
                                                </div>
                                            )}
                                        </td>}
                                        <td data-label="Acciones">
                                            <div className={styles.assignmentRowActions}>
                                                {subtarea.puede_solicitar_otorgamiento && !inactiva && !esSolucionada && (
                                                    <button
                                                        type="button"
                                                        className={styles.saveButton}
                                                        onClick={() => {
                                                            setOtorgarTarget(subtarea);
                                                            setAsigErr(null);
                                                            setAsigMsg(null);
                                                        }}
                                                        style={{ padding: "6px 10px", fontSize: 12 }}
                                                    >
                                                        Otorgar
                                                    </button>
                                                )}
                                                {esSolucionada && !inactiva ? (
                                                    <IconButton
                                                        icon="power"
                                                        variant="success"
                                                        onClick={() => setReabrirTarget(subtarea)}
                                                        disabled={inactivandoId === subtarea.id || !puedeOperar || tarea.estado === "RECHAZADO" || tarea.estado === "CANCELADO" || tarea.estado === "EN_REVISION_FINAL" || tarea.estado === "SOLUCIONADO" || tarea.estado === "REAPERTURA_PENDIENTE"}
                                                        title="Reabrir subtarea solucionada"
                                                    />
                                                ) : !inactiva ? (
                                                    <IconButton
                                                        icon="ban"
                                                        variant="danger"
                                                        onClick={() => void handleInactivar(subtarea.id)}
                                                        disabled={inactivandoId === subtarea.id || !puedeOperar || bloquearActivacionSubtareas}
                                                        title={bloquearActivacionSubtareas ? "No se puede inactivar en el estado actual de la solicitud" : "Inactivar subtarea"}
                                                    />
                                                ) : (
                                                    <IconButton
                                                        icon="power"
                                                        variant="success"
                                                        onClick={() => void handleReactivar(subtarea.id)}
                                                        disabled={inactivandoId === subtarea.id || !puedeOperar || bloquearActivacionSubtareas}
                                                        title={bloquearActivacionSubtareas ? "No se puede reactivar en el estado actual de la solicitud" : "Reactivar subtarea"}
                                                    />
                                                )}
                                                <IconButton
                                                    icon="edit"
                                                    variant="primary"
                                                    title="Cambiar nombre de la subtarea"
                                                    disabled={!puedeOperar || inactiva || renombrando || subtarea.estado === "SOLUCIONADO" || tarea.estado === "EN_REVISION_FINAL"}
                                                    onClick={() => {
                                                        setNuevoNombre(subtarea.descripcion);
                                                        setRenombrarTarget(subtarea);
                                                        setAsigErr(null);
                                                        setAsigMsg(null);
                                                    }}
                                                />
                                            </div>
                                        </td>
                                    </tr>
                                );
                            })}
                        </tbody>
                    </table>
                </div>
            )}

            {reabrirTarget && (
                <ReabrirSubtareaDialog
                    subtarea={reabrirTarget}
                    onClose={() => setReabrirTarget(null)}
                    onConfirmar={handleReabrir}
                />
            )}

            {otorgarTarget && (
                <SolicitarOtorgamientoDialog
                    subtarea={otorgarTarget}
                    opciones={opcionesAsignables.filter(
                        (o) => !(otorgarTarget.asignados ?? []).includes(o.id)
                    )}
                    onClose={() => setOtorgarTarget(null)}
                    onConfirmar={handleCrearOtorgamiento}
                />
            )}

            {aceptarOtorgamientoTarget && (
                <AceptarOtorgamientoDialog
                    solicitud={aceptarOtorgamientoTarget}
                    opciones={opcionesAsignables.filter((o) => {
                        const sub = tarea.subtareas.find(
                            (s) => s.id === aceptarOtorgamientoTarget.subtarea
                        );
                        return !(sub?.asignados ?? []).includes(o.id);
                    })}
                    onClose={() => setAceptarOtorgamientoTarget(null)}
                    onConfirmar={(motivo, usuarioId) =>
                        handleAceptarOtorgamiento(aceptarOtorgamientoTarget, motivo, usuarioId)
                    }
                />
            )}

            {rechazarOtorgamientoTarget && (
                <RechazarOtorgamientoDialog
                    solicitud={rechazarOtorgamientoTarget}
                    onClose={() => setRechazarOtorgamientoTarget(null)}
                    onConfirmar={(motivo) =>
                        handleRechazarOtorgamiento(rechazarOtorgamientoTarget, motivo)
                    }
                />
            )}

            {renombrarTarget && (
                <div
                    style={{
                        position: "fixed",
                        inset: 0,
                        background: "rgba(0, 0, 0, 0.55)",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        zIndex: 10000,
                        padding: 20,
                    }}
                >
                    <div
                        style={{
                            width: "100%",
                            maxWidth: 460,
                            background: "var(--color-background)",
                            color: "var(--color-text)",
                            borderRadius: 12,
                            padding: 24,
                            boxShadow: "0 12px 40px rgba(0,0,0,0.25)",
                        }}
                    >
                        <h3 style={{ margin: "0 0 8px" }}>
                            Renombrar subtarea
                        </h3>

                        <label
                            style={{
                                display: "block",
                                fontSize: 13,
                                fontWeight: 600,
                                marginBottom: 8,
                            }}
                        >
                            Nombre de la subtarea
                        </label>

                        <input
                            type="text"
                            value={nuevoNombre}
                            onChange={(e) => setNuevoNombre(e.target.value)}
                            maxLength={255}
                            autoFocus
                            disabled={renombrando}
                            onKeyDown={(e) => {
                                if (e.key === "Enter") {
                                    void handleRenombrar();
                                }
                            }}
                            style={{
                                width: "100%",
                                boxSizing: "border-box",
                                padding: "11px 12px",
                                borderRadius: 8,
                                border: "1px solid var(--color-border)",
                                background: "var(--color-input, var(--color-surface))",
                                color: "var(--color-text)",
                                fontSize: 14,
                                outline: "none",
                            }}
                        />

                        <div style={{
                            display: "flex",
                            justifyContent: "flex-end",
                            gap: 10,
                            marginTop: 24,
                        }}>
                            <button
                                type="button"
                                className={styles.btnSecondary}
                                disabled={renombrando}
                                onClick={() => setRenombrarTarget(null)}
                                style={{ background: "var(--color-background)", border: "1px solid var(--color-border)", padding: "8px 14px", borderRadius: 8, cursor: "pointer", fontSize: 13 }}

                            >
                                Cancelar
                            </button>

                            <button
                                type="button"
                                className={styles.saveButton}
                                disabled={renombrando || !nuevoNombre.trim()}
                                onClick={() => void handleRenombrar()}
                                style={{
                                    background: renombrando || !nuevoNombre.trim() ? "var(--color-disabled)" : "var(--color-brand)",
                                    color: renombrando || !nuevoNombre.trim() ? "var(--color-text-secondary)" : "var(--color-on-accent)",
                                    border: "1px solid var(--color-brand)",
                                    padding: "8px 14px",
                                    borderRadius: "var(--radius-control)",
                                    cursor: renombrando || !nuevoNombre.trim() ? "not-allowed" : "pointer",
                                    fontSize: 13,
                                    fontWeight: 700,
                                }}
                            >
                                {renombrando ? "Guardando…" : "Guardar cambios"}
                            </button>
                        </div>
                    </div>
                </div>
            )}
        </div>
    );
}
