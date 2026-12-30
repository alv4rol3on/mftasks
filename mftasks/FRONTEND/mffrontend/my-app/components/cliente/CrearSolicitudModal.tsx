"use client";
import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "@/lib/api";
import { normalizeMediaUrls, tieneContenido } from "@/lib/richText";
import RichTextEditor from "@/components/shared/RichTextEditor";
import SuccessModal from "@/components/shared/SuccessModal";
import Modal from "@/components/ui/Modal";
import styles from "../tareas/TaskModalDesarrollo.module.css";
import { CampanaInfo, EquipoInfo, SubCampanaInfo, Task } from "@/lib/types";
import { useCatalogos } from "@/components/CatalogosProvider";
import { getUsuarioActual } from "@/lib/auth";
import {
  ACCEPT_ARCHIVOS,
  EXTENSIONES_PERMITIDAS,
  extensionDe,
  formatearBytes,
  mbABytes,
} from "@/lib/archivos";

interface Props {
  open: boolean;
  onClose: () => void;
  onCreated: (solicitud?: Task) => void;
  solicitudInicial?: Task | null;
  titulo?: string;
  textoEnviar?: string;
}

export default function CrearSolicitudModal({
  open,
  onClose,
  onCreated,
  solicitudInicial = null,
  titulo = "Nueva solicitud",
  textoEnviar = "Crear solicitud",
}: Props) {
  const { tiposSolicitud, maxAdjuntoMb } = useCatalogos();
  const maxTotalBytes = mbABytes(maxAdjuntoMb);
  const esAdmin = getUsuarioActual()?.tipo_usuario === "ADMINISTRADOR";
  const [asunto, setAsunto] = useState("");
  const [descripcion, setDescripcion] = useState("");
  const [tipoSolicitud, setTipoSolicitud] = useState("");
  const [detalleTipoSolicitud, setDetalleTipoSolicitud] = useState("");
  const [entidadId, setEntidadId] = useState<number | "">("");
  const [campanaId, setCampanaId] = useState<number | "">("");
  const [subcampanaId, setSubcampanaId] = useState<number | "">("");
  const [equipoId, setEquipoId] = useState<number | "">("");
  const [campanas, setCampanas] = useState<CampanaInfo[]>([]);
  const [subcampanas, setSubcampanas] = useState<SubCampanaInfo[]>([]);
  const [equipos, setEquipos] = useState<EquipoInfo[]>([]);
  const [archivos, setArchivos] = useState<File[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [intentoEnviar, setIntentoEnviar] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const [validandoAprobacion, setValidandoAprobacion] = useState(false);
  const [validacionAprobacion, setValidacionAprobacion] = useState<{
    puede_crear: boolean;
    tiene_aprobadores: boolean;
    lider_autoaprueba: boolean;
    mensaje: string;
  } | null>(null);
  const [creada, setCreada] = useState<{ ticket: string | null; asunto: string } | null>(null);
  const [arrastrando, setArrastrando] = useState(false);

  const tipoSeleccionado = useMemo(
    () => tiposSolicitud.find((tipo) => tipo.codigo === tipoSolicitud),
    [tiposSolicitud, tipoSolicitud]
  );
  const requiereDetalle =
    tipoSeleccionado?.requiere_detalle ?? tipoSolicitud === "OTROS";

  const entidades = useMemo(() => {
    const map = new Map<number, string>();
    for (const campana of campanas) {
      if (typeof campana.entidad === "number") {
        map.set(campana.entidad, campana.entidad_nombre ?? `Entidad ${campana.entidad}`);
      }
    }
    return Array.from(map.entries())
      .map(([id, nombre]) => ({ id, nombre }))
      .sort((a, b) => a.nombre.localeCompare(b.nombre));
  }, [campanas]);

  const campanasFiltradas = useMemo(
    () =>
      entidadId === ""
        ? campanas
        : campanas.filter((campana) => campana.entidad === entidadId),
    [campanas, entidadId]
  );

  useEffect(() => {
    if (!open) {
      setIntentoEnviar(false);
      return;
    }
    const url = esAdmin
      ? "/api/campanas/campanas/"
      : "/api/campanas/campanas/mis-permisos/";
    apiFetch<CampanaInfo[]>(url)
      .then((data) => {
        const arr: CampanaInfo[] = Array.isArray(data) ? data : (data as any).results ?? [];
        setCampanas(arr.filter((c) => c.activo));
      })
      .catch(() => setCampanas([]));
  }, [open, esAdmin]);

  // Equipos elegibles: solo aquellos cuyo líder tiene permiso a la subcampaña.
  useEffect(() => {
    if (!subcampanaId) return;
    let cancel = false;
    const exclusion = esAdmin ? "" : "&excluir_propios=1";
    apiFetch<EquipoInfo[]>(
      `/api/usuarios/equipos/?subcampana=${subcampanaId}${exclusion}`
    )
      .then((data) => {
        if (cancel) return;
        setEquipos(Array.isArray(data) ? data : (data as any).results ?? []);
      })
      .catch(() => {
        if (!cancel) setEquipos([]);
      });
    return () => {
      cancel = true;
    };
  }, [subcampanaId, esAdmin]);

  useEffect(() => {
    if (!open || !subcampanaId || !equipoId) {
      setValidacionAprobacion(null);
      setValidandoAprobacion(false);
      return;
    }

    let cancelado = false;

    const validar = async () => {
      setValidandoAprobacion(true);
      setValidacionAprobacion(null);
      setError(null);

      try {
        const resultado = await apiFetch<{
          puede_crear: boolean;
          tiene_aprobadores: boolean;
          lider_autoaprueba: boolean;
          mensaje: string;
        }>("/api/tasks/tasks/validar-aprobacion/", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            equipo: equipoId,
            subcampana: subcampanaId,
          }),
        });

        if (!cancelado) {
          setValidacionAprobacion(resultado);
        }
      } catch (e) {
        if (!cancelado) {
          setError((e as Error).message);
        }
      } finally {
        if (!cancelado) {
          setValidandoAprobacion(false);
        }
      }
    };

    validar();

    return () => {
      cancelado = true;
    };
  }, [open, equipoId, subcampanaId]);



  useEffect(() => {
    if (!campanaId) {
      setSubcampanas([]);
      setSubcampanaId("");
      return;
    }
    if (!esAdmin) {
      const campana = campanas.find((c) => c.id === campanaId);
      setSubcampanas((campana?.subcampanas ?? []).filter((s) => s.activo));
      return;
    }
    apiFetch<SubCampanaInfo[]>(`/api/campanas/subcampanas/?campana_id=${campanaId}`)
      .then((data) => {
        const arr: SubCampanaInfo[] = Array.isArray(data) ? data : (data as any).results ?? [];
        setSubcampanas(arr.filter((s) => s.activo));
      })
      .catch(() => setSubcampanas([]));
  }, [campanaId, campanas, esAdmin]);

  const solicitudInicialId = solicitudInicial?.id ?? null;

  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    if (!open || !solicitudInicial) return;
    const base = solicitudInicial;

    setAsunto(base.asunto ?? "");
    setDescripcion(base.descripcion ?? "");
    setTipoSolicitud(base.tipo_solicitud ?? "");
    setDetalleTipoSolicitud(base.detalle_tipo_solicitud ?? "");
    setEntidadId(typeof base.entidad === "number" ? base.entidad : "");
    setCampanaId(typeof base.campana === "number" ? base.campana : "");
    setSubcampanaId(typeof base.subcampana === "number" ? base.subcampana : "");
    setEquipoId(base.equipo ?? "");
    setArchivos([]);
    setError(null);
    setIntentoEnviar(false);
    setValidacionAprobacion(null);
  }, [open, solicitudInicialId, solicitudInicial]);
  /* eslint-enable react-hooks/set-state-in-effect */

  if (!open) return null;

  if (creada) {
    return (
      <SuccessModal
        title="¡Solicitud generada exitosamente!"
        ticket={creada.ticket}
        asunto={creada.asunto}
        onClose={() => {
          setCreada(null);
          onClose();
        }}
      />
    );
  }


  const totalBytes = archivos.reduce((acc, f) => acc + f.size, 0);

  const mensajeCampo = (
    mostrar: boolean,
    tipo: "texto" | "select" = "texto"
  ) =>
    intentoEnviar && mostrar ? (
      <small style={{ color: "var(--color-danger)", fontSize: 12, marginBottom: -5 }}>
        {tipo === "select"
          ? "Seleccione una opción válida"
          : "Falta completar este campo"}
      </small>
    ) : null;

  const agregarArchivos = (files: FileList | null) => {
    if (!files || files.length === 0) return;
    const resultado = [...archivos];
    const rechazados: string[] = [];
    let total = totalBytes;
    for (const f of Array.from(files)) {
      if (!EXTENSIONES_PERMITIDAS.includes(extensionDe(f.name))) {
        rechazados.push(`${f.name} (formato no permitido)`);
        continue;
      }
      const duplicado = resultado.some(
        (x) => x.name === f.name && x.size === f.size && x.lastModified === f.lastModified
      );
      if (duplicado) continue;
      if (total + f.size > maxTotalBytes) {
        rechazados.push(`${f.name} (supera el límite de ${maxAdjuntoMb} MB en total)`);
        continue;
      }
      resultado.push(f);
      total += f.size;
    }
    setArchivos(resultado);
    setError(rechazados.length > 0 ? `No se agregaron: ${rechazados.join(", ")}.` : null);
  };

  const quitarArchivo = (index: number) => {
    setArchivos((prev) => prev.filter((_, i) => i !== index));
    setError(null);
  };

  const enviar = async () => {
    setIntentoEnviar(true);

    const faltanCampos =
      !asunto.trim() ||
      !tieneContenido(descripcion) ||
      entidadId === "" ||
      campanaId === "" ||
      subcampanaId === "" ||
      equipoId === "" ||
      !tipoSolicitud ||
      (requiereDetalle && !detalleTipoSolicitud.trim());

    if (faltanCampos) return;

    if (validandoAprobacion) {
      setError("Espera a que termine la validación de aprobación.");
      return;
    }

    if (!validacionAprobacion?.puede_crear) {
      setError(
        validacionAprobacion?.mensaje ??
        "No se ha podido validar la ruta de aprobación."
      );
      return;
    }

    setEnviando(true);
    setError(null);

    try {
      const formData = new FormData();

      formData.append("asunto", asunto.trim());
      formData.append("descripcion", normalizeMediaUrls(descripcion));
      formData.append("tipo_solicitud", tipoSolicitud);
      formData.append(
        "detalle_tipo_solicitud",
        requiereDetalle ? detalleTipoSolicitud.trim() : ""
      );
      formData.append("subcampana", String(subcampanaId));
      formData.append("equipo", String(equipoId));

      archivos.forEach((f) => formData.append("archivos", f, f.name));

      const asuntoEnviado = asunto.trim();

      const res = await apiFetch<Task>("/api/tasks/tasks/", {
        method: "POST",
        body: formData,
      });

      setAsunto("");
      setDescripcion("");
      setTipoSolicitud("");
      setDetalleTipoSolicitud("");
      setEntidadId("");
      setCampanaId("");
      setSubcampanaId("");
      setEquipoId("");
      setArchivos([]);
      setIntentoEnviar(false);

      onCreated(res);
      setCreada({ ticket: res?.ticket ?? null, asunto: asuntoEnviado });

    } catch (e) {
      setError((e as Error).message);
    } finally {
      setEnviando(false);
    }
  };



  return (
    <Modal
      title={titulo}
      onClose={onClose}
      maxWidth={860}
      bodyVariant="plain"
      footer={
        <>
          <button className={`${styles.btn} ${styles.btnSecondary}`} onClick={onClose}>Cancelar</button>
          <button
            className={`${styles.btn} ${styles.btnYes}`}
            onClick={enviar}
            disabled={
              enviando ||
              validandoAprobacion ||
              !validacionAprobacion?.puede_crear
            }
          >
            {enviando
              ? "Enviando…"
              : validandoAprobacion
                ? "Validando aprobación…"
                : textoEnviar}
          </button>
        </>
      }
    >
      <div className={styles.iniciarBody}>

        <div className={styles.crearGrid}>
          <div style={{ display: "flex", flexDirection: "column", gap: 5, minWidth: 0 }}>
            {mensajeCampo(entidadId === "", "select")}
            <select
              value={entidadId}
              onChange={(e) => {
                setEntidadId(e.target.value ? Number(e.target.value) : "");
                setCampanaId("");
                setSubcampanaId("");
                setEquipoId("");
                setEquipos([]);
              }}
              className={styles.inputField}
            >
              <option value="">Seleccionar Entidad</option>
              {entidades.map((entidad) => (
                <option key={entidad.id} value={entidad.id}>{entidad.nombre}</option>
              ))}
            </select>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 5, minWidth: 0 }}>
            {mensajeCampo(campanaId === "", "select")}
            <select
              value={campanaId}
              onChange={(e) => {
                setCampanaId(e.target.value ? Number(e.target.value) : "");
                setSubcampanaId("");
                setEquipoId("");
                setEquipos([]);
              }}
              className={styles.inputField}
              disabled={!entidadId}
            >
              <option value="">{entidadId ? "Seleccionar Campaña" : "--Elige entidad primero--"}</option>
              {campanasFiltradas.map((c) => (
                <option key={c.id} value={c.id}>{c.nombre}</option>
              ))}
            </select>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 5, minWidth: 0 }}>
            {mensajeCampo(subcampanaId === "", "select")}
            <select
              value={subcampanaId}
              onChange={(e) => {
                setSubcampanaId(e.target.value ? Number(e.target.value) : "");
                setEquipoId("");
                if (!e.target.value) setEquipos([]);
              }}
              className={styles.inputField}
              disabled={!campanaId}
            >
              <option value="">{campanaId ? "Seleccionar Subcampaña" : "--Elige campaña primero--"}</option>
              {subcampanas.map((s) => (
                <option key={s.id} value={s.id}>{s.nombre}</option>
              ))}
            </select>
          </div>


          <div style={{ display: "flex", flexDirection: "column", gap: 5, minWidth: 0 }}>
            {mensajeCampo(equipoId === "", "select")}
            <select value={equipoId} onChange={(e) => setEquipoId(e.target.value ? Number(e.target.value) : "")} className={styles.inputField} disabled={!subcampanaId}>
              <option value="">{subcampanaId ? "Selecciona Equipo" : "--Elige subcampaña primero--"}</option>
              {equipos.map((e) => (
                <option key={e.id} value={e.id}>{e.nombre}</option>
              ))}
            </select>
          </div>
          {validandoAprobacion && (
            <p style={{ fontSize: 13, color: "var(--color-text-secondary)" }}>
              Verificando ruta de aprobación...
            </p>
          )}

          {validacionAprobacion && (
            <p
              style={{
                fontSize: 13,
                color: validacionAprobacion.puede_crear
                  ? "var(--color-success)"
                  : "var(--color-danger)",
              }}
            >
              {validacionAprobacion.mensaje}
            </p>
          )}



          <div style={{ display: "flex", flexDirection: "column", gap: 5, minWidth: 0 }}>
            {mensajeCampo(!tipoSolicitud, "select")}
            <select
              id="tipoSolicitud"
              value={tipoSolicitud}
              onChange={(e) => {
                const nuevoTipo = e.target.value;
                setTipoSolicitud(nuevoTipo);

                const tipo = tiposSolicitud.find(
                  (opcion) => opcion.codigo === nuevoTipo
                );
                if (!tipo?.requiere_detalle) {
                  setDetalleTipoSolicitud("");
                }
              }}
              className={styles.inputField}
            >
              <option value="">--Elige el tipo de solicitud--</option>
              {tiposSolicitud
                .filter((opcion) => opcion.activo)
                .map((opcion) => (
                  <option key={opcion.codigo} value={opcion.codigo}>
                    {opcion.nombre}
                  </option>
                ))}
            </select>
          </div>


          {requiereDetalle && (
            <div style={{ display: "flex", flexDirection: "column", gap: 5, minWidth: 0 }}>
              {mensajeCampo(!detalleTipoSolicitud.trim())}
              <input
                id="detalleTipoSolicitud"
                value={detalleTipoSolicitud}
                onChange={(e) => setDetalleTipoSolicitud(e.target.value)}
                className={styles.inputField}
                maxLength={70}
                placeholder="Describe el tipo de solicitud"
                required
              />
            </div>
          )}
          <div style={{ display: "flex", flexDirection: "column", gap: 5, minWidth: 0 }}>
            {mensajeCampo(!asunto.trim())}
            <input value={asunto} onChange={(e) => setAsunto(e.target.value)} className={styles.inputField} placeholder="Escribir asunto" />
          </div>

          <div
            style={{
              display: "flex",
              flexDirection: "column",
              gap: 5,
              minWidth: 0,
              width: "100%",
              gridColumn: "1 / -1",
            }}
          >
            {mensajeCampo(!tieneContenido(descripcion))}

            <RichTextEditor
              value={descripcion}
              onChange={setDescripcion}
              placeholder="Detalla la solicitud"
              disabled={enviando}
            />
          </div>


          <div
            className={styles.fileField}
            style={{
              gridColumn: "1 / -1",
              width: "100%",
            }}
          >
            <label>Archivos adjuntos (opcional) — máx. {maxAdjuntoMb} MB en total</label>
            {solicitudInicial && (
              <p style={{ margin: "0 0 8px", fontSize: 12, color: "var(--color-text-secondary)" }}>
                Los archivos adjuntos no se copian de la solicitud anterior; puedes agregar nuevos.
              </p>
            )}

            <div
              className={`${styles.dropZone} ${arrastrando ? styles.dropZoneActive : ""
                }`}
              onDragEnter={(e) => {
                e.preventDefault();
                setArrastrando(true);
              }}
              onDragOver={(e) => {
                e.preventDefault();
                setArrastrando(true);
              }}
              onDragLeave={(e) => {
                e.preventDefault();

                if (!e.currentTarget.contains(e.relatedTarget as Node)) {
                  setArrastrando(false);
                }
              }}
              onDrop={(e) => {
                e.preventDefault();
                setArrastrando(false);
                agregarArchivos(e.dataTransfer.files);
              }}
            >
              <p>
                Arrastra tus archivos aquí
              </p>

              <label htmlFor="archivo" className={styles.dropZoneLink}>
                o haz clic para seleccionarlos
              </label>

              <input
                id="archivo"
                type="file"
                multiple
                accept={ACCEPT_ARCHIVOS}
                className={styles.fileInput}
                onChange={(e) => {
                  agregarArchivos(e.target.files);
                  e.currentTarget.value = "";
                }}
              />

              <small>PDF, Word, Excel, TXT, imágenes o ZIP</small>
            </div>

            {archivos.length > 0 && (
              <div style={{ marginTop: 12 }}>
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    marginBottom: 8,
                  }}
                >
                  <strong style={{ fontSize: 13 }}>
                    Archivos seleccionados ({archivos.length})
                  </strong>

                  <span style={{ fontSize: 12, color: "var(--color-text-secondary)" }}>
                    {formatearBytes(totalBytes)} / {maxAdjuntoMb} MB
                  </span>
                </div>

                <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                  {archivos.map((archivo, index) => (
                    <div
                      key={`${archivo.name}-${archivo.size}-${archivo.lastModified}`}
                      style={{
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: 10,
                        padding: "9px 12px",
                        border: "1px solid var(--color-border)",
                        borderRadius: 8,
                        background: "var(--color-select)",
                      }}
                    >
                      <div
                        style={{
                          display: "flex",
                          alignItems: "center",
                          gap: 9,
                          minWidth: 0,
                          flex: 1,
                        }}
                      >
                        <span style={{ fontSize: 18 }}>📎</span>

                        <div style={{ minWidth: 0, flex: 1 }}>
                          <div
                            title={archivo.name}
                            style={{
                              fontSize: 13,
                              fontWeight: 500,
                              overflow: "hidden",
                              textOverflow: "ellipsis",
                              whiteSpace: "nowrap",
                            }}
                          >
                            {archivo.name}
                          </div>

                          <small style={{ color: "var(--color-text-secondary)" }}>
                            {formatearBytes(archivo.size)}
                          </small>
                        </div>
                      </div>

                      <button
                        type="button"
                        onClick={() => quitarArchivo(index)}
                        disabled={enviando}
                        title={`Quitar ${archivo.name}`}
                        aria-label={`Quitar archivo ${archivo.name}`}
                        style={{
                          border: "none",
                          background: "transparent",
                          color: "var(--color-danger)",
                          fontSize: 18,
                          fontWeight: "bold",
                          cursor: enviando ? "not-allowed" : "pointer",
                          padding: "2px 6px",
                          borderRadius: 5,
                          flexShrink: 0,
                        }}
                      >
                        ✕
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>



        </div>


        {campanaId && subcampanas.length === 0 && <p style={{ fontSize: 12, color: "var(--color-waiting)", marginTop: 6 }}>La campaña/subcampañas que intenta elegir esta temporalmente deshabilitada o no cuenta con los permisos para crear una solicitud. Contacta al administrador.</p>}
        {subcampanaId && equipos.length === 0 && <p style={{ fontSize: 12, color: "var(--color-waiting)", marginTop: 6 }}>No hay equipos cuyo líder tenga permiso a la subcampaña seleccionada. Contacta al administrador.</p>}
        {error && <p style={{ color: "var(--color-danger)", fontSize: 13 }}>{error}</p>}
      </div>
    </Modal>
  );
}
