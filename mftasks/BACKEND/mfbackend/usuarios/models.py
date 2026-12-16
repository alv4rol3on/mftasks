from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Q, UniqueConstraint, CheckConstraint
from django.db.models.functions import Lower
from django.conf import settings
from datetime import time
from django.core.validators import RegexValidator


from .managers import UserManager


class TipoUsuario(models.TextChoices):
    """Comportamiento general y navegación del usuario.

    Solo COLABORADOR requiere un Nivel. ADMINISTRADOR usa el nivel de sistema.
    """

    COLABORADOR = "COLABORADOR", "Colaborador"
    ADMINISTRADOR = "ADMINISTRADOR", "Administrador"


class User(AbstractUser):
    username = None

    dni = models.CharField(
        max_length=8,
        unique=True,
        blank=False,
        null=True,
        validators=[
            RegexValidator(
                regex=r"^\d{8}$",
                message="El DNI debe contener exactamente 8 números.",
            )
        ],
    )

    email = models.EmailField(unique=True)

    

    tipo_usuario = models.CharField(
        max_length=20,
        choices=TipoUsuario.choices,
        default=TipoUsuario.COLABORADOR,
        db_index=True,
    )

    nombres = models.CharField(max_length=150)
    apellidos = models.CharField(max_length=150)

    azure_id = models.CharField(
        max_length=255,
        unique=True,
        null=True,
        blank=True
    )

    cargo = models.CharField(
        max_length=100,
        blank=True
    )

    descripcion_cargo = models.TextField(blank=True)

    telefono = models.CharField(max_length=20, blank=True)

    codigo = models.CharField(max_length=20, unique=True, blank=True, null=True, db_index=True)

    fecha_creacion = models.DateTimeField(auto_now_add=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    def save(self, *args, **kwargs):
        if not self.codigo:
            import random
            from django.utils import timezone
            base_date = self.fecha_creacion if self.fecha_creacion and hasattr(self.fecha_creacion, "strftime") else timezone.now()
            try:
                prefix = f"MFS-{base_date.strftime('%Y%m%d')}"
            except Exception:
                prefix = f"MFS-{timezone.now().strftime('%Y%m%d')}"
            for _ in range(5):
                candidate = f"{prefix}-{random.randint(10000, 99999)}"
                if not User.objects.filter(codigo=candidate).exists():
                    self.codigo = candidate
                    break
            if not self.codigo:
                import uuid
                self.codigo = f"MFS-{uuid.uuid4().hex[:5].upper()}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.nombres} {self.apellidos} [{self.codigo}]" if self.codigo else f"{self.nombres} {self.apellidos}"


class DisponibilidadUsuario(models.Model):
    class Estado(models.TextChoices):
        DISPONIBLE = "DISPONIBLE", "Disponible"
        INDISPONIBLE = "INDISPONIBLE", "Indisponible"

    usuario = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="disponibilidad",
    )

    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.DISPONIBLE,
        db_index=True,
    )

    fecha_inicio = models.DateField(null=True, blank=True)
    fecha_fin = models.DateField(null=True, blank=True)

    motivo = models.CharField(max_length=255, blank=True)

    actualizado_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="disponibilidades_actualizadas",
    )

    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            CheckConstraint(
                check=(
                    Q(fecha_inicio__lte=models.F("fecha_fin"))
                    | Q(fecha_inicio__isnull=True)
                    | Q(fecha_fin__isnull=True)
                ),
                name="chk_disponibilidad_fechas",
            ),
            CheckConstraint(
                check=~Q(estado="INDISPONIBLE") | ~Q(motivo=""),
                name="chk_disponibilidad_motivo",
            ),
        ]
        verbose_name = "Disponibilidad de usuario"
        verbose_name_plural = "Disponibilidades de usuario"

    def esta_disponible(self, fecha=None):
        if self.estado == self.Estado.DISPONIBLE:
            return True

        from django.utils import timezone

        fecha = fecha or timezone.localdate()
        if self.fecha_inicio and fecha < self.fecha_inicio:
            return True
        if self.fecha_fin and fecha > self.fecha_fin:
            return True
        return False

    def __str__(self):
        return f"{self.usuario} - {self.estado}"


