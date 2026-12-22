"use client";

import { useEffect, useState } from "react";

import { apiFetch } from "@/lib/api";
import { getUsuarioActual } from "@/lib/auth";
import styles from "./AdminSections.module.css";


type Props = {
    setMsg: (msg: string | null) => void;
};

type ConfiguracionCorreo = {
    from_email: string;
    resend_api_key_configurada: boolean;
};

export default function CorreosSection({ setMsg }: Props) {

    const [horaAlerta, setHoraAlerta] = useState("09:00");
    const [horaOriginal, setHoraOriginal] = useState("09:00");

    const [fromEmail, setFromEmail] = useState("");
    const [fromEmailOriginal, setFromEmailOriginal] = useState("");
    const [apiKey, setApiKey] = useState("");
    const [limpiarApiKey, setLimpiarApiKey] = useState(false);
    const [keyConfigurada, setKeyConfigurada] = useState(false);
    const [destinatarioPrueba, setDestinatarioPrueba] = useState("");

    const [cargandoConfig, setCargandoConfig] = useState(true);
    const [guardandoHora, setGuardandoHora] = useState(false);
    const [guardandoCredenciales, setGuardandoCredenciales] = useState(false);
    const [probandoEnvio, setProbandoEnvio] = useState(false);

    useEffect(() => {
        const cargarConfiguracion = async () => {
            setCargandoConfig(true);

            try {
                const [data, correo] = await Promise.all([
                    apiFetch<{ hora_alerta_diaria?: string }>(
                        "/api/tasks/configuracion-aprobacion/1/"
                    ),
                    apiFetch<ConfiguracionCorreo>(
                        "/api/tasks/configuracion-correo/1/"
                    ),
                ]);
                const hora = (data.hora_alerta_diaria || "09:00").slice(0, 5);
                setHoraAlerta(hora);
                setHoraOriginal(hora);

                const remitente = correo.from_email || "";
                setFromEmail(remitente);
                setFromEmailOriginal(remitente);
                setKeyConfigurada(!!correo.resend_api_key_configurada);
            } catch (e) {
                setMsg(`Error al cargar configuración: ${(e as Error).message}`);
            } finally {
                setCargandoConfig(false);
            }
        };

        cargarConfiguracion();
    }, [setMsg]);

    useEffect(() => {
        const usuario = getUsuarioActual();
        if (usuario?.email) {
            // eslint-disable-next-line react-hooks/set-state-in-effect
            setDestinatarioPrueba((prev) => prev || usuario.email);
        }
    }, []);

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

    const hayCambioCredenciales =
        fromEmail.trim() !== fromEmailOriginal.trim() ||
        apiKey.trim().length > 0 ||
        limpiarApiKey;

    const guardarCredenciales = async () => {
        if (!hayCambioCredenciales) {
            setMsg("No hay cambios pendientes.");
            return;
        }

        const remitente = fromEmail.trim();
        if (remitente && !remitente.includes("@")) {
            setMsg("Ingresa un correo remitente válido.");
            return;
        }

        setGuardandoCredenciales(true);
        try {
            const body: Record<string, unknown> = {
                from_email: remitente,
            };
            if (limpiarApiKey) {
                body.limpiar_api_key = true;
            } else if (apiKey.trim()) {
                body.resend_api_key = apiKey.trim();
            }

            const data = await apiFetch<ConfiguracionCorreo>(
                "/api/tasks/configuracion-correo/1/",
                {
                    method: "PATCH",
                    body: JSON.stringify(body),
                }
            );

            const nuevoRemitente = data.from_email || "";
            setFromEmail(nuevoRemitente);
            setFromEmailOriginal(nuevoRemitente);
            setKeyConfigurada(!!data.resend_api_key_configurada);
            setApiKey("");
            setLimpiarApiKey(false);
            setMsg("Credenciales de correo actualizadas");
        } catch (e) {
            setMsg(
                `Error al guardar credenciales: ${(e as Error).message}`
            );
        } finally {
            setGuardandoCredenciales(false);
        }
    };

    const probarEnvio = async () => {
        const destinatario = destinatarioPrueba.trim();
        if (!destinatario) {
            setMsg("Debes indicar un correo destinatario para la prueba.");
            return;
        }

        setProbandoEnvio(true);
        try {
            await apiFetch(
                "/api/tasks/configuracion-correo/1/probar/",
                {
                    method: "POST",
                    body: JSON.stringify({ destinatario }),
                }
            );
            setMsg("Correo de prueba enviado correctamente");
        } catch (e) {
            setMsg(`Error al enviar correo de prueba: ${(e as Error).message}`);
        } finally {
            setProbandoEnvio(false);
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
                            Define las credenciales de Resend para el funcionamiento del correo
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
                            <span>Correo remitente</span>
                            <input
                                type="text"
                                value={fromEmail}
                                disabled={guardandoCredenciales}
                                onChange={(e) => setFromEmail(e.target.value)}
                                placeholder="Nombre <no-reply@dominio.com>"
                                className={styles.input}
                            />
                        </label>

                        <label className={styles.field}>
                            <span>API Key de Resend</span>
                            <input
                                type="password"
                                value={apiKey}
                                disabled={guardandoCredenciales || limpiarApiKey}
                                onChange={(e) => setApiKey(e.target.value)}
                                placeholder={
                                    keyConfigurada
                                        ? "Configurada — dejar vacío para conservar"
                                        : "Ingresa la API Key de Resend"
                                }
                                autoComplete="new-password"
                                className={styles.input}
                            />
                        </label>

                        {keyConfigurada && (
                            <label
                                style={{
                                    display: "flex",
                                    alignItems: "center",
                                    gap: 8,
                                    fontSize: 12,
                                }}
                            >
                                <input
                                    type="checkbox"
                                    checked={limpiarApiKey}
                                    disabled={guardandoCredenciales}
                                    onChange={(e) => {
                                        setLimpiarApiKey(e.target.checked);
                                        if (e.target.checked) setApiKey("");
                                    }}
                                />
                                Quitar la API Key guardada
                            </label>
                        )}

                        <div className={styles.settingsNote}>
                            <strong>Importante:</strong>{" "}
                            La API Key se guarda en el servidor y no se vuelve a mostrar.
                            Si se deja vacía, se conserva la actual. El remitente debe
                            estar verificado en Resend.
                        </div>

                        <div className={styles.settingsActions}>
                            <button
                                type="button"
                                className={styles.btnSecondary}
                                disabled={
                                    !hayCambioCredenciales ||
                                    guardandoCredenciales ||
                                    cargandoConfig
                                }
                                onClick={() => {
                                    setFromEmail(fromEmailOriginal);
                                    setApiKey("");
                                    setLimpiarApiKey(false);
                                }}
                            >
                                Descartar
                            </button>

                            <button
                                type="button"
                                className={styles.btnPrimary}
                                disabled={
                                    !hayCambioCredenciales ||
                                    guardandoCredenciales ||
                                    cargandoConfig
                                }
                                onClick={() => void guardarCredenciales()}
                            >
                                {guardandoCredenciales ? "Guardando..." : "Guardar cambios"}
                            </button>
                        </div>

                        <div
                            style={{
                                borderTop: "1px solid var(--color-border)",
                                paddingTop: 12,
                                display: "flex",
                                flexDirection: "column",
                                gap: 8,
                            }}
                        >
                            <label className={styles.field}>
                                <span>Enviar correo de prueba a</span>
                                <input
                                    type="email"
                                    value={destinatarioPrueba}
                                    disabled={probandoEnvio}
                                    onChange={(e) => setDestinatarioPrueba(e.target.value)}
                                    placeholder="correo@dominio.com"
                                    className={styles.input}
                                />
                            </label>
                            <div className={styles.settingsActions}>
                                <button
                                    type="button"
                                    className={styles.btnPrimary}
                                    disabled={
                                        probandoEnvio ||
                                        guardandoCredenciales ||
                                        cargandoConfig
                                    }
                                    onClick={() => void probarEnvio()}
                                >
                                    {probandoEnvio ? "Enviando..." : "Enviar correo de prueba"}
                                </button>
                            </div>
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
