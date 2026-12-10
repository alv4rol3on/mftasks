from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import (
    User,
    Nivel,
    UserNivel,
    Equipo,
    EquipoMiembro,
    PreferenciaNotificacion,
)

class UserNivelInline(admin.TabularInline):
    model = UserNivel
    extra = 1

class EquipoMiembroInline(admin.TabularInline):
    model = EquipoMiembro
    extra = 1
    autocomplete_fields = ("usuario",)

class PreferenciaNotificacionInline(admin.StackedInline):
        model = PreferenciaNotificacion
        extra = 0
        max_num = 1
        can_delete = False

        readonly_fields = (
            "fecha_actualizacion",
        )

        fieldsets = (
            (
                "Configuración general",
                {
                    "fields": (
                        "recibir_correos",
                        "fecha_actualizacion",
                    )
                },
            ),
            (
                "Notificaciones para clientes",
                {
                    "fields": (
                        "cliente_solicitud_creada",
                        "cliente_solicitud_resuelta",
                        "cliente_solicitud_standby",
                        "cliente_solicitud_reanudada",
                        "cliente_solicitud_solucionada",
                    )
                },
            ),
            (
                "Notificaciones para el equipo",
                {
                    "fields": (
                        "equipo_nueva_solicitud",
                        "equipo_pendiente_revision",
                        "equipo_alerta_diaria",
                        "equipo_hora_alerta_diaria",
                    )
                },
            ),
        )

@admin.register(User)
class UserAdmin(BaseUserAdmin):

    ordering = ("email",)

    list_display = (
        "codigo",
        "email",
        "nombres",
        "apellidos",
        "dni",
        "cargo",
        "tipo_usuario",
        "is_active",
        "is_staff",
    )

    inlines = (
        PreferenciaNotificacionInline,
        UserNivelInline,
    )

    list_filter = (
        "is_active",
        "is_staff",
        "is_superuser",
        "tipo_usuario",
    )

    search_fields = (
        "codigo",
        "email",
        "nombres",
        "apellidos",
    )

    readonly_fields = (
        "codigo",
        "fecha_creacion",
        "last_login",
    )

    fieldsets = (
        (
            "Información personal",
            {
                "fields": (
                    "email",
                    "nombres",
                    "apellidos",
                    "dni",
                    "cargo",
                    "azure_id",
                )
            },
        ),
        (
            "Permisos",
            {
                "fields": (
                    "tipo_usuario",
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        (
            "Fechas",
            {
                "fields": (
                    "last_login",
                    "fecha_creacion",
                )
            },
        )

        
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "nombres",
                    "apellidos",
                    "dni",
                    "cargo",
                    "tipo_usuario",
                    "password1",
                    "password2",
                    "is_staff",
                    "is_superuser",
                ),
            },
        ),
    )


@admin.register(Nivel)
class NivelAdmin(admin.ModelAdmin):

    list_display = (
        "nombre",
        "superior",
        "puede_liderar",
        "auto_aprobar",
        "puede_aprobar_superior",
        "puede_crear_solicitudes",
        "es_sistema",
        "color",
        "activo",
    )

    list_filter = (
        "activo",
        "puede_liderar",
        "auto_aprobar",
        "puede_aprobar_superior",
        "puede_crear_solicitudes",
        "es_sistema",
    )

    search_fields = (
        "nombre",
    )

    readonly_fields = (
        "nombre",
    )

    autocomplete_fields = (
        "superior",
    )

    list_select_related = (
        "superior",
    )

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        from .jerarquia import renumerar_niveles

        renumerar_niveles()

    def delete_model(self, request, obj):
        from .jerarquia import eliminar_nivel

        eliminar_nivel(obj)


@admin.register(UserNivel)
class UserNivelAdmin(admin.ModelAdmin):

    list_display = (
        "usuario",
        "nivel",
    )

    list_filter = (
        "nivel",
    )

    autocomplete_fields = (
        "usuario",
        "nivel",
    )


@admin.register(Equipo)
class EquipoAdmin(admin.ModelAdmin):

    list_display = (
        "nombre",
        "nivel",
        "incluye_superiores",
        "incluye_inferiores",
        "incluye_mismo_nivel",
        "solo_inferiores_directos",
        "lider",
        "activo",
        "fecha_creacion",
    )

    list_filter = (
        "activo",
        "incluye_superiores",
        "incluye_inferiores",
        "incluye_mismo_nivel",
        "solo_inferiores_directos",
        "nivel",
    )

    search_fields = (
        "nombre",
        "lider__nombres",
        "lider__apellidos",
        "lider__email",
    )

    autocomplete_fields = (
        "lider",
        "nivel",
    )

    list_select_related = (
        "lider",
        "nivel",
    )

    inlines = [
        EquipoMiembroInline,
    ]

@admin.register(EquipoMiembro)
class EquipoMiembroAdmin(admin.ModelAdmin):

    list_display = (
        "equipo",
        "usuario",
        "rol_en_equipo",
        "estado",
        "fecha_ingreso",
    )

    list_filter = (
        "equipo",
        "rol_en_equipo",
        "estado",
    )

    search_fields = (
        "equipo__nombre",
        "usuario__nombres",
        "usuario__apellidos",
        "usuario__email",
    )

    autocomplete_fields = (
        "equipo",
        "usuario",
    )

@admin.register(PreferenciaNotificacion)
class PreferenciaNotificacionAdmin(admin.ModelAdmin):
    list_display = (
        "usuario",
        "recibir_correos",
        "equipo_nueva_solicitud",
        "equipo_pendiente_revision",
        "equipo_alerta_diaria",
        "equipo_hora_alerta_diaria",
        "fecha_actualizacion",
    )

    list_filter = (
        "recibir_correos",
        "cliente_solicitud_creada",
        "cliente_solicitud_resuelta",
        "cliente_solicitud_standby",
        "cliente_solicitud_reanudada",
        "cliente_solicitud_solucionada",
        "equipo_nueva_solicitud",
        "equipo_pendiente_revision",
        "equipo_alerta_diaria",
    )

    search_fields = (
        "usuario__email",
        "usuario__nombres",
        "usuario__apellidos",
    )

    readonly_fields = (
        "fecha_actualizacion",
    )

    list_select_related = (
        "usuario",
    )

    fieldsets = (
        (
            "Usuario",
            {
                "fields": (
                    "usuario",
                    "recibir_correos",
                    "fecha_actualizacion",
                )
            },
        ),
        (
            "Notificaciones para clientes",
            {
                "fields": (
                    "cliente_solicitud_creada",
                    "cliente_solicitud_resuelta",
                    "cliente_solicitud_standby",
                    "cliente_solicitud_reanudada",
                    "cliente_solicitud_solucionada",
                )
            },
        ),
        (
            "Notificaciones para el equipo",
            {
                "fields": (
                    "equipo_nueva_solicitud",
                    "equipo_pendiente_revision",
                    "equipo_alerta_diaria",
                    "equipo_hora_alerta_diaria",
                )
            },
        ),
    )

    ordering = (
        "usuario__email",
    )

    