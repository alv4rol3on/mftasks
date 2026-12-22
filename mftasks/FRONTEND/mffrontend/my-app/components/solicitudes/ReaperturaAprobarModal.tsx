"use client";

import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "@/lib/api";
import {
  contarDiasLaborables,
  fechaAInput,
  fechaHoraEnHorario,
  horasValidasParaFecha,
  obtenerHorariosLaborales,
  sumarDiasLaborables,
  type HorarioLaboral,
} from "@/lib/horariosLaborales";
import type { EquipoInfo, Task } from "@/lib/types";
import Modal from "@/components/ui/Modal";
import MultiSelectCheckbox from "@/components/ui/MultiSelectCheckbox";

export type AprobarReaperturaPayload = {
  plazo_dias: number;
  fecha_entrega_aproximada: string;
  subtareas: { descripcion: string; asignados: number[]; peso: number }[];
  subtareas_reactivar: number[];
};

type Props = {
  tarea: Task;
  onClose: () => void;
  onSaved: (payload: AprobarReaperturaPayload) => Promise<void>;
};

type NuevaSubtarea = {
  key: string;
  descripcion: string;
  asignados: number[];
  peso: number;
};

let contador = 1;

const nuevaFila = (): NuevaSubtarea => ({
  key: `r${contador++}`,
  descripcion: "",
  asignados: [],
  peso: 1,
});

const inputStyle: React.CSSProperties = {
  border: "1px solid var(--color-border)",
  borderRadius: 8,
  padding: "8px 10px",
  fontSize: 13,
  background: "var(--color-background)",
  color: "var(--color-text)",
  fontFamily: "inherit",
};

