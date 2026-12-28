"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { apiFetch } from "@/lib/api";
import {
  fechaAInput,
  normalizarTramos,
  obtenerDiasCalendario,
  obtenerFeriados,
  obtenerTiposDia,
  type DiaCalendario,
  type Feriado,
  type TipoDia,
  type TramoLaboral,
} from "@/lib/calendarioLaboral";
import { invalidarHorarioLaboral } from "@/lib/horarioLaboral";
import Modal from "@/components/ui/Modal";
import IconButton from "@/components/ui/IconButton";

import styles from "./AdminSections.module.css";

type Props = {
  setMsg: (msg: string | null) => void;
};

type TipoForm = {
  id?: number;
  nombre: string;
  color: string;
  orden: number;
  activo: boolean;
  tramos: TramoLaboral[];
};

type DiaEdicion = {
  fecha: string;
  diaNumero: number;
  registro: DiaCalendario | null;
  feriado: Feriado | null;
};

type GeneralForm = {
  tipoDiaId: string;
  modo: "rango" | "especifico";
  fechaInicio: string;
  fechaFin: string;
  diasSemana: number[];
  fechaEspecifica: string;
};

type FeriadoForm = {
  id?: number;
  nombre: string;
  fecha: string;
};

const DIAS_CALENDARIO = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"];
const MESES = [
  "enero",
  "febrero",
  "marzo",
  "abril",
  "mayo",
  "junio",
  "julio",
  "agosto",
  "septiembre",
  "octubre",
  "noviembre",
  "diciembre",
];

const pad = (n: number) => String(n).padStart(2, "0");
const primerDiaMes = (anio: number, mes: number) => `${anio}-${pad(mes)}-01`;
const ultimoDiaMes = (anio: number, mes: number) =>
  `${anio}-${pad(mes)}-${pad(new Date(anio, mes, 0).getDate())}`;

const tipoFormVacio = (orden: number): TipoForm => ({
  nombre: "",
  color: "#2563eb",
  orden,
  activo: true,
  tramos: [{ hora_inicio: "", hora_fin: "" }],
});

const feriadoFormVacio = (): FeriadoForm => ({
  nombre: "",
  fecha: "",
});

const textoPlazos = (tramos: TramoLaboral[] | undefined): string => {
  const lista = normalizarTramos(tramos ?? []);
  if (lista.length === 0) return "No laborable";
  return lista
    .map((t) => `${t.hora_inicio} - ${t.hora_fin}`)
    .join(", ");
};

const extraerMensaje = (e: unknown): string => {
  if (e instanceof Error) return e.message;
  return String(e);
};