class Nivel(models.Model):

    nombre = models.CharField(
        max_length=50,
        unique=True,
        help_text="Etiqueta generada automáticamente como NIVEL {número}.",
    )

    descripcion = models.TextField(blank=True)

    activo = models.BooleanField(default=True)

    es_sistema = models.BooleanField(
        default=False,
        help_text=(
            "Nivel interno (p. ej. Administrador) que no se gestiona desde "
            "la pestaña Niveles."
        ),
    )

    superior = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        related_name="subordinados",
        null=True,
        blank=True,
        help_text=(
            "Nivel superior directo que aprueba las solicitudes de este nivel. "
            "Vacío en el nivel raíz de la organización."
        ),
    )

    puede_liderar = models.BooleanField(
        default=False,
        help_text="Si está activo, los usuarios con este nivel pueden ser líderes de un equipo.",
    )

    auto_aprobar = models.BooleanField(
        default=False,
        help_text=(
            "Si está activo, cuando un usuario de este nivel (superior al del "
            "equipo destino) crea una solicitud, se salta la fase de aprobadores "
            "y pasa directo a revisión del líder."
        ),
    )

    puede_aprobar_superior = models.BooleanField(
        default=True,
        help_text=(
            "Si está activo, los usuarios de este nivel pueden aprobar "
            "solicitudes de equipos cuyo líder tenga un nivel inferior. "
            "No aplica al nivel más bajo (sin niveles inferiores)."
        ),
    )

    puede_crear_solicitudes = models.BooleanField(
        default=False,
        db_index=True,
        help_text=(
            "Permite a los usuarios de este nivel crear solicitudes "
            "y acceder a la pestaña 'Mis solicitudes'."
        ),
    )

    ver_solicitudes_como_superior = models.BooleanField(
        default=False,
        db_index=True,
        help_text=(
            "Permite a los usuarios de este nivel visualizar solicitudes "
            "creadas por usuarios de niveles inferiores."
        ),
    )

    color = models.CharField(
        max_length=7,
        blank=True,
        default="",
        validators=[
            RegexValidator(
                r"^#(?:[0-9a-fA-F]{6})$",
                "Use un color hexadecimal en formato #RRGGBB.",
            )
        ],
        help_text=(
            "Color hexadecimal (#RRGGBB) que heredan los equipos de este nivel "
            "para la barra de su tarjeta. Vacío = neutro."
        ),
    )

    class Meta:
        constraints = [
            UniqueConstraint(Lower("nombre"), name="nivel_nombre_unique_lower"),
        ]

    def save(self, *args, **kwargs):
        # El nombre es una etiqueta derivada. Si aún no se asignó (creación
        # desde la API o admin), se usa un valor temporal único; el viewset
        # ejecuta la renumeración jerárquica al terminar la operación.
        if not self.nombre:
            import uuid

            self.nombre = f"__nivel_tmp_{uuid.uuid4().hex}"
        super().save(*args, **kwargs)

    def __str__(self):
        return self.nombre

    def clean(self):
        from django.core.exceptions import ValidationError

        super().clean()
        if self.pk and self.superior_id == self.pk:
            raise ValidationError(
                {"superior": "Un nivel no puede ser su propio superior."}
            )
        # Detectar ciclos recorriendo la cadena de superiores.
        visitados = set()
        actual = self.superior
        while actual is not None:
            if actual.pk == self.pk:
                raise ValidationError(
                    {
                        "superior": (
                            "La relación de aprobación no puede contener ciclos."
                        )
                    }
                )
            if actual.pk in visitados:
                break
            visitados.add(actual.pk)
            actual = actual.superior


class UserNivel(models.Model):

    usuario = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="niveles"
    )

    nivel = models.ForeignKey(
        Nivel,
        on_delete=models.CASCADE,
        related_name="usuarios"
    )

    class Meta:
        unique_together = ("usuario", "nivel")
        indexes = [
            models.Index(fields=["usuario"]),
            models.Index(fields=["nivel"]),
        ]

    def __str__(self):
        return f"{self.usuario} - {self.nivel}"