export default function ReaperturaAprobarModal({
  tarea,
  onClose,
  onSaved,
}: Props) {
  const [miembros, setMiembros] = useState<{ id: number; nombre: string }[]>([]);
  const [horarios, setHorarios] = useState<HorarioLaboral[]>([]);
  const [cargandoHorarios, setCargandoHorarios] = useState(true);
  const [fechaEntregaDia, setFechaEntregaDia] = useState("");
  const [horaEntrega, setHoraEntrega] = useState("");
  const [reactivar, setReactivar] = useState<number[]>([]);
  const [nuevas, setNuevas] = useState<NuevaSubtarea[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  useEffect(() => {
    apiFetch<EquipoInfo>(`/api/usuarios/equipos/${tarea.equipo}/`)
      .then((equipo) => {
        const lista = (equipo.miembros ?? [])
          .filter((m) => !m.estado || m.estado === "ACTIVO")
          .map((m) => ({
            id: m.id_usuario ?? m.id_usuario ?? m.id,
            nombre: `${m.nombres} ${m.apellidos}`.trim(),
          }));
        if (equipo.lider && !lista.some((m) => m.id === equipo.lider!.id)) {
          lista.unshift({
            id: equipo.lider.id,
            nombre: `${equipo.lider.nombres} ${equipo.lider.apellidos}`.trim(),
          });
        }
        setMiembros(lista.filter((m) => m.id));
      })
      .catch(() => setMiembros([]));
  }, [tarea.equipo]);

  useEffect(() => {
    let vigente = true;

    obtenerHorariosLaborales()
      .then((data) => {
        if (!vigente) return;

        setHorarios(data);

        const hoy = fechaAInput(new Date());
        const inicial = sumarDiasLaborables(data, hoy, 3);

        setFechaEntregaDia(inicial);
        setHoraEntrega(
          horasValidasParaFecha(data, inicial, true)[0] ?? ""
        );
      })
      .catch((e: Error) => {
        if (vigente) {
          setError(`No se pudo cargar el horario laboral: ${e.message}`);
        }
      })
      .finally(() => {
        if (vigente) setCargandoHorarios(false);
      });

    return () => {
      vigente = false;
    };
  }, []);

  const anteriores = useMemo(
    () =>
      (tarea.subtareas ?? []).filter(
        (s) => s.estado === "SOLUCIONADO" || s.activo === false
      ),
    [tarea.subtareas]
  );

  const toggleReactivar = (id: number) => {
    setReactivar((prev) =>
      prev.includes(id) ? prev.filter((v) => v !== id) : [...prev, id]
    );
    setError(null);
  };

  const actualizarNueva = (
    index: number,
    campo: keyof NuevaSubtarea,
    valor: string | number | number[]
  ) => {
    setNuevas((prev) =>
      prev.map((fila, i) => (i === index ? { ...fila, [campo]: valor } : fila))
    );
    setError(null);
  };

  const hoyInput = useMemo(() => fechaAInput(new Date()), []);

  const fechaMinima = useMemo(
    () =>
      horarios.length > 0
        ? sumarDiasLaborables(horarios, hoyInput, 1)
        : "",
    [horarios, hoyInput]
  );

  const fechaMaxima = useMemo(
    () =>
      horarios.length > 0
        ? sumarDiasLaborables(horarios, hoyInput, 5)
        : "",
    [horarios, hoyInput]
  );

  const horasDisponibles = useMemo(
    () =>
      fechaEntregaDia
        ? horasValidasParaFecha(horarios, fechaEntregaDia, true)
        : [],
    [horarios, fechaEntregaDia]
  );

  const plazoCalculado = useMemo(
    () =>
      fechaEntregaDia
        ? contarDiasLaborables(horarios, hoyInput, fechaEntregaDia)
        : 0,
    [horarios, hoyInput, fechaEntregaDia]
  );

  const seleccionarFechaEntrega = (fecha: string) => {
    setFechaEntregaDia(fecha);

    const opciones = horasValidasParaFecha(horarios, fecha, true);

    setHoraEntrega(
      opciones.includes(horaEntrega) ? horaEntrega : opciones[0] ?? ""
    );
    setError(null);
  };

  const confirmar = async () => {
    if (cargandoHorarios) {
      setError("Espera a que se cargue el horario laboral.");
      return;
    }

    if (horarios.length === 0) {
      setError("No se pudo cargar el horario laboral configurado.");
      return;
    }

    if (!fechaEntregaDia || !horaEntrega) {
      setError("Selecciona la fecha y hora de entrega.");
      return;
    }

    if (fechaEntregaDia < fechaMinima || fechaEntregaDia > fechaMaxima) {
      setError(
        "Selecciona una fecha dentro de los próximos 5 días hábiles."
      );
      return;
    }

    if (!fechaHoraEnHorario(horarios, fechaEntregaDia, horaEntrega, true)) {
      setError(
        "La hora de entrega debe estar dentro del horario laboral del día seleccionado."
      );
      return;
    }

    const fechaEntrega = `${fechaEntregaDia}T${horaEntrega}`;
    const entrega = new Date(fechaEntrega);

    if (Number.isNaN(entrega.getTime()) || entrega <= new Date()) {
      setError("La fecha de entrega debe ser futura.");
      return;
    }

    const plazo = contarDiasLaborables(
      horarios,
      hoyInput,
      fechaEntregaDia
    );

    if (plazo < 1) {
      setError(
        "La fecha de entrega debe ser al menos 1 día hábil posterior."
      );
      return;
    }

    const validas = nuevas.filter(
      (fila) => fila.descripcion.trim() && fila.asignados.length > 0
    );

    if (reactivar.length === 0 && validas.length === 0) {
      setError("Selecciona una subtarea anterior o agrega una nueva.");
      return;
    }

    setError(null);
    setEnviando(true);
    try {
      await onSaved({
        plazo_dias: plazo,
        fecha_entrega_aproximada: fechaEntrega,
        subtareas: validas.map((fila) => ({
          descripcion: fila.descripcion.trim(),
          asignados: fila.asignados,
          peso: Math.max(1, Number(fila.peso) || 1),
        })),
        subtareas_reactivar: reactivar,
      });
      onClose();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setEnviando(false);
    }
  };

  return (
    <Modal
      title="Aprobar reapertura"
      onClose={enviando ? () => { } : onClose}
      maxWidth={680}
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            disabled={enviando}
            style={{
              background: "var(--color-background)",
              color: "var(--color-text)",
              border: "1px solid var(--color-border)",
              borderRadius: 8,
              padding: "8px 14px",
              cursor: enviando ? "not-allowed" : "pointer",
              fontSize: 13,
            }}
          >
            Cancelar
          </button>
          <button
            type="button"
            onClick={() => void confirmar()}
            disabled={enviando}
            style={{
              background: "var(--color-brand)",
              color: "var(--color-on-accent)",
              border: "none",
              borderRadius: 8,
              padding: "8px 14px",
              cursor: enviando ? "not-allowed" : "pointer",
              fontSize: 13,
              fontWeight: 700,
            }}
          >
            {enviando ? "Aprobando…" : "Aprobar reapertura"}
          </button>
        </>
      }
    >
      <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
        <div
          style={{
            background: "var(--color-surface)",
            border: "1px solid var(--color-border)",
            borderRadius: 10,
            padding: "12px 14px",
            fontSize: 13,
          }}
        >
          <strong>Motivo del solicitante:</strong>
          <p style={{ margin: "6px 0 0", whiteSpace: "pre-wrap" }}>
            {tarea.motivo_reapertura || "Sin motivo registrado."}
          </p>
        </div>

        <label style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <span style={{ fontSize: 13, fontWeight: 600 }}>
            Fecha de entrega aproximada *
          </span>

          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <input
              type="date"
              value={fechaEntregaDia}
              min={fechaMinima || undefined}
              max={fechaMaxima || undefined}
              onChange={(e) => seleccionarFechaEntrega(e.target.value)}
              disabled={enviando || cargandoHorarios}
              style={{ ...inputStyle, maxWidth: 180 }}
            />

            <select
              value={horaEntrega}
              onChange={(e) => {
                setHoraEntrega(e.target.value);
                setError(null);
              }}
              disabled={
                enviando ||
                cargandoHorarios ||
                !fechaEntregaDia ||
                horasDisponibles.length === 0
              }
              aria-label="Hora de entrega"
              style={{ ...inputStyle, maxWidth: 120 }}
            >
              <option value="">Hora</option>
              {horasDisponibles.map((hora) => (
                <option key={hora} value={hora}>
                  {hora}
                </option>
              ))}
            </select>
          </div>

          <span
            style={{
              fontSize: 11,
              color: "var(--color-text-secondary)",
            }}
          >
            {cargandoHorarios
              ? "Cargando horario laboral…"
              : `Dentro del horario laboral configurado. Plazo: ${plazoCalculado} día(s) hábil(es).`}
          </span>

          {fechaEntregaDia &&
            !cargandoHorarios &&
            horasDisponibles.length === 0 && (
              <span style={{ fontSize: 11, color: "var(--color-danger)" }}>
                El día seleccionado no es laborable.
              </span>
            )}
        </label>

        <section>
          <h4 style={{ margin: "0 0 8px", fontSize: 13 }}>
            Reactivar subtareas anteriores
          </h4>
          {anteriores.length === 0 ? (
            <p style={{ margin: 0, fontSize: 12, color: "var(--color-text-secondary)" }}>
              No hay subtareas anteriores disponibles para reactivar.
            </p>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              {anteriores.map((subtarea) => (
                <label
                  key={subtarea.id}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 8,
                    fontSize: 13,
                    border: "1px solid var(--color-border)",
                    borderRadius: 8,
                    padding: "8px 10px",
                  }}
                >
                  <input
                    type="checkbox"
                    checked={reactivar.includes(subtarea.id)}
                    onChange={() => toggleReactivar(subtarea.id)}
                    disabled={enviando}
                  />
                  <span style={{ flex: 1 }}>
                    {subtarea.descripcion}
                    <span
                      style={{
                        display: "block",
                        fontSize: 11,
                        color: "var(--color-text-secondary)",
                      }}
                    >
                      {(subtarea.asignados_nombres ?? []).join(", ") || "Sin asignar"} · {subtarea.estado}
                    </span>
                  </span>
                </label>
              ))}
            </div>
          )}
        </section>

        <section>
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              gap: 8,
              marginBottom: 8,
            }}
          >
            <h4 style={{ margin: 0, fontSize: 13 }}>Agregar subtareas nuevas</h4>
            <button
              type="button"
              onClick={() => setNuevas((prev) => [...prev, nuevaFila()])}
              disabled={enviando}
              style={{
                border: "1px solid var(--color-border)",
                background: "var(--color-background)",
                color: "var(--color-text)",
                borderRadius: 8,
                padding: "6px 10px",
                fontSize: 12,
                cursor: enviando ? "not-allowed" : "pointer",
              }}
            >
              + Agregar subtarea
            </button>
          </div>

          {nuevas.length === 0 ? (
            <p style={{ margin: 0, fontSize: 12, color: "var(--color-text-secondary)" }}>
              Puedes aprobar reactivando subtareas anteriores o creando nuevas.
            </p>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {nuevas.map((fila, index) => (
                <div
                  key={fila.key}
                  style={{
                    display: "grid",
                    gridTemplateColumns: "1fr 170px 80px 32px",
                    gap: 6,
                    alignItems: "center",
                  }}
                >
                  <input
                    type="text"
                    placeholder="Descripción"
                    value={fila.descripcion}
                    onChange={(e) =>
                      actualizarNueva(index, "descripcion", e.target.value)
                    }
                    disabled={enviando}
                    style={inputStyle}
                  />
                  <MultiSelectCheckbox
                    options={miembros.map((m) => ({
                      value: String(m.id),
                      label: m.nombre,
                    }))}
                    value={fila.asignados.map(String)}
                    onChange={(ids) =>
                      actualizarNueva(index, "asignados", ids.map(Number))
                    }
                    emptyLabel="Asignar a…"
                    allLabel="Todos asignados"
                    itemPluralLabel="asignados"
                    buttonStyle={{ ...inputStyle, minWidth: 0, width: "100%" }}
                  />
                  <input
                    type="number"
                    min={1}
                    value={fila.peso}
                    onChange={(e) =>
                      actualizarNueva(index, "peso", Number(e.target.value))
                    }
                    disabled={enviando}
                    style={inputStyle}
                    aria-label="Peso"
                  />
                  <button
                    type="button"
                    onClick={() =>
                      setNuevas((prev) => prev.filter((_, i) => i !== index))
                    }
                    disabled={enviando}
                    style={{
                      border: "none",
                      background: "transparent",
                      color: "var(--color-danger)",
                      cursor: enviando ? "not-allowed" : "pointer",
                      fontSize: 16,
                    }}
                    aria-label="Quitar subtarea"
                  >
                    ✕
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>

        {error && (
          <p role="alert" style={{ margin: 0, color: "var(--color-danger)", fontSize: 12 }}>
            {error}
          </p>
        )}
      </div>
    </Modal>
  );
}
