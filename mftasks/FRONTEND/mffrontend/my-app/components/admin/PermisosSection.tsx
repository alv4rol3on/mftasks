
"use client";

import { useEffect, useState } from "react";

import { apiFetch } from "@/lib/api";
import Pagination from "@/components/ui/Pagination";

import CampanaAccordion from "./CampanaAccordion";

import styles from "./AdminSections.module.css";

type Usuario = {
  id: number;
  codigo?: string;
  email: string;
  nombres: string;
  apellidos: string;
  cargo?: string;
  is_active: boolean;
  tipo_usuario?: "COLABORADOR" | "ADMINISTRADOR";
};

type Subcampana = {
  id: number;
  nombre: string;
  codigo: string;
  activo: boolean;
  campana: number;
};

type CampanaPerm = {
  id: number;
  nombre: string;
  codigo: string;
  subcampanas: Subcampana[];
  activo: boolean;
};

type Permiso = {
  id: number;
  usuario: number;
  usuario_email: string;
  subcampana: number | null;
  subcampana_nombre: string | null;
  campana: number | null;
  campana_nombre: string | null;
};

type PermisoElegibilidad = {
  restringido: boolean;
  auto_aprobar: boolean;
  nivel: number | null;
  nivel_nombre: string | null;
  permitidas: number[] | null;
};

type Props = {
  setMsg: (msg: string | null) => void;
};

const PAGE_SIZE_CAMPANAS = 6;

