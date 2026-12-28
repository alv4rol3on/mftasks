
"use client";

import { useEffect, useState } from "react";

import { apiFetch } from "@/lib/api";
import { useCatalogos } from "@/components/CatalogosProvider";

import styles from "./AdminSections.module.css";

type Props = {
  setMsg: (msg: string | null) => void;
};

export default function AjustesSection({ setMsg }: Props) {
  const { recargar: recargarCatalogos } = useCatalogos();

  const [horasLimite, setHorasLimite] = useState(72);
  const [horasOriginales, setHorasOriginales] = useState(72);

  const [horasConfirmacion, setHorasConfirmacion] = useState(45);
  const [horasConfirmacionOriginales, setHorasConfirmacionOriginales] = useState(45);

  const [reaperturasPermitidas, setReaperturasPermitidas] = useState(2);
  const [reaperturasOriginales, setReaperturasOriginales] = useState(2);

  const [maxAdjuntoMb, setMaxAdjuntoMb] = useState(10);
  const [maxAdjuntoOriginales, setMaxAdjuntoOriginales] = useState(10);

  const [cargandoConfig, setCargandoConfig] = useState(true);
  const [guardandoConfig, setGuardandoConfig] = useState(false);
  const [guardandoConfirmacion, setGuardandoConfirmacion] = useState(false);
  const [guardandoAdjunto, setGuardandoAdjunto] = useState(false);

  const cargarConfiguracion = async () => {
    setCargandoConfig(true);

    try {
      const data = await apiFetch<{
        id: number;
        horas_limite: number;
        horas_confirmacion: number;
        reaperturas_permitidas: number;
        max_adjunto_mb?: number;
      }>("/api/tasks/configuracion-aprobacion/1/");

      setHorasLimite(data.horas_limite);
      setHorasOriginales(data.horas_limite);

      setHorasConfirmacion(data.horas_confirmacion);
      setHorasConfirmacionOriginales(data.horas_confirmacion);

      setReaperturasPermitidas(data.reaperturas_permitidas ?? 2);
      setReaperturasOriginales(data.reaperturas_permitidas ?? 2);

      const maxMb = data.max_adjunto_mb ?? 10;
      setMaxAdjuntoMb(maxMb);
      setMaxAdjuntoOriginales(maxMb);

    } catch (e) {
      setMsg(
        `Error al cargar configuración: ${(e as Error).message}`
      );
    } finally {
      setCargandoConfig(false);
    }
  };

  const guardarConfiguracion = async () => {
    if (
      !Number.isInteger(horasLimite) ||
      horasLimite < 1 ||
      horasLimite > 72
    ) {
      setMsg("El plazo debe ser un número entero entre 1 y 72 horas.");
      return;
    }

    if (horasLimite === horasOriginales) {
      setMsg("No hay cambios pendientes.");
      return;
    }

    setGuardandoConfig(true);

    try {
      await apiFetch(
        "/api/tasks/configuracion-aprobacion/1/",
        {
          method: "PATCH",
          body: JSON.stringify({
            horas_limite: horasLimite,
          }),
        }
      );

      setHorasOriginales(horasLimite);
      setMsg("Plazo de aprobación actualizado");

    } catch (e) {
      setMsg(
        `Error al guardar configuración: ${(e as Error).message}`
      );
    } finally {
      setGuardandoConfig(false);
    }
  };

  const reaperturasEfectivas =
    horasConfirmacion > 0 ? reaperturasPermitidas : 0;

  const guardarConfirmacion = async () => {
    if (
      !Number.isInteger(horasConfirmacion) ||
      horasConfirmacion < 0 ||
      horasConfirmacion > 270
    ) {
      setMsg(
        "El plazo debe ser un número entero entre 0 y 270 horas laborales."
      );
      return;
    }

    if (horasConfirmacion > 0) {
      if (
        !Number.isInteger(reaperturasPermitidas) ||
        reaperturasPermitidas < 1 ||
        reaperturasPermitidas > 10
      ) {
        setMsg(
          "La cantidad de reaperturas debe ser un número entero entre 1 y 10."
        );
        return;
      }
    }

    if (
      horasConfirmacion === horasConfirmacionOriginales &&
      reaperturasEfectivas === reaperturasOriginales
    ) {
      setMsg("No hay cambios pendientes.");
      return;
    }

    setGuardandoConfirmacion(true);

    try {
      const data = await apiFetch<{
        horas_confirmacion: number;
        reaperturas_permitidas: number;
      }>(
        "/api/tasks/configuracion-aprobacion/1/",
        {
          method: "PATCH",
          body: JSON.stringify({
            horas_confirmacion: horasConfirmacion,
            reaperturas_permitidas: reaperturasEfectivas,
          }),
        }
      );

      setHorasConfirmacion(data.horas_confirmacion);
      setHorasConfirmacionOriginales(data.horas_confirmacion);

      setReaperturasPermitidas(data.reaperturas_permitidas);
      setReaperturasOriginales(data.reaperturas_permitidas);

      setMsg("Plazo de confirmación actualizado");

    } catch (e) {
      setMsg(
        `Error al guardar configuración: ${(e as Error).message}`
      );
    } finally {
      setGuardandoConfirmacion(false);
    }
  };

  const guardarAdjunto = async () => {
    if (
      !Number.isInteger(maxAdjuntoMb) ||
      maxAdjuntoMb < 1 ||
      maxAdjuntoMb > 50
    ) {
      setMsg("El peso máximo debe ser un número entero entre 1 y 50 MB.");
      return;
    }

    if (maxAdjuntoMb === maxAdjuntoOriginales) {
      setMsg("No hay cambios pendientes.");
      return;
    }

    setGuardandoAdjunto(true);

    try {
      const data = await apiFetch<{ max_adjunto_mb: number }>(
        "/api/tasks/configuracion-aprobacion/1/",
        {
          method: "PATCH",
          body: JSON.stringify({ max_adjunto_mb: maxAdjuntoMb }),
        }
      );

      setMaxAdjuntoMb(data.max_adjunto_mb);
      setMaxAdjuntoOriginales(data.max_adjunto_mb);
      await recargarCatalogos();
      setMsg("Peso máximo de archivos adjuntos actualizado");
    } catch (e) {
      setMsg(
        `Error al guardar configuración: ${(e as Error).message}`
      );
    } finally {
      setGuardandoAdjunto(false);
    }
  };

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    cargarConfiguracion();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className={styles.settingsGrid}>

      <div className={`${styles.card} ${styles.settingsCard}`}>

        <div className={styles.settingsHeader}>
          <div>
            <h3 className={styles.settingsTitle}>
              Plazo para aprobar o rechazar solicitudes
            </h3>

            <p className={styles.settingsDescription}>
              Define cuánto tiempo tienen los responsables para resolver
              una solicitud pendiente.
            </p>
          </div>
        </div>

        {cargandoConfig ? (
          <p className={styles.settingsLoading}>
            Cargando configuración...
          </p>
        ) : (
          <div className={styles.settingsForm}>
            <label className={styles.field}>
              <span>Plazo máximo de aprobación (horas laborales)</span>

              <input
                type="number"
                min={1}
                max={72}
                step={1}
                value={horasLimite}
                disabled={guardandoConfig}
                onChange={e => {
                  const valor = e.target.value;
                  setHorasLimite(valor === "" ? 0 : Number(valor));
                }}
                className={styles.input}
              />
            </label>

            <div className={styles.settingsNote}>
              <strong>Importante:</strong>{" "}
              Si una solicitud no recibe respuesta de aprobación o rechazo dentro del plazo,
              será rechazada automáticamente.
            </div>
            <div className={styles.settingsActions}>
              <button
                type="button"
                className={styles.btnSecondary}
                disabled={
                  horasLimite === horasOriginales ||
                  guardandoConfig ||
                  cargandoConfig
                }
                onClick={() => setHorasLimite(horasOriginales)}
              >
                Descartar
              </button>

              <button
                type="button"
                className={styles.btnPrimary}
                disabled={
                  horasLimite === horasOriginales ||
                  guardandoConfig ||
                  cargandoConfig
                }
                onClick={guardarConfiguracion}
              >
                {guardandoConfig ? "Guardando..." : "Guardar cambios"}
              </button>
            </div>
          </div>
        )}

      </div>

      <div className={`${styles.card} ${styles.settingsCard}`}>

        <div className={styles.settingsHeader}>
          <div>
            <h3 className={styles.settingsTitle}>
              Plazo para confirmación del solicitante
            </h3>

            <p className={styles.settingsDescription}>
              Define cuántas horas laborales tiene el solicitante para confirmar o
              reabrir una solución.
            </p>
          </div>
        </div>

        {cargandoConfig ? (
          <p className={styles.settingsLoading}>
            Cargando configuración...
          </p>
        ) : (
          <div className={styles.settingsForm}>
            <label className={styles.field}>
              <span>Plazo máximo de confirmación (horas laborales)</span>

              <input
                type="number"
                min={0}
                max={270}
                step={1}
                value={horasConfirmacion}
                disabled={guardandoConfirmacion}
                onChange={e => {
                  const valor = e.target.value;
                  const nuevo = valor === "" ? 0 : Number(valor);
                  setHorasConfirmacion(nuevo);
                  if (nuevo > 0 && reaperturasPermitidas < 1) {
                    setReaperturasPermitidas(2);
                  }
                }}
                className={styles.input}
              />
            </label>

            {horasConfirmacion > 0 ? (
              <label className={styles.field}>
                <span>Cantidad de reaperturas permitidas</span>

                <input
                  type="number"
                  min={1}
                  max={10}
                  step={1}
                  value={reaperturasPermitidas}
                  disabled={guardandoConfirmacion}
                  onChange={e => {
                    const valor = e.target.value;
                    setReaperturasPermitidas(
                      valor === "" ? 1 : Number(valor)
                    );
                  }}
                  className={styles.input}
                />
              </label>
            ) : (
              <label className={styles.field}>
                <span>Cantidad de reaperturas permitidas</span>

                <input
                  type="number"
                  value={0}
                  disabled
                  className={styles.input}
                />
              </label>
            )}

            <div className={styles.settingsNote}>
              <strong>Importante:</strong>{" "}
              Si el solicitante no confirma ni reabre dentro del plazo, la solicitud
              será confirmada automáticamente como solucionada.
              Si estableces el valor en 0, la solución se confirma inmediatamente
              y no se permiten reaperturas.
            </div>
            <div className={styles.settingsActions}>
              <button
                type="button"
                className={styles.btnSecondary}
                disabled={
                  (horasConfirmacion === horasConfirmacionOriginales &&
                    reaperturasEfectivas === reaperturasOriginales) ||
                  guardandoConfirmacion ||
                  cargandoConfig
                }
                onClick={() => {
                  setHorasConfirmacion(horasConfirmacionOriginales);
                  setReaperturasPermitidas(reaperturasOriginales);
                }}
              >
                Descartar
              </button>

              <button
                type="button"
                className={styles.btnPrimary}
                disabled={
                  (horasConfirmacion === horasConfirmacionOriginales &&
                    reaperturasEfectivas === reaperturasOriginales) ||
                  guardandoConfirmacion ||
                  cargandoConfig
                }
                onClick={guardarConfirmacion}
              >
                {guardandoConfirmacion ? "Guardando..." : "Guardar cambios"}
              </button>
            </div>
          </div>
        )}

      </div>

      <div className={`${styles.card} ${styles.settingsCard}`}>

        <div className={styles.settingsHeader}>
          <div>
            <h3 className={styles.settingsTitle}>
              Peso máximo de archivos adjuntos
            </h3>
          </div>
        </div>

        {cargandoConfig ? (
          <p className={styles.settingsLoading}>
            Cargando configuración...
          </p>
        ) : (
          <div className={styles.settingsForm}>
            <label className={styles.field}>
              <span>Peso límite (en MB)</span>

              <input
                type="number"
                min={1}
                max={50}
                step={1}
                value={maxAdjuntoMb}
                disabled={guardandoAdjunto}
                onChange={(e) => {
                  const valor = e.target.value;
                  setMaxAdjuntoMb(valor === "" ? 0 : Number(valor));
                }}
                className={styles.input}
              />
            </label>
            <div className={styles.settingsNote}>
              <strong>Importante:</strong>{" "}
              Aplica al total de archivos adjuntos por envío en solicitudes,
              información adicional y cierre.
            </div>
            <div className={styles.settingsActions}>
              <button
                type="button"
                className={styles.btnSecondary}
                disabled={
                  maxAdjuntoMb === maxAdjuntoOriginales ||
                  guardandoAdjunto ||
                  cargandoConfig
                }
                onClick={() => setMaxAdjuntoMb(maxAdjuntoOriginales)}
              >
                Descartar
              </button>

              <button
                type="button"
                className={styles.btnPrimary}
                onClick={guardarAdjunto}
                disabled={
                  maxAdjuntoMb === maxAdjuntoOriginales ||
                  guardandoAdjunto ||
                  cargandoConfig
                }
              >
                {guardandoAdjunto ? "Guardando..." : "Guardar cambios"}
              </button>
            </div>
          </div>
        )}

      </div>
    </div>
  );
}
