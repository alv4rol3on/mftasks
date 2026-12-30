from django.db import migrations


def _tablas(schema_editor):
    return set(schema_editor.connection.introspection.table_names())


def _liberar_indices_legacy(schema_editor, tabla_legacy):
    """Libera nombres de índices explícitos que colisionan con las tablas nuevas."""
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            f"""
            SELECT name
            FROM sqlite_master
            WHERE type = 'index'
              AND tbl_name = '{tabla_legacy}'
              AND name NOT LIKE 'sqlite_autoindex_%'
            """
        )
        nombres = [fila[0] for fila in cursor.fetchall()]
        for nombre in nombres:
            cursor.execute(f'DROP INDEX IF EXISTS "{nombre}"')


def sincronizar_esquema_entidades(apps, schema_editor):
    """Reconcilia las tablas legacy ``entidades_*`` con los db_table actuales.

    El código actual usa ``clientes_entidad``, ``campanas_campana``,
    ``campanas_subcampana`` y ``campanas_permisocampana``. Algunas bases pueden
    conservar las tablas antiguas ``entidades_*`` con los mismos datos.
    """
    tablas = _tablas(schema_editor)
    connection = schema_editor.connection

    Entidad = apps.get_model("entidades", "Entidad")
    Campana = apps.get_model("entidades", "Campana")
    SubCampana = apps.get_model("entidades", "SubCampana")
    PermisoCampana = apps.get_model("entidades", "PermisoCampana")

    if Entidad._meta.db_table not in tablas:
        if "entidades_entidad" in tablas:
            _liberar_indices_legacy(schema_editor, "entidades_entidad")
        schema_editor.create_model(Entidad)
        if "entidades_entidad" in tablas:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT OR IGNORE INTO clientes_entidad (
                        id, nombre, razon_social, ruc, correo, telefono,
                        direccion, activo, eliminado, fecha_eliminacion,
                        eliminado_por_id, fecha_creacion
                    )
                    SELECT
                        id, nombre, razon_social, ruc, correo, telefono,
                        direccion, activo, eliminado, fecha_eliminacion,
                        eliminado_por_id, fecha_creacion
                    FROM entidades_entidad
                    """
                )

    if Campana._meta.db_table not in tablas:
        if "entidades_campana" in tablas:
            _liberar_indices_legacy(schema_editor, "entidades_campana")
        schema_editor.create_model(Campana)
        if "entidades_campana" in tablas and "clientes_entidad" in _tablas(
            schema_editor
        ):
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT OR IGNORE INTO campanas_campana (
                        id, entidad_id, nombre, codigo, activo, eliminado,
                        fecha_eliminacion, eliminado_por_id, fecha_creacion
                    )
                    SELECT
                        id, entidad_id, nombre, codigo, activo, eliminado,
                        fecha_eliminacion, eliminado_por_id, fecha_creacion
                    FROM entidades_campana
                    """
                )

    if SubCampana._meta.db_table not in tablas:
        if "entidades_subcampana" in tablas:
            _liberar_indices_legacy(schema_editor, "entidades_subcampana")
        schema_editor.create_model(SubCampana)
        if "entidades_subcampana" in tablas and "campanas_campana" in _tablas(
            schema_editor
        ):
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT OR IGNORE INTO campanas_subcampana (
                        id, campana_id, nombre, codigo, activo, eliminado,
                        fecha_eliminacion, eliminado_por_id, fecha_creacion
                    )
                    SELECT
                        id, campana_id, nombre, codigo, activo, eliminado,
                        fecha_eliminacion, eliminado_por_id, fecha_creacion
                    FROM entidades_subcampana
                    """
                )

    if PermisoCampana._meta.db_table not in tablas:
        for legacy in ("entidades_permisocampana", "entidades_permisosubcampana"):
            if legacy in tablas:
                _liberar_indices_legacy(schema_editor, legacy)
        schema_editor.create_model(PermisoCampana)
        with connection.cursor() as cursor:
            if "entidades_permisosubcampana" in tablas:
                cursor.execute(
                    """
                    INSERT OR IGNORE INTO campanas_permisocampana (
                        usuario_id, campana_id, subcampana_id, fecha_otorgado
                    )
                    SELECT usuario_id, NULL, subcampana_id, fecha_otorgado
                    FROM entidades_permisosubcampana
                    WHERE usuario_id IS NOT NULL
                      AND subcampana_id IS NOT NULL
                    """
                )
            if "entidades_permisocampana" in tablas:
                cursor.execute(
                    """
                    INSERT OR IGNORE INTO campanas_permisocampana (
                        usuario_id, campana_id, subcampana_id, fecha_otorgado
                    )
                    SELECT usuario_id, campana_id, NULL, fecha_otorgado
                    FROM entidades_permisocampana
                    WHERE usuario_id IS NOT NULL
                      AND campana_id IS NOT NULL
                    """
                )


class Migration(migrations.Migration):

    dependencies = [
        ("entidades", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(
            sincronizar_esquema_entidades,
            migrations.RunPython.noop,
        ),
    ]