export default function PermisosSection({ setMsg }: Props) {
  // ---------------------------------------------------------
  // USUARIOS 
  // ---------------------------------------------------------

  const [usuarios, setUsuarios] = useState<Usuario[]>([]);
  const [cargandoUsuarios, setCargandoUsuarios] = useState(false);

  const [selectedUsuarioId, setSelectedUsuarioId] = useState<number | "">("");

  const [filtroUsuarioPerm, setFiltroUsuarioPerm] = useState("");

  // ---------------------------------------------------------
  // CAMPAÑAS
  // ---------------------------------------------------------

  const [campanas, setCampanas] = useState<CampanaPerm[]>([]);
  const [cargandoCampanas, setCargandoCampanas] = useState(false);

  const [filtroCampana, setFiltroCampana] = useState("");

  const [expandidas, setExpandidas] = useState<Set<number>>(new Set());

  const [pagePermisosCampanas, setPagePermisosCampanas] = useState(1);

  // ---------------------------------------------------------
  // PERMISOS
  // ---------------------------------------------------------

  const [permisos, setPermisos] = useState<Permiso[]>([]);
  const [cargandoPermisos, setCargandoPermisos] = useState(false);
  const [buscandoPermisos, setBuscandoPermisos] = useState(false);

  const [elegibilidad, setElegibilidad] =
    useState<PermisoElegibilidad | null>(null);
  const [cargandoElegibilidad, setCargandoElegibilidad] = useState(false);

  // ---------------------------------------------------------
  // CARGAR USUARIOS
  // ---------------------------------------------------------

  const cargarUsuarios = async () => {
    setCargandoUsuarios(true);

    try {
      const data = await apiFetch<
        Usuario[] | { results: Usuario[] }
      >("/api/usuarios/usuarios/");

      const arr = Array.isArray(data)
        ? data
        : (data as any).results ?? [];

      setUsuarios(arr);
    } catch (e) {
      console.error("Error cargando usuarios:", e);
      setUsuarios([]);
      setMsg(`Error cargando usuarios: ${(e as Error).message}`);
    } finally {
      setCargandoUsuarios(false);
    }
  };

  // ---------------------------------------------------------
  // CARGAR CAMPAÑAS
  // ---------------------------------------------------------

  const cargarCampanas = async () => {
    setCargandoCampanas(true);

    try {
      const data = await apiFetch<
        CampanaPerm[] | { results: CampanaPerm[] }
      >("/api/campanas/campanas/");

      const arr = Array.isArray(data)
        ? data
        : (data as any).results ?? [];

      setCampanas(arr);
    } catch (e) {
      console.error("Error cargando campañas:", e);
      setCampanas([]);
      setMsg(`Error cargando campañas: ${(e as Error).message}`);
    } finally {
      setCargandoCampanas(false);
    }
  };

  // ---------------------------------------------------------
  // CARGAR PERMISOS DEL USUARIO
  // ---------------------------------------------------------

  const cargarPermisos = async (usuarioId: number) => {
    setBuscandoPermisos(true);

    try {
      const data = await apiFetch<
        Permiso[] | { results: Permiso[] }
      >(`/api/campanas/permisos/?usuario=${usuarioId}`);

      const arr = Array.isArray(data)
        ? data
        : (data as any).results ?? [];

      setPermisos(arr);
    } catch (e) {
      console.error("Error cargando permisos:", e);
      setMsg(`Error cargando permisos: ${(e as Error).message}`);
      setPermisos([]);
    } finally {
      setBuscandoPermisos(false);
    }
  };

  // ---------------------------------------------------------
  // CARGAR ELEGIBILIDAD DE SUBCAMPAÑAS
  // ---------------------------------------------------------

  const cargarElegibilidad = async (usuarioId: number) => {
    setCargandoElegibilidad(true);

    try {
      const data = await apiFetch<PermisoElegibilidad>(
        `/api/campanas/permisos/elegibles/?usuario=${usuarioId}`
      );

      setElegibilidad(data);
    } catch (e) {
      console.error("Error cargando elegibilidad:", e);
      setElegibilidad(null);
    } finally {
      setCargandoElegibilidad(false);
    }
  };

  // ---------------------------------------------------------
  // CARGA INICIAL
  // ---------------------------------------------------------

  useEffect(() => {
    cargarUsuarios();
    cargarCampanas();
  }, []);

  // ---------------------------------------------------------
  // CAMBIO DE USUARIO
  // ---------------------------------------------------------

  useEffect(() => {
    setExpandidas(new Set());
    setPagePermisosCampanas(1);

    if (selectedUsuarioId !== "") {
      cargarPermisos(Number(selectedUsuarioId));
      cargarElegibilidad(Number(selectedUsuarioId));
    } else {
      setPermisos([]);
      setElegibilidad(null);
    }
  }, [selectedUsuarioId]);

  // ---------------------------------------------------------
  // USUARIOS
  // ---------------------------------------------------------

  const usuariosFiltrados = usuarios.filter((u) => {
    if (!filtroUsuarioPerm) return true;

    const q = filtroUsuarioPerm.toLowerCase();

    return (
      u.email.toLowerCase().includes(q) ||
      `${u.nombres} ${u.apellidos}`
        .toLowerCase()
        .includes(q) ||
      (u.codigo ?? "").toLowerCase().includes(q)
    );
  });

  const usuarioSeleccionado = usuarios.find(
    (u) => u.id === selectedUsuarioId
  );

  // ---------------------------------------------------------
  // PERMISOS → IDS DE SUBCAMPAÑAS
  // ---------------------------------------------------------

  const permisosSubcampanaIds = new Set(
    permisos
      .filter((p) => p.subcampana != null)
      .map((p) => p.subcampana as number)
  );

  // ---------------------------------------------------------
  // RESTRICCIÓN POR APROBADOR SUPERIOR
  // ---------------------------------------------------------

  const estaBloqueada = (subcampanaId: number) => {
    if (!elegibilidad?.restringido) return false;

    const permitidas = elegibilidad.permitidas ?? [];

    return !permitidas.includes(subcampanaId);
  };

  // ---------------------------------------------------------
  // FILTRO DE CAMPAÑAS
  // ---------------------------------------------------------

  const campanasFiltradas = campanas.filter((camp) => {
    if (!filtroCampana) {
      return true;
    }

    const q = filtroCampana.toLowerCase();

    return (
      camp.nombre.toLowerCase().includes(q) ||
      camp.codigo.toLowerCase().includes(q) ||
      camp.subcampanas.some(
        (sub) =>
          sub.nombre.toLowerCase().includes(q) ||
          sub.codigo.toLowerCase().includes(q)
      )
    );
  });

  // ---------------------------------------------------------
  // PAGINACIÓN
  // ---------------------------------------------------------

  const totalPagesPermisos = Math.max(
    1,
    Math.ceil(
      campanasFiltradas.length / PAGE_SIZE_CAMPANAS
    )
  );

  const campanasPaginadasPermisos =
    campanasFiltradas.slice(
      (pagePermisosCampanas - 1) *
      PAGE_SIZE_CAMPANAS,
      pagePermisosCampanas *
      PAGE_SIZE_CAMPANAS
    );

  useEffect(() => {
    setPagePermisosCampanas(1);
  }, [
    filtroCampana,
    selectedUsuarioId,
  ]);

  useEffect(() => {
    if (
      pagePermisosCampanas >
      totalPagesPermisos
    ) {
      setPagePermisosCampanas(1);
    }
  }, [
    totalPagesPermisos,
    pagePermisosCampanas,
  ]);

  // ---------------------------------------------------------
  // ACORDEÓN
  // ---------------------------------------------------------

  const toggleCampana = (id: number) => {
    setExpandidas((prev) => {
      const next = new Set(prev);

      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }

      return next;
    });
  };

  const expandirTodas = () => {
    setExpandidas(
      new Set(
        campanasPaginadasPermisos.map(
          (c) => c.id
        )
      )
    );
  };

  const colapsarTodas = () => {
    setExpandidas(new Set());
  };

  // ---------------------------------------------------------
  // AUTO-EXPANDIR AL BUSCAR
  // ---------------------------------------------------------

  useEffect(() => {
    if (filtroCampana.trim()) {
      setExpandidas(
        new Set(
          campanasPaginadasPermisos.map(
            (c) => c.id
          )
        )
      );
    }
  }, [
    filtroCampana,
    pagePermisosCampanas,
  ]);

  // ---------------------------------------------------------
  // TOGGLE PERMISO
  // ---------------------------------------------------------

  const togglePermiso = async (
    subcampanaId: number,
    checked: boolean
  ) => {
    if (selectedUsuarioId === "") {
      setMsg(
        "Error: selecciona un usuario primero"
      );
      return;
    }

    if (checked && estaBloqueada(subcampanaId)) {
      setMsg(
        "No puedes otorgar esta subcampaña: no hay un superior con permiso a ella y con Aprobación como superior."
      );
      return;
    }

    const usuarioId = Number(
      selectedUsuarioId
    );

    setCargandoPermisos(true);

    try {
      if (checked) {
        await apiFetch(
          "/api/campanas/permisos/",
          {
            method: "POST",
            body: JSON.stringify({
              usuario: usuarioId,
              subcampana: subcampanaId,
            }),
          }
        );

        setMsg("Permiso otorgado");
      } else {
        const perm = permisos.find(
          (p) =>
            p.subcampana === subcampanaId
        );

        if (!perm) {
          setMsg(
            "Error: permiso no encontrado"
          );
          return;
        }

        await apiFetch(
          `/api/campanas/permisos/${perm.id}/`,
          {
            method: "DELETE",
          }
        );

        setMsg("Permiso revocado");
      }

      await cargarPermisos(usuarioId);
    } catch (e) {
      setMsg(
        `Error: ${(e as Error).message}`
      );
    } finally {
      setCargandoPermisos(false);
    }
  };

  // ---------------------------------------------------------
  // RENDER
  // ---------------------------------------------------------

  return (
    <div className={styles.container}>
      <div className={styles.card}>
        <h3 className={styles.cardTitle}>
          Permisos: Usuario → Subcampañas
        </h3>

        <p className={styles.permisosDesc}>
          Selecciona un usuario y marca las
          subcampañas a las que tendrà permiso de realizar, recibir o aprobar solicitudes
        </p>

        {/* ------------------------------------------------ */}
        {/* SELECCIÓN DE USUARIO                            */}
        {/* ------------------------------------------------ */}

        <div className={styles.permisosHeader}>
          <label className={styles.permisosField}>

            <div
              className={styles.permisosFieldSmall}
              style={{ position: "relative" }}
            >
              <input
                placeholder="Filtrar usuario por email/nombre/codigo"
                value={filtroUsuarioPerm}
                onChange={(e) =>
                  setFiltroUsuarioPerm(
                    e.target.value
                  )
                }
                className={styles.input}
                style={{ fontSize: 12 }}
              />

              {filtroUsuarioPerm &&
                usuariosFiltrados.length > 0 && (
                  <div
                    className={
                      styles.clienteDropdown
                    }
                  >
                    {usuariosFiltrados
                      .slice(0, 8)
                      .map((c) => (
                        <div
                          key={c.id}
                          onClick={() => {
                            setSelectedUsuarioId(
                              c.id
                            );
                            setFiltroUsuarioPerm(
                              ""
                            );
                          }}
                          className={`${styles.clienteOption} ${selectedUsuarioId ===
                            c.id
                            ? styles.clienteOptionActive
                            : ""
                            }`}
                        >
                          <span
                            style={{
                              fontFamily:
                                "monospace",
                              fontWeight: 700,
                            }}
                          >
                            {c.codigo ?? c.id}
                          </span>{" "}
                          — {c.email} (
                          {c.nombres}{" "}
                          {c.apellidos})
                        </div>
                      ))}
                  </div>
                )}
            </div>

            {selectedUsuarioId !== "" && (
              <span
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 8,
                  flexWrap: "wrap",
                  fontSize: 12,
                  color: "var(--color-text)",
                }}
              >
                <span>
                  Seleccionado:{" "}
                  <strong
                    style={{
                      fontFamily: "monospace",
                    }}
                  >
                    {usuarioSeleccionado?.codigo ??
                      selectedUsuarioId}
                  </strong>{" "}
                  — {usuarioSeleccionado?.email}
                </span>

                <button
                  type="button"
                  onClick={() => {
                    setSelectedUsuarioId("");
                    setFiltroUsuarioPerm("");
                  }}
                  title="Quitar selección"
                  style={{
                    border:
                      "1px solid var(--color-border)",
                    background: "var(--color-background)",
                    borderRadius: 6,
                    padding: "2px 8px",
                    fontSize: 11,
                    cursor: "pointer",
                    color: "var(--color-danger)",
                  }}
                >
                  ✕ Quitar selección
                </button>
              </span>
            )}
          </label>

          {/* ------------------------------------------------ */}
          {/* FILTROS DE CAMPAÑAS                             */}
          {/* ------------------------------------------------ */}

          <div className={styles.permisosField}>
            <input
              placeholder="Buscar campaña o subcampaña..."
              value={filtroCampana}
              onChange={(e) =>
                setFiltroCampana(
                  e.target.value
                )
              }
              className={styles.input}
            />

            {selectedUsuarioId !== "" && (
              <div
                className={`${styles.permisosStatus} ${buscandoPermisos
                  ? styles.permisosStatusLoading
                  : styles.permisosStatusOk
                  }`}
              >
                {buscandoPermisos
                  ? "Cargando permisos..."
                  : `${permisos.length} subcampaña(s) permitida(s) para este usuario`}

                {cargandoPermisos &&
                  " — actualizando..."}
              </div>
            )}
          </div>
        </div>

        {selectedUsuarioId !== "" && elegibilidad && (
          <div
            style={{
              marginTop: 10,
              padding: "8px 10px",
              borderRadius: 8,
              border: `1px solid ${
                elegibilidad.restringido
                  ? "var(--color-danger)"
                  : "var(--color-border)"
              }`,
              background: "var(--color-background)",
              fontSize: 12,
              color: "var(--color-text-secondary)",
            }}
          >
            {elegibilidad.restringido
              ? "Solo puedes otorgar subcampañas donde exista un usuario de nivel superior con permiso a esa subcampaña y con Aprobación como superior. Las demás aparecen bloqueadas."
              : elegibilidad.auto_aprobar
                ? `El nivel ${elegibilidad.nivel_nombre ?? ""} tiene autoaprobación: sin restricción de subcampañas.`
                : "Sin restricción de subcampañas para este usuario."}
            {cargandoElegibilidad && " (actualizando...)"}
          </div>
        )}

        {/* ------------------------------------------------ */}
        {/* RESUMEN DE PERMISOS                             */}
        {/* ------------------------------------------------ */}

        {selectedUsuarioId !== "" &&
          permisos.length > 0 && (
            <div
              className={styles.resumenCard}
            >
              <h4
                className={styles.resumenTitle}
              >
                Resumen — subcampañas permitidas (
                {permisos.length})
              </h4>

              <div className={styles.chips}>
                {permisos.map((p) => (
                  <span
                    key={p.id}
                    className={styles.chip}
                  >
                    <span
                      style={{
                        fontWeight: 600,
                      }}
                    >
                      {p.subcampana_nombre ??
                        p.subcampana}
                    </span>

                    <span
                      style={{
                        fontFamily: "monospace",
                        color: "var(--color-text-secondary)",
                      }}
                    >
                      ({p.subcampana})
                    </span>

                    <button
                      type="button"
                      onClick={async () => {
                        setCargandoPermisos(
                          true
                        );

                        try {
                          await apiFetch(
                            `/api/campanas/permisos/${p.id}/`,
                            {
                              method: "DELETE",
                            }
                          );

                          setMsg(
                            "Permiso revocado"
                          );

                          await cargarPermisos(
                            Number(
                              selectedUsuarioId
                            )
                          );
                        } catch (e) {
                          setMsg(
                            `Error: ${(e as Error)
                              .message
                            }`
                          );
                        } finally {
                          setCargandoPermisos(
                            false
                          );
                        }
                      }}
                      className={
                        styles.chipRemove
                      }
                    >
                      ✕
                    </button>
                  </span>
                ))}
              </div>
            </div>
          )}

        {/* ------------------------------------------------ */}
        {/* CAMPAÑAS                                        */}
        {/* ------------------------------------------------ */}

        {selectedUsuarioId === "" ? (
          <div
            style={{
              fontSize: 13,
              color: "var(--color-text-secondary)",
              marginTop: 16,
            }}
          >
            Selecciona un usuario para gestionar
            sus permisos.
          </div>
        ) : (
          <>
            {cargandoUsuarios ||
              cargandoCampanas ? (
              <div
                style={{
                  fontSize: 13,
                  color: "var(--color-text-secondary)",
                  marginTop: 16,
                }}
              >
                Cargando información...
              </div>
            ) : (
              <>
                {campanasFiltradas.length >
                  PAGE_SIZE_CAMPANAS && (
                    <div
                      style={{
                        fontSize: 12,
                        color: "var(--color-text-secondary)",
                        marginBottom: 6,
                      }}
                    >
                      {campanasFiltradas.length}{" "}
                      campaña(s) · Página{" "}
                      {pagePermisosCampanas} de{" "}
                      {totalPagesPermisos}
                    </div>
                  )}

                {campanasFiltradas.length > 1 && (
                  <div
                    className={
                      styles.accordionActions
                    }
                  >
                    <button
                      type="button"
                      onClick={expandirTodas}
                      className={styles.linkBtn}
                    >
                      Expandir todo
                    </button>

                    <button
                      type="button"
                      onClick={colapsarTodas}
                      className={styles.linkBtn}
                    >
                      Colapsar todo
                    </button>
                  </div>
                )}

                <div
                  className={
                    styles.campanasList
                  }
                >
                  {campanasFiltradas.length ===
                    0 ? (
                    <div
                      style={{
                        fontSize: 13,
                        color: "var(--color-text-secondary)",
                      }}
                    >
                      No hay campañas que coincidan.
                    </div>
                  ) : (
                    campanasPaginadasPermisos.map(
                      (camp) => {
                        const abierta =
                          expandidas.has(
                            camp.id
                          );

                        const permitidas =
                          camp.subcampanas.filter(
                            (sub) =>
                              permisosSubcampanaIds.has(
                                sub.id
                              )
                          ).length;

                        return (
                          <CampanaAccordion
                            key={camp.id}
                            campana={camp}
                            abierta={abierta}
                            onToggle={() =>
                              toggleCampana(
                                camp.id
                              )
                            }
                            showSubCount={false}
                            headerRight={
                              <span
                                className={
                                  styles.campanaCount
                                }
                              >
                                {permitidas}/
                                {
                                  camp
                                    .subcampanas
                                    .length
                                }{" "}
                                permitidas
                              </span>
                            }
                          >
                            <div
                              className={
                                styles.subcampanasGrid
                              }
                            >
                              {camp
                                .subcampanas
                                .length === 0 ? (
                                <span
                                  style={{
                                    fontSize: 12,
                                    color:
                                      "var(--color-text-secondary)",
                                  }}
                                >
                                  Sin
                                  subcampañas
                                </span>
                              ) : (
                                camp.subcampanas.map(
                                  (sub) => {
                                    const checked =
                                      permisosSubcampanaIds.has(
                                        sub.id
                                      );
                                    const bloqueada =
                                      estaBloqueada(
                                        sub.id
                                      );
                                    const deshabilitada =
                                      cargandoPermisos ||
                                      !sub.activo ||
                                      (bloqueada &&
                                        !checked);

                                    return (
                                      <label
                                        key={
                                          sub.id
                                        }
                                        title={
                                          bloqueada &&
                                          !checked
                                            ? "No hay un usuario de nivel superior con permiso a esta subcampaña y con Aprobación como superior."
                                            : undefined
                                        }
                                        className={`${styles.subLabel
                                          } ${checked
                                            ? styles.subLabelChecked
                                            : ""
                                          } ${deshabilitada
                                            ? styles.subLabelDisabled
                                            : ""
                                          }`}
                                        style={{
                                          opacity: !sub.activo
                                            ? 0.6
                                            : bloqueada &&
                                                !checked
                                              ? 0.45
                                              : 1,
                                          cursor:
                                            bloqueada &&
                                            !checked
                                              ? "not-allowed"
                                              : undefined,
                                        }}
                                      >
                                        <input
                                          type="checkbox"
                                          checked={
                                            checked
                                          }
                                          disabled={
                                            deshabilitada
                                          }
                                          onChange={(
                                            e
                                          ) =>
                                            togglePermiso(
                                              sub.id,
                                              e.target
                                                .checked
                                            )
                                          }
                                          style={{
                                            width: 16,
                                            height: 16,
                                            accentColor:
                                              "white",
                                          }}
                                        />

                                        <div
                                          className={
                                            styles.subInfo
                                          }
                                        >
                                          <div
                                            className={
                                              styles.subName
                                            }
                                          >
                                            {
                                              sub.nombre
                                            }
                                          </div>

                                          <div
                                            className={
                                              styles.subCode
                                            }
                                          >
                                            {
                                              sub.codigo
                                            }
                                          </div>
                                        </div>

                                        {/*{checked && (
                                          <span
                                            className={
                                              styles.subBadge
                                            }
                                          >
                                            permitida
                                          </span>
                                        )}*/}
                                      </label>
                                    );
                                  }
                                )
                              )}
                            </div>
                          </CampanaAccordion>
                        );
                      }
                    )
                  )}
                </div>

                <Pagination
                  page={
                    pagePermisosCampanas
                  }
                  totalPages={
                    totalPagesPermisos
                  }
                  totalItems={
                    campanasFiltradas.length
                  }
                  pageSize={
                    PAGE_SIZE_CAMPANAS
                  }
                  onPageChange={
                    setPagePermisosCampanas
                  }
                />
              </>
            )}
          </>
        )}
      </div>
    </div>
  );
}