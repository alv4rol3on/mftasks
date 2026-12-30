from django.db import migrations


def _tablas(schema_editor):
    return set(schema_editor.connection.introspection.table_names())


def _columnas(schema_editor, tabla):
    with schema_editor.connection.cursor() as cursor:
        return {
            columna.name
            for columna in schema_editor.connection.introspection.get_table_description(
                cursor, tabla
            )
        }


def sincronizar_esquema_usuarios(apps, schema_editor):
    """Reconcilia la BD con el esquema de usuarios del código actual.

    Algunas bases pueden venir de una versión divergente donde existía
    ``usuarios_user.nivel_id`` en lugar de ``usuarios_usernivel``, no existía
    ``usuarios_equipo.nivel_id`` y faltaba ``usuarios_disponibilidadusuario``.
    """
    tablas = _tablas(schema_editor)
    connection = schema_editor.connection

    UserNivel = apps.get_model("usuarios", "UserNivel")
    DisponibilidadUsuario = apps.get_model("usuarios", "DisponibilidadUsuario")
    Equipo = apps.get_model("usuarios", "Equipo")

    if UserNivel._meta.db_table not in tablas:
        schema_editor.create_model(UserNivel)

        if "usuarios_user" in tablas and "nivel_id" in _columnas(
            schema_editor, "usuarios_user"
        ):
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO usuarios_usernivel (usuario_id, nivel_id)
                    SELECT u.id, u.nivel_id
                    FROM usuarios_user u
                    WHERE u.nivel_id IS NOT NULL
                      AND EXISTS (
                          SELECT 1 FROM usuarios_nivel n WHERE n.id = u.nivel_id
                      )
                      AND NOT EXISTS (
                          SELECT 1 FROM usuarios_usernivel un
                          WHERE un.usuario_id = u.id
                            AND un.nivel_id = u.nivel_id
                      )
                    """
                )

    if DisponibilidadUsuario._meta.db_table not in tablas:
        schema_editor.create_model(DisponibilidadUsuario)

    if "usuarios_equipo" in tablas:
        if "nivel_id" not in _columnas(schema_editor, "usuarios_equipo"):
            schema_editor.add_field(Equipo, Equipo._meta.get_field("nivel"))

        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE usuarios_equipo
                SET nivel_id = (
                    SELECT un.nivel_id
                    FROM usuarios_usernivel un
                    WHERE un.usuario_id = usuarios_equipo.lider_id
                    ORDER BY un.id
                    LIMIT 1
                )
                WHERE nivel_id IS NULL
                  AND EXISTS (
                      SELECT 1 FROM usuarios_usernivel un
                      WHERE un.usuario_id = usuarios_equipo.lider_id
                  )
                """
            )


class Migration(migrations.Migration):

    dependencies = [
        ("usuarios", "0048_nivel_ver_solicitudes_como_superior"),
    ]

    operations = [
        migrations.RunPython(
            sincronizar_esquema_usuarios,
            migrations.RunPython.noop,
        ),
    ]