class Equipo(models.Model):

    nombre = models.CharField(
        max_length=100,
        unique=True
    )

    lider = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="equipos_liderados"
    )

    nivel = models.ForeignKey(
        Nivel,
        on_delete=models.PROTECT,
        related_name="equipos",
        null=True,
        blank=True,
        help_text="Nivel del líder que determina la cadena de aprobación del equipo.",
    )

    incluye_superiores = models.BooleanField(
        default=False,
        help_text="Admite integrantes de niveles superiores al líder.",
    )

    incluye_inferiores = models.BooleanField(
        default=False,
        help_text="Admite integrantes de cualquier nivel inferior al líder.",
    )

    incluye_mismo_nivel = models.BooleanField(
        default=False,
        help_text="Admite integrantes del mismo nivel que el líder.",
    )

    solo_inferiores_directos = models.BooleanField(
        default=True,
        help_text=(
            "Admite solo integrantes de los niveles inferiores directos del "
            "líder. Es excluyente con las demás opciones."
        ),
    )

    activo = models.BooleanField(default=True)

    fecha_creacion = models.DateTimeField(
        auto_now_add=True
    )

    def __str__(self):
        return self.nombre

    class Meta:
        indexes = [
            models.Index(fields=["lider"]),
            models.Index(fields=["activo"]),
        ]
        constraints = [
            CheckConstraint(
                check=(
                    Q(incluye_superiores=True)
                    | Q(incluye_inferiores=True)
                    | Q(incluye_mismo_nivel=True)
                    | Q(solo_inferiores_directos=True)
                ),
                name="chk_equipo_alcance_al_menos_uno",
            ),
            CheckConstraint(
                check=~(
                    Q(solo_inferiores_directos=True)
                    & (
                        Q(incluye_superiores=True)
                        | Q(incluye_inferiores=True)
                        | Q(incluye_mismo_nivel=True)
                    )
                ),
                name="chk_equipo_alcance_exclusivo",
            ),
        ]

    def save(self, *args, **kwargs):
        from django.db import transaction
        from .jerarquia import nivel_efectivo

        is_new = self._state.adding
        old_lider_id = None
        if not is_new:
            try:
                old = Equipo.objects.only("lider_id").get(pk=self.pk)
                old_lider_id = old.lider_id
            except Equipo.DoesNotExist:
                old_lider_id = None

        # El nivel del equipo se deriva del nivel efectivo del líder.
        if self.lider_id:
            try:
                nivel = nivel_efectivo(self.lider)
            except Exception:
                nivel = None
            if nivel is not None:
                self.nivel = nivel

        with transaction.atomic():
            super().save(*args, **kwargs)
            # Sincronizar EquipoMiembro LIDER de forma atómica
            if is_new:
                obj, created = EquipoMiembro.objects.get_or_create(
                    equipo=self,
                    usuario_id=self.lider_id,
                    defaults={"rol_en_equipo": EquipoMiembro.RolEnEquipo.LIDER, "estado": EquipoMiembro.EstadoMiembro.ACTIVO},
                )
                if not created and obj.rol_en_equipo != EquipoMiembro.RolEnEquipo.LIDER:
                    EquipoMiembro.objects.filter(pk=obj.pk).update(rol_en_equipo=EquipoMiembro.RolEnEquipo.LIDER)
            else:
                if old_lider_id and old_lider_id != self.lider_id:
                    # Al cambiar de líder, el anterior sale del grupo (no pasa a
                    # ser miembro). Sus subtareas pendientes se traspasan al
                    # nuevo líder en el endpoint cambiar-lider.
                    EquipoMiembro.objects.filter(equipo=self, usuario_id=old_lider_id).delete()
                    obj, created = EquipoMiembro.objects.get_or_create(
                        equipo=self,
                        usuario_id=self.lider_id,
                        defaults={"rol_en_equipo": EquipoMiembro.RolEnEquipo.LIDER, "estado": EquipoMiembro.EstadoMiembro.ACTIVO},
                    )
                    if not created and obj.rol_en_equipo != EquipoMiembro.RolEnEquipo.LIDER:
                        EquipoMiembro.objects.filter(pk=obj.pk).update(rol_en_equipo=EquipoMiembro.RolEnEquipo.LIDER)


class EquipoMiembro(models.Model):

    class RolEnEquipo(models.TextChoices):
        LIDER = "LIDER", "Líder"
        MIEMBRO = "MIEMBRO", "Miembro"
        # Cubre al líder cuando está indisponible; es requisito para su ausencia.
        SUB_LIDER = "SUB_LIDER", "Sub-líder"

    class EstadoMiembro(models.TextChoices):
        ACTIVO = "ACTIVO", "Activo"
        INACTIVO = "INACTIVO", "Inactivo"

    equipo = models.ForeignKey(
        Equipo,
        on_delete=models.CASCADE,
        related_name="miembros"
    )

    usuario = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="equipos"
    )

    rol_en_equipo = models.CharField(
        max_length=20,
        choices=RolEnEquipo.choices,
        default=RolEnEquipo.MIEMBRO,
    )

    estado = models.CharField(
        max_length=20,
        choices=EstadoMiembro.choices,
        default=EstadoMiembro.ACTIVO,
    )

    fecha_ingreso = models.DateTimeField(
        auto_now_add=True
    )

    # Fase 0: se mantiene SUB_LIDER por compatibilidad, se deprecara en Fase 1
    fecha_baja = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("equipo", "usuario")
        constraints = [
            UniqueConstraint(
                fields=["equipo"],
                condition=Q(rol_en_equipo="LIDER"),
                name="unico_lider_por_equipo",
            ),
        ]
        indexes = [
            models.Index(fields=["equipo", "estado"]),
            models.Index(fields=["usuario", "estado"]),
            models.Index(fields=["rol_en_equipo"]),
        ]

    def __str__(self):
        return f"{self.usuario} - {self.equipo} ({self.rol_en_equipo}/{self.estado})"


class PreferenciaNotificacion(models.Model):
    """Preferencias de correo por usuario."""

    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="preferencias_notificacion",
    )

    recibir_correos = models.BooleanField(default=True)

    # Cliente
    cliente_solicitud_creada = models.BooleanField(default=True)
    cliente_solicitud_resuelta = models.BooleanField(default=True)
    cliente_solicitud_standby = models.BooleanField(default=True)
    cliente_solicitud_reanudada = models.BooleanField(default=True)
    cliente_solicitud_solucionada = models.BooleanField(default=True)

    # Líder / Miembro del equipo
    equipo_nueva_solicitud = models.BooleanField(default=True)
    equipo_pendiente_revision = models.BooleanField(default=True)
    equipo_alerta_diaria = models.BooleanField(default=True)
    equipo_hora_alerta_diaria = models.TimeField(
        default=time(8, 0),
    )

    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Preferencia de notificación"
        verbose_name_plural = "Preferencias de notificación"

    def __str__(self):
        return f"Preferencias de {self.usuario}"