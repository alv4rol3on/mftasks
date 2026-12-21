"use client";

import { useEffect, useState } from "react";

import { apiFetch } from "@/lib/api";
import styles from "./AdminSections.module.css";


type Props = {
    setMsg: (msg: string | null) => void;
};

export default function CorreosSection({ setMsg }: Props) {


    const [horaAlerta, setHoraAlerta] = useState("09:00");
    const [horaOriginal, setHoraOriginal] = useState("09:00");


    const [cargandoConfig, setCargandoConfig] = useState(true);
    const [guardandoHora, setGuardandoHora] = useState(false);

    useEffect(() => {
        const cargarConfiguracion = async () => {
            setCargandoConfig(true);

            try {
                const data = await apiFetch<{ hora_alerta_diaria?: string }>(
                    "/api/tasks/configuracion-aprobacion/1/"
                );
                const hora = (data.hora_alerta_diaria || "09:00").slice(0, 5);
                setHoraAlerta(hora);
                setHoraOriginal(hora);
            } catch (e) {
                setMsg(`Error al cargar configuración: ${(e as Error).message}`);
            } finally {
                setCargandoConfig(false);
            }
        };

        cargarConfiguracion();
    }, [setMsg]);

    const guardarHoraAlerta = async () => {
        if (!horaAlerta) {
            setMsg("Debes indicar una hora para la alerta diaria.");
            return;
        }

        if (horaAlerta === horaOriginal) {
            setMsg("No hay cambios pendientes.");
            return;
        }

        setGuardandoHora(true);

        try {
            await apiFetch(
                "/api/tasks/configuracion-aprobacion/1/",
                {
                    method: "PATCH",
                    body: JSON.stringify({
                        hora_alerta_diaria: horaAlerta,
                    }),
                }
            );

            setHoraOriginal(horaAlerta);
            setMsg("Hora de alerta actualizada");

        } catch (e) {
            setMsg(
                `Error al guardar configuración: ${(e as Error).message}`
            );
        } finally {
            setGuardandoHora(false);
        }
    };

    return (
        <>
            {/*CREDENCIALES*/}
            <div className={`${styles.card} ${styles.settingsCard}`}>

                <div className={styles.settingsHeader}>
                    <div>
                        <h3 className={styles.settingsTitle}>
                            Credenciales
                        </h3>

                        <p className={styles.settingsDescription}>
                            Define las credenciales para el funcionamiento del correo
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
                            <input
                                type="text"
                                className={styles.input}
                            />
                        </label>
                        <div className={styles.settingsActions}>
                            <button
                                type="button"
                                className={styles.btnSecondary}
                            >
                                Descartar
                            </button>

                            <button
                                type="button"
                                className={styles.btnPrimary}
                            >
                                Guardar cambios
                            </button>
                        </div>
                    </div>
                )}

            </div>

            {/*NOTIFICACION DIARIA*/}
            <div className={`${styles.card} ${styles.settingsCard}`}>

                <div className={styles.settingsHeader}>
                    <div>
                        <h3 className={styles.settingsTitle}>
                            Hora de la notificación diaria
                        </h3>

                        <p className={styles.settingsDescription}>
                            Define a qué hora se envía la alerta diaria de solicitudes sin
                            solucionar a los miembros de los equipos.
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
                            <span>Hora de envío</span>

                            <input
                                type="time"
                                value={horaAlerta}
                                disabled={guardandoHora}
                                onChange={e => setHoraAlerta(e.target.value)}
                                className={styles.input}
                            />
                        </label>

                        <div className={styles.settingsNote}>
                            <strong>Importante:</strong>{" "}
                            La alerta se envía a esta hora a todos usuarios con las notificaciones por correo habilitadas. Si se cambia
                            la hora, el nuevo horario se aplica el mismo día.
                        </div>
                        <div className={styles.settingsActions}>
                            <button
                                type="button"
                                className={styles.btnSecondary}
                                disabled={
                                    horaAlerta === horaOriginal ||
                                    guardandoHora ||
                                    cargandoConfig
                                }
                                onClick={() => setHoraAlerta(horaOriginal)}
                            >
                                Descartar
                            </button>

                            <button
                                type="button"
                                className={styles.btnPrimary}
                                disabled={
                                    horaAlerta === horaOriginal ||
                                    guardandoHora ||
                                    cargandoConfig
                                }
                                onClick={guardarHoraAlerta}
                            >
                                {guardandoHora ? "Guardando..." : "Guardar cambios"}
                            </button>
                        </div>
                    </div>
                )}

            </div>
        </>
    )

}