export default function HorariosSection({ setMsg }: Props) {
  const hoy = useMemo(() => new Date(), []);
  const [anio, setAnio] = useState(hoy.getFullYear());
  const [mes, setMes] = useState(hoy.getMonth() + 1);

  const [tipos, setTipos] = useState<TipoDia[]>([]);
  const [cargandoTipos, setCargandoTipos] = useState(true);
  const [dias, setDias] = useState<Record<string, DiaCalendario>>({});
  const [cargandoDias, setCargandoDias] = useState(true);
  const [feriados, setFeriados] = useState<Feriado[]>([]);
  const [cargandoFeriados, setCargandoFeriados] = useState(true);
  const [guardando, setGuardando] = useState(false);

  const [tipoForm, setTipoForm] = useState<TipoForm | null>(null);
  const [diaEdicion, setDiaEdicion] = useState<DiaEdicion | null>(null);
  const [tipoSeleccionado, setTipoSeleccionado] = useState("");

  const [generalForm, setGeneralForm] = useState<GeneralForm>(() => ({
    tipoDiaId: "",
    modo: "rango",
    fechaInicio: primerDiaMes(hoy.getFullYear(), hoy.getMonth() + 1),
    fechaFin: ultimoDiaMes(hoy.getFullYear(), hoy.getMonth() + 1),
    diasSemana: [0, 1, 2, 3, 4],
    fechaEspecifica: fechaAInput(hoy),
  }));
  const [aplicandoGeneral, setAplicandoGeneral] = useState(false);

  const [feriadoForm, setFeriadoForm] = useState<FeriadoForm>(feriadoFormVacio());
  const [guardandoFeriado, setGuardandoFeriado] = useState(false);

  const cargarTipos = useCallback(async () => {
    setCargandoTipos(true);
    try {
      setTipos(await obtenerTiposDia());
    } catch (e) {
      setMsg(`Error al cargar tipos de día: ${extraerMensaje(e)}`);
    } finally {
      setCargandoTipos(false);
    }
  }, [setMsg]);

  const cargarFeriados = useCallback(async () => {
    setCargandoFeriados(true);
    try {
      setFeriados(await obtenerFeriados());
    } catch (e) {
      setMsg(`Error al cargar feriados: ${extraerMensaje(e)}`);
    } finally {
      setCargandoFeriados(false);
    }
  }, [setMsg]);

  const cargarMes = useCallback(
    async (anioConsulta: number, mesConsulta: number) => {
      setCargandoDias(true);
      try {
        const lista = await obtenerDiasCalendario(
          primerDiaMes(anioConsulta, mesConsulta),
          ultimoDiaMes(anioConsulta, mesConsulta)
        );
        const mapa: Record<string, DiaCalendario> = {};
        for (const dia of lista) mapa[dia.fecha] = dia;
        setDias(mapa);
      } catch (e) {
        setMsg(`Error al cargar calendario: ${extraerMensaje(e)}`);
      } finally {
        setCargandoDias(false);
      }
    },
    [setMsg]
  );

  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    void cargarTipos();
    void cargarFeriados();
  }, [cargarTipos, cargarFeriados]);

  useEffect(() => {
    void cargarMes(anio, mes);
  }, [anio, mes, cargarMes]);
  /* eslint-enable react-hooks/set-state-in-effect */

  const diasDelMes = useMemo(() => {
    const total = new Date(anio, mes, 0).getDate();
    const primerDia = new Date(anio, mes - 1, 1).getDay();
    const offset = (primerDia + 6) % 7;
    const celdas: ({ diaNumero: number; fecha: string } | null)[] = [];
    for (let i = 0; i < offset; i++) celdas.push(null);
    for (let d = 1; d <= total; d++) {
      celdas.push({
        diaNumero: d,
        fecha: `${anio}-${pad(mes)}-${pad(d)}`,
      });
    }
    return celdas;
  }, [anio, mes]);

  const feriadoDeFecha = useCallback(
    (fecha: string): Feriado | null =>
      feriados.find((f) => f.fecha === fecha) ?? null,
    [feriados]
  );

  const sinConfigurar = useMemo(
    () =>
      diasDelMes.filter(
        (celda) => celda && !dias[celda.fecha] && !feriadoDeFecha(celda.fecha)
      ).length,
    [diasDelMes, dias, feriadoDeFecha]
  );

  const hoyInput = useMemo(() => fechaAInput(new Date()), []);

  const cambiarMes = (delta: number) => {
    const nueva = new Date(anio, mes - 1 + delta, 1);
    setAnio(nueva.getFullYear());
    setMes(nueva.getMonth() + 1);
  };

  const irHoy = () => {
    const actual = new Date();
    setAnio(actual.getFullYear());
    setMes(actual.getMonth() + 1);
  };

  const alternarDiaSemana = (dia: number) => {
    setGeneralForm((prev) => ({
      ...prev,
      diasSemana: prev.diasSemana.includes(dia)
        ? prev.diasSemana.filter((d) => d !== dia)
        : [...prev.diasSemana, dia].sort((a, b) => a - b),
    }));
  };

  const aplicarConfiguracionGeneral = async () => {
    if (!generalForm.tipoDiaId) {
      setMsg("Error: selecciona un tipo de día.");
      return;
    }

    if (generalForm.modo === "especifico") {
      if (!generalForm.fechaEspecifica) {
        setMsg("Error: selecciona la fecha específica.");
        return;
      }
    } else {
      if (!generalForm.fechaInicio || !generalForm.fechaFin) {
        setMsg("Error: completa la fecha de inicio y fin.");
        return;
      }
      if (generalForm.fechaFin < generalForm.fechaInicio) {
        setMsg("Error: la fecha de fin no puede ser anterior a la fecha de inicio.");
        return;
      }
      if (generalForm.diasSemana.length === 0) {
        setMsg("Error: selecciona al menos un día de la semana.");
        return;
      }
    }

    setAplicandoGeneral(true);
    try {
      const payload =
        generalForm.modo === "especifico"
          ? {
              tipo_dia: Number(generalForm.tipoDiaId),
              fecha_especifica: generalForm.fechaEspecifica,
            }
          : {
              tipo_dia: Number(generalForm.tipoDiaId),
              fecha_inicio: generalForm.fechaInicio,
              fecha_fin: generalForm.fechaFin,
              dias_semana: generalForm.diasSemana,
            };

      const res = await apiFetch<{
        creados: number;
        actualizados: number;
        omitidos_feriados: number;
        tareas_recalculadas: number;
      }>("/api/tasks/calendario-dias/aplicar-masivo/", {
        method: "POST",
        body: JSON.stringify(payload),
      });

      invalidarHorarioLaboral();
      await cargarMes(anio, mes);
      setMsg(
        `Configuración aplicada: ${res.creados} día(s) creado(s), ` +
          `${res.actualizados} actualizado(s), ` +
          `${res.omitidos_feriados} feriado(s) omitido(s), ` +
          `${res.tareas_recalculadas} solicitud(es) recalculada(s)`
      );
    } catch (e) {
      setMsg(`Error al aplicar configuración general: ${extraerMensaje(e)}`);
    } finally {
      setAplicandoGeneral(false);
    }
  };

  const guardarFeriado = async () => {
    const nombre = feriadoForm.nombre.trim();
    const fecha = feriadoForm.fecha;

    if (!nombre) {
      setMsg("Error: el nombre del feriado es obligatorio.");
      return;
    }
    if (!fecha) {
      setMsg("Error: la fecha del feriado es obligatoria.");
      return;
    }

    setGuardandoFeriado(true);
    try {
      const payload = { nombre, fecha };
      if (feriadoForm.id) {
        await apiFetch(`/api/tasks/feriados/${feriadoForm.id}/`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
        setMsg("Feriado actualizado");
      } else {
        await apiFetch("/api/tasks/feriados/", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        setMsg("Feriado creado");
      }
      setFeriadoForm(feriadoFormVacio());
      invalidarHorarioLaboral();
      await Promise.all([cargarFeriados(), cargarMes(anio, mes)]);
    } catch (e) {
      setMsg(`Error al guardar feriado: ${extraerMensaje(e)}`);
    } finally {
      setGuardandoFeriado(false);
    }
  };

  const editarFeriado = (feriado: Feriado) => {
    setFeriadoForm({
      id: feriado.id,
      nombre: feriado.nombre,
      fecha: feriado.fecha,
    });
  };

  const eliminarFeriado = async (feriado: Feriado): Promise<boolean> => {
    if (!feriado.id) return false;
    if (!window.confirm(`¿Eliminar el feriado "${feriado.nombre}"?`)) return false;

    setGuardandoFeriado(true);
    try {
      await apiFetch(`/api/tasks/feriados/${feriado.id}/`, { method: "DELETE" });
      setMsg("Feriado eliminado");
      if (feriadoForm.id === feriado.id) {
        setFeriadoForm(feriadoFormVacio());
      }
      invalidarHorarioLaboral();
      await Promise.all([cargarFeriados(), cargarMes(anio, mes)]);
      return true;
    } catch (e) {
      setMsg(`Error al eliminar feriado: ${extraerMensaje(e)}`);
      return false;
    } finally {
      setGuardandoFeriado(false);
    }
  };

  const abrirNuevoTipo = () => {
    setTipoForm(tipoFormVacio(tipos.length));
  };

  const abrirEditarTipo = (tipo: TipoDia) => {
    setTipoForm({
      id: tipo.id,
      nombre: tipo.nombre,
      color: tipo.color || "#64748b",
      orden: tipo.orden ?? 0,
      activo: tipo.activo ?? true,
      tramos: normalizarTramos(tipo.tramos).map((t) => ({ ...t })),
    });
  };

  const actualizarTramo = (
    index: number,
    campo: keyof TramoLaboral,
    valor: string
  ) => {
    setTipoForm((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        tramos: prev.tramos.map((tramo, i) =>
          i === index ? { ...tramo, [campo]: valor } : tramo
        ),
      };
    });
  };

  const agregarTramo = () => {
    setTipoForm((prev) =>
      prev
        ? {
            ...prev,
            tramos: [...prev.tramos, { hora_inicio: "", hora_fin: "" }],
          }
        : prev
    );
  };

  const quitarTramo = (index: number) => {
    setTipoForm((prev) =>
      prev
        ? {
            ...prev,
            tramos: prev.tramos.filter((_, i) => i !== index),
          }
        : prev
    );
  };

  const validarTipoForm = (form: TipoForm): string | null => {
    if (!form.nombre.trim()) return "El nombre del tipo de día es obligatorio.";
    const tramos = form.tramos
      .map((t) => ({
        hora_inicio: (t.hora_inicio || "").slice(0, 5),
        hora_fin: (t.hora_fin || "").slice(0, 5),
      }))
      .filter((t) => t.hora_inicio || t.hora_fin);

    const ordenados = [...tramos].sort((a, b) =>
      a.hora_inicio.localeCompare(b.hora_inicio)
    );
    for (let i = 0; i < ordenados.length; i++) {
      const t = ordenados[i];
      if (!t.hora_inicio || !t.hora_fin) {
        return "Completa la hora de inicio y fin de cada tramo.";
      }
      if (t.hora_inicio >= t.hora_fin) {
        return "La hora de fin debe ser posterior a la hora de inicio.";
      }
      if (i > 0 && t.hora_inicio < ordenados[i - 1].hora_fin) {
        return "Los tramos horarios no pueden solaparse.";
      }
    }
    return null;
  };

  const guardarTipo = async () => {
    if (!tipoForm) return;
    const error = validarTipoForm(tipoForm);
    if (error) {
      setMsg(`Error: ${error}`);
      return;
    }

    setGuardando(true);
    try {
      const tramos = tipoForm.tramos
        .map((t, index) => ({
          hora_inicio: t.hora_inicio.slice(0, 5),
          hora_fin: t.hora_fin.slice(0, 5),
          orden: index,
        }))
        .filter((t) => t.hora_inicio && t.hora_fin);

      const payload = {
        nombre: tipoForm.nombre.trim(),
        color: tipoForm.color,
        orden: Number(tipoForm.orden) || 0,
        activo: tipoForm.activo,
        tramos,
      };

      if (tipoForm.id) {
        await apiFetch(`/api/tasks/tipos-dia/${tipoForm.id}/`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
        setMsg("Tipo de día actualizado");
      } else {
        await apiFetch("/api/tasks/tipos-dia/", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        setMsg("Tipo de día creado");
      }

      setTipoForm(null);
      invalidarHorarioLaboral();
      await Promise.all([cargarTipos(), cargarMes(anio, mes)]);
    } catch (e) {
      setMsg(`Error al guardar tipo de día: ${extraerMensaje(e)}`);
    } finally {
      setGuardando(false);
    }
  };

  const eliminarTipo = async (tipo: TipoDia) => {
    if (!tipo.id) return;
    if (!window.confirm(`¿Eliminar el tipo de día "${tipo.nombre}"?`)) return;

    setGuardando(true);
    try {
      await apiFetch(`/api/tasks/tipos-dia/${tipo.id}/`, { method: "DELETE" });
      setMsg("Tipo de día eliminado");
      invalidarHorarioLaboral();
      await Promise.all([cargarTipos(), cargarMes(anio, mes)]);
    } catch (e) {
      setMsg(`Error al eliminar tipo de día: ${extraerMensaje(e)}`);
    } finally {
      setGuardando(false);
    }
  };

  const abrirDia = (fecha: string, diaNumero: number) => {
    const registro = dias[fecha] ?? null;
    setDiaEdicion({
      fecha,
      diaNumero,
      registro,
      feriado: feriadoDeFecha(fecha),
    });
    setTipoSeleccionado(registro ? String(registro.tipo_dia) : "");
  };

  const guardarDia = async () => {
    if (!diaEdicion) return;
    if (diaEdicion.feriado) {
      setMsg("Error: esta fecha está marcada como feriado. Elimina el feriado para asignar un tipo.");
      return;
    }
    const registro = diaEdicion.registro;

    setGuardando(true);
    try {
      if (!tipoSeleccionado) {
        if (registro) {
          await apiFetch(`/api/tasks/calendario-dias/${registro.id}/`, {
            method: "DELETE",
          });
          setMsg("Día marcado como no configurado");
        }
      } else if (registro) {
        await apiFetch(`/api/tasks/calendario-dias/${registro.id}/`, {
          method: "PATCH",
          body: JSON.stringify({ tipo_dia: Number(tipoSeleccionado) }),
        });
        setMsg("Tipo de día asignado");
      } else {
        await apiFetch("/api/tasks/calendario-dias/", {
          method: "POST",
          body: JSON.stringify({
            fecha: diaEdicion.fecha,
            tipo_dia: Number(tipoSeleccionado),
          }),
        });
        setMsg("Tipo de día asignado");
      }

      setDiaEdicion(null);
      invalidarHorarioLaboral();
      await cargarMes(anio, mes);
    } catch (e) {
      setMsg(`Error al guardar el día: ${extraerMensaje(e)}`);
    } finally {
      setGuardando(false);
    }
  };

  const etiquetaMes = `${MESES[mes - 1]} ${anio}`;

  return (
    <div className={styles.settingsGrid}>
      <div className={`${styles.card} ${styles.settingsCard} ${styles.settingsCardWide}`}>
        <div className={styles.settingsHeader}>
          <div>
            <h3 className={styles.settingsTitle}>Tipos de día</h3>
            <p className={styles.settingsDescription}>
              Define manualmente los tipos de día y sus tramos horarios. Un tipo
              sin tramos se considera no laborable.
            </p>
          </div>
          <button
            type="button"
            className={styles.btnPrimary}
            onClick={abrirNuevoTipo}
            disabled={cargandoTipos || guardando}
          >
            + Nuevo tipo de día
          </button>
        </div>

        {cargandoTipos ? (
          <p className={styles.settingsLoading}>Cargando tipos de día...</p>
        ) : tipos.length === 0 ? (
          <div className={styles.settingsNote}>
            Aún no hay tipos de día configurados. Crea el primero para poder
            asignarlo en el calendario mensual.
          </div>
        ) : (
          <div className={styles.tiposDiaLista}>
            {tipos.map((tipo) => (
              <div key={tipo.id} className={styles.tipoDiaItem}>
                <span
                  className={styles.tipoDiaColor}
                  style={{ background: tipo.color || "#64748b" }}
                />
                <div className={styles.tipoDiaInfo}>
                  <strong>{tipo.nombre}</strong>
                  <span>{textoPlazos(tipo.tramos)}</span>
                </div>
                <span
                  className={`${styles.tipoDiaEstado} ${
                    tipo.tramos.length > 0
                      ? styles.tipoDiaLaborable
                      : styles.tipoDiaNoLaborable
                  }`}
                >
                  {tipo.tramos.length > 0 ? "Laborable" : "No laborable"}
                </span>
                <div className={styles.tipoDiaAcciones}>
                  <IconButton
                    icon="edit"
                    variant="primary"
                    title="Editar tipo de día"
                    onClick={() => abrirEditarTipo(tipo)}
                    disabled={guardando}
                  />
                  <IconButton
                    icon="trash"
                    variant="danger"
                    title="Eliminar tipo de día"
                    onClick={() => void eliminarTipo(tipo)}
                    disabled={guardando}
                  />
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className={`${styles.card} ${styles.settingsCard}`}>
        <div className={styles.settingsHeader}>
          <div>
            <h3 className={styles.settingsTitle}>Configuración general</h3>
            <p className={styles.settingsDescription}>
              Aplica un tipo de día a un rango de días de semana o a una fecha
              específica. Sobrescribe los tipos ya asignados y respeta feriados.
            </p>
          </div>
        </div>

        <div className={styles.settingsForm}>
          <label className={styles.field}>
            <span>Tipo de día a aplicar</span>
            <select
              value={generalForm.tipoDiaId}
              onChange={(e) =>
                setGeneralForm({ ...generalForm, tipoDiaId: e.target.value })
              }
              className={styles.input}
              disabled={aplicandoGeneral}
            >
              <option value="">— Seleccionar tipo —</option>
              {tipos.map((tipo) => (
                <option key={tipo.id} value={String(tipo.id)}>
                  {tipo.nombre} — {textoPlazos(tipo.tramos)}
                </option>
              ))}
            </select>
          </label>

          <div className={styles.opcionesSegmentadas}>
            <button
              type="button"
              className={`${styles.opcionSegmentada} ${
                generalForm.modo === "rango" ? styles.opcionSegmentadaActiva : ""
              }`}
              onClick={() =>
                setGeneralForm({ ...generalForm, modo: "rango" })
              }
              disabled={aplicandoGeneral}
            >
              Rango de fechas y días
            </button>
            <button
              type="button"
              className={`${styles.opcionSegmentada} ${
                generalForm.modo === "especifico"
                  ? styles.opcionSegmentadaActiva
                  : ""
              }`}
              onClick={() =>
                setGeneralForm({ ...generalForm, modo: "especifico" })
              }
              disabled={aplicandoGeneral}
            >
              Un día específico
            </button>
          </div>

          {generalForm.modo === "especifico" ? (
            <label className={styles.field}>
              <span>Fecha específica</span>
              <input
                type="date"
                value={generalForm.fechaEspecifica}
                onChange={(e) =>
                  setGeneralForm({
                    ...generalForm,
                    fechaEspecifica: e.target.value,
                  })
                }
                className={styles.input}
                disabled={aplicandoGeneral}
              />
            </label>
          ) : (
            <>
              <div className={styles.formRowDos}>
                <label className={styles.field}>
                  <span>Fecha de inicio</span>
                  <input
                    type="date"
                    value={generalForm.fechaInicio}
                    onChange={(e) =>
                      setGeneralForm({
                        ...generalForm,
                        fechaInicio: e.target.value,
                      })
                    }
                    className={styles.input}
                    disabled={aplicandoGeneral}
                  />
                </label>
                <label className={styles.field}>
                  <span>Fecha de fin</span>
                  <input
                    type="date"
                    value={generalForm.fechaFin}
                    min={generalForm.fechaInicio || undefined}
                    onChange={(e) =>
                      setGeneralForm({
                        ...generalForm,
                        fechaFin: e.target.value,
                      })
                    }
                    className={styles.input}
                    disabled={aplicandoGeneral}
                  />
                </label>
              </div>

              <div>
                <div className={styles.tramosHeader}>
                  <span>Días de la semana</span>
                  <div className={styles.diasRapidos}>
                    <button
                      type="button"
                      className={styles.linkBtn}
                      onClick={() =>
                        setGeneralForm({
                          ...generalForm,
                          diasSemana: [0, 1, 2, 3, 4],
                        })
                      }
                      disabled={aplicandoGeneral}
                    >
                      Lun–Vie
                    </button>
                    <button
                      type="button"
                      className={styles.linkBtn}
                      onClick={() =>
                        setGeneralForm({
                          ...generalForm,
                          diasSemana: [0, 1, 2, 3, 4, 5, 6],
                        })
                      }
                      disabled={aplicandoGeneral}
                    >
                      Todos
                    </button>
                    <button
                      type="button"
                      className={styles.linkBtn}
                      onClick={() =>
                        setGeneralForm({ ...generalForm, diasSemana: [] })
                      }
                      disabled={aplicandoGeneral}
                    >
                      Limpiar
                    </button>
                  </div>
                </div>
                <div className={styles.diasSemanaGrid}>
                  {DIAS_CALENDARIO.map((dia, index) => (
                    <label key={dia} className={styles.diaSemanaCheck}>
                      <input
                        type="checkbox"
                        checked={generalForm.diasSemana.includes(index)}
                        onChange={() => alternarDiaSemana(index)}
                        disabled={aplicandoGeneral}
                      />
                      <span>{dia}</span>
                    </label>
                  ))}
                </div>
              </div>
            </>
          )}

          <div className={styles.settingsNote}>
            <strong>Regla:</strong> se sobrescribirán los tipos ya asignados en
            las fechas seleccionadas. Los feriados no se modifican y las
            solicitudes abiertas se recalcularán.
          </div>

          <div className={styles.settingsActions}>
            <button
              type="button"
              className={styles.btnPrimary}
              onClick={() => void aplicarConfiguracionGeneral()}
              disabled={aplicandoGeneral || cargandoTipos}
            >
              {aplicandoGeneral ? "Aplicando..." : "Aplicar configuración"}
            </button>
          </div>
        </div>
      </div>

      <div className={`${styles.card} ${styles.settingsCard}`}>
        <div className={styles.settingsHeader}>
          <div>
            <h3 className={styles.settingsTitle}>
              Feriados y días no laborables
            </h3>
            <p className={styles.settingsDescription}>
              Los feriados siempre se consideran no laborables y tienen
              prioridad sobre la configuración general del calendario.
            </p>
          </div>
        </div>

        <div className={styles.settingsForm}>
          <label className={styles.field}>
            <span>Nombre del feriado</span>
            <input
              type="text"
              value={feriadoForm.nombre}
              onChange={(e) =>
                setFeriadoForm({ ...feriadoForm, nombre: e.target.value })
              }
              className={styles.input}
              placeholder="Ej. Feriado nacional"
              disabled={guardandoFeriado}
            />
          </label>

          <label className={styles.field}>
            <span>Fecha</span>
            <input
              type="date"
              value={feriadoForm.fecha}
              onChange={(e) =>
                setFeriadoForm({
                  ...feriadoForm,
                  fecha: e.target.value,
                })
              }
              className={styles.input}
              disabled={guardandoFeriado}
            />
          </label>

          <div className={styles.settingsActions}>
            {feriadoForm.id && (
              <button
                type="button"
                className={styles.btnSecondary}
                onClick={() => setFeriadoForm(feriadoFormVacio())}
                disabled={guardandoFeriado}
              >
                Cancelar edición
              </button>
            )}
            <button
              type="button"
              className={styles.btnPrimary}
              onClick={() => void guardarFeriado()}
              disabled={guardandoFeriado}
            >
              {guardandoFeriado
                ? "Guardando..."
                : feriadoForm.id
                ? "Guardar feriado"
                : "Agregar feriado"}
            </button>
          </div>

          {cargandoFeriados ? (
            <p className={styles.settingsLoading}>Cargando feriados...</p>
          ) : feriados.length === 0 ? (
            <div className={styles.settingsNote}>
              No hay feriados registrados.
            </div>
          ) : (
            <div className={styles.feriadosLista}>
              {feriados.map((feriado) => (
                <div key={feriado.id} className={styles.feriadoItem}>
                  <div className={styles.feriadoInfo}>
                    <strong>{feriado.nombre}</strong>
                    <span>{feriado.fecha}</span>
                  </div>
                  <div className={styles.tipoDiaAcciones}>
                    <IconButton
                      icon="edit"
                      variant="primary"
                      title="Editar feriado"
                      onClick={() => editarFeriado(feriado)}
                      disabled={guardandoFeriado}
                    />
                    <IconButton
                      icon="trash"
                      variant="danger"
                      title="Eliminar feriado"
                      onClick={() => void eliminarFeriado(feriado)}
                      disabled={guardandoFeriado}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className={`${styles.card} ${styles.settingsCard} ${styles.settingsCardWide}`}>
        <div className={styles.calendarioHeader}>
          <div>
            <h3 className={styles.settingsTitle}>Calendario mensual</h3>
            <p className={styles.settingsDescription}>
              Asigna un tipo de día a cada fecha. Los días sin configurar se
              consideran no laborables.
            </p>
          </div>
          <div className={styles.calendarioNav}>
            <button
              type="button"
              className={styles.btnSecondary}
              onClick={() => cambiarMes(-1)}
              aria-label="Mes anterior"
            >
              ‹
            </button>
            <strong className={styles.calendarioMes}>{etiquetaMes}</strong>
            <button
              type="button"
              className={styles.btnSecondary}
              onClick={() => cambiarMes(1)}
              aria-label="Mes siguiente"
            >
              ›
            </button>
            <button
              type="button"
              className={styles.btnSecondary}
              onClick={irHoy}
            >
              Hoy
            </button>
          </div>
        </div>

        {sinConfigurar > 0 && !cargandoDias && (
          <div className={styles.settingsNote}>
            <strong>Atención:</strong> hay {sinConfigurar} día(s) sin tipo de
            día asignado en este mes. Se tratarán como no laborables.
          </div>
        )}

        {cargandoDias ? (
          <p className={styles.settingsLoading}>Cargando calendario...</p>
        ) : (
          <>
            <div className={styles.calendarioTabla}>
              <div className={styles.calendarioGrid}>
                {DIAS_CALENDARIO.map((dia) => (
                  <div key={dia} className={styles.calendarioDow}>
                    {dia}
                  </div>
                ))}

                {diasDelMes.map((celda, index) => {
                  if (!celda) {
                    return (
                      <div
                        key={`vacio-${index}`}
                        className={`${styles.calendarioCelda} ${styles.calendarioCeldaVacia}`}
                      />
                    );
                  }
                  const registro = dias[celda.fecha];
                  const feriado = feriadoDeFecha(celda.fecha);
                  const tipo = registro?.tipo_dia_detalle;
                  const esHoy = celda.fecha === hoyInput;

                  return (
                    <button
                      key={celda.fecha}
                      type="button"
                      className={`${styles.calendarioCelda} ${
                        esHoy ? styles.calendarioCeldaHoy : ""
                      } ${feriado ? styles.calendarioCeldaFeriado : ""} ${
                        !tipo && !feriado ? styles.calendarioCeldaPendiente : ""
                      }`}
                      onClick={() => abrirDia(celda.fecha, celda.diaNumero)}
                      disabled={guardando}
                      title={
                        feriado
                          ? `Feriado: ${feriado.nombre}`
                          : tipo
                          ? `${tipo.nombre}: ${textoPlazos(tipo.tramos)}`
                          : "Sin configurar"
                      }
                      style={
                        tipo && !feriado
                          ? { borderTop: `3px solid ${tipo.color || "#64748b"}` }
                          : undefined
                      }
                    >
                      <span className={styles.calendarioDiaNumero}>
                        {celda.diaNumero}
                      </span>
                      {feriado ? (
                        <span className={styles.calendarioDiaFeriado}>
                          <span className={styles.calendarioFeriadoPunto} />
                          {feriado.nombre}
                        </span>
                      ) : tipo ? (
                        <span className={styles.calendarioDiaTipo}>
                          <span
                            className={styles.tipoDiaColorMini}
                            style={{ background: tipo.color || "#64748b" }}
                          />
                          {tipo.nombre}
                        </span>
                      ) : (
                        <span className={styles.calendarioDiaSinConfigurar}>
                          Sin configurar
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className={styles.calendarioLeyenda}>
              {tipos.map((tipo) => (
                <span key={tipo.id} className={styles.calendarioLeyendaItem}>
                  <span
                    className={styles.tipoDiaColorMini}
                    style={{ background: tipo.color || "#64748b" }}
                  />
                  {tipo.nombre}
                </span>
              ))}
              {feriados.length > 0 && (
                <span className={styles.calendarioLeyendaItem}>
                  <span className={styles.calendarioFeriadoPunto} />
                  Feriado / no laborable
                </span>
              )}
            </div>
          </>
        )}
      </div>

      {tipoForm && (
        <Modal
          title={tipoForm.id ? "Editar tipo de día" : "Nuevo tipo de día"}
          onClose={() => (guardando ? undefined : setTipoForm(null))}
          maxWidth={560}
          footer={
            <>
              <button
                type="button"
                className={styles.btnSecondary}
                onClick={() => setTipoForm(null)}
                disabled={guardando}
              >
                Cancelar
              </button>
              <button
                type="button"
                className={styles.btnPrimary}
                onClick={() => void guardarTipo()}
                disabled={guardando}
              >
                {guardando ? "Guardando..." : "Guardar"}
              </button>
            </>
          }
        >
          <div className={styles.settingsForm}>
            <label className={styles.field}>
              <span>Nombre</span>
              <input
                type="text"
                value={tipoForm.nombre}
                onChange={(e) =>
                  setTipoForm({ ...tipoForm, nombre: e.target.value })
                }
                className={styles.input}
                placeholder="Ej. Día laboral completo"
                disabled={guardando}
              />
            </label>

            <div className={styles.formRowDos}>
              <label className={styles.field}>
                <span>Color</span>
                <input
                  type="color"
                  value={tipoForm.color}
                  onChange={(e) =>
                    setTipoForm({ ...tipoForm, color: e.target.value })
                  }
                  className={styles.inputColor}
                  disabled={guardando}
                />
              </label>

              <label className={styles.field}>
                <span>Orden</span>
                <input
                  type="number"
                  min={0}
                  value={tipoForm.orden}
                  onChange={(e) =>
                    setTipoForm({
                      ...tipoForm,
                      orden: Number(e.target.value) || 0,
                    })
                  }
                  className={styles.input}
                  disabled={guardando}
                />
              </label>
            </div>

            <div>
              <div className={styles.tramosHeader}>
                <span>Tramos horarios</span>
                <button
                  type="button"
                  className={styles.btnSecondary}
                  onClick={agregarTramo}
                  disabled={guardando}
                >
                  + Agregar tramo
                </button>
              </div>

              {tipoForm.tramos.length === 0 ? (
                <div className={styles.settingsNote}>
                  Sin tramos: este tipo de día se considerará no laborable.
                </div>
              ) : (
                <div className={styles.tramosLista}>
                  {tipoForm.tramos.map((tramo, index) => (
                    <div key={index} className={styles.tramoFila}>
                      <input
                        type="time"
                        value={tramo.hora_inicio}
                        onChange={(e) =>
                          actualizarTramo(index, "hora_inicio", e.target.value)
                        }
                        className={styles.input}
                        aria-label={`Hora de inicio del tramo ${index + 1}`}
                        disabled={guardando}
                      />
                      <span>a</span>
                      <input
                        type="time"
                        value={tramo.hora_fin}
                        onChange={(e) =>
                          actualizarTramo(index, "hora_fin", e.target.value)
                        }
                        className={styles.input}
                        aria-label={`Hora de fin del tramo ${index + 1}`}
                        disabled={guardando}
                      />
                      <button
                        type="button"
                        className={styles.btnDanger}
                        onClick={() => quitarTramo(index)}
                        disabled={guardando}
                        aria-label={`Quitar tramo ${index + 1}`}
                      >
                        ✕
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <label className={styles.checkboxField}>
              <input
                type="checkbox"
                checked={tipoForm.activo}
                onChange={(e) =>
                  setTipoForm({ ...tipoForm, activo: e.target.checked })
                }
                disabled={guardando}
              />
              <span>Activo</span>
            </label>
          </div>
        </Modal>
      )}

      {diaEdicion && (
        <Modal
          title={`Día ${diaEdicion.diaNumero}`}
          onClose={() => (guardando ? undefined : setDiaEdicion(null))}
          maxWidth={420}
          footer={
            diaEdicion.feriado ? (
              <>
                <button
                  type="button"
                  className={styles.btnSecondary}
                  onClick={() => setDiaEdicion(null)}
                  disabled={guardandoFeriado}
                >
                  Cerrar
                </button>
                <button
                  type="button"
                  className={styles.btnDanger}
                  onClick={() => {
                    const feriado = diaEdicion.feriado;
                    if (!feriado) return;
                    void eliminarFeriado(feriado).then((eliminado) => {
                      if (eliminado) setDiaEdicion(null);
                    });
                  }}
                  disabled={guardandoFeriado}
                >
                  {guardandoFeriado ? "Quitando..." : "Quitar feriado"}
                </button>
              </>
            ) : (
              <>
                <button
                  type="button"
                  className={styles.btnSecondary}
                  onClick={() => setDiaEdicion(null)}
                  disabled={guardando}
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  className={styles.btnPrimary}
                  onClick={() => void guardarDia()}
                  disabled={guardando}
                >
                  {guardando ? "Guardando..." : "Guardar"}
                </button>
              </>
            )
          }
        >
          <div className={styles.settingsForm}>
            <p className={styles.settingsDescription} style={{ marginTop: 0 }}>
              Fecha: <strong>{diaEdicion.fecha}</strong>
            </p>
            {diaEdicion.feriado ? (
              <div className={styles.settingsNote}>
                <strong>Feriado:</strong> {diaEdicion.feriado.nombre}
              </div>
            ) : (
              <label className={styles.field}>
                <span>Tipo de día</span>
                <select
                  value={tipoSeleccionado}
                  onChange={(e) => setTipoSeleccionado(e.target.value)}
                  className={styles.input}
                  disabled={guardando}
                >
                  <option value="">Sin configurar (no laborable)</option>
                  {tipos.map((tipo) => (
                    <option key={tipo.id} value={String(tipo.id)}>
                      {tipo.nombre} — {textoPlazos(tipo.tramos)}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>
        </Modal>
      )}
    </div>
  );
}
