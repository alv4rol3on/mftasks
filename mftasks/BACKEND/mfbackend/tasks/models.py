from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.db.models import Q, CheckConstraint
from datetime import time, timedelta
from django.utils import timezone
from usuarios.models import User, Equipo


class SecuenciaTicket(models.Model):
    fecha = models.DateField(unique=True)
    ultimo = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "Secuencia de ticket"
        verbose_name_plural = "Secuencias de ticket"

    def __str__(self):
        return f"{self.fecha:%Y%m%d}: {self.ultimo}"


class TipoSolicitud(models.Model):
    codigo = models.CharField(max_length=30, unique=True)
    nombre = models.CharField(max_length=100)
    descripcion = models.TextField(blank=True)
    orden = models.PositiveSmallIntegerField(default=0)
    requiere_detalle = models.BooleanField(
        default=False,
        help_text="Si está activo, al elegir este tipo se debe indicar un detalle.",
    )
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["orden", "nombre"]
        verbose_name = "Tipo de solicitud"
        verbose_name_plural = "Tipos de solicitud"

    def __str__(self):
        return self.nombre


class Prioridad(models.Model):
    codigo = models.CharField(max_length=20, unique=True)
    nombre = models.CharField(max_length=50)
    orden = models.PositiveSmallIntegerField(
        default=0,
        help_text="Determina la severidad para ordenar las solicitudes.",
    )
    color = models.CharField(
        max_length=7,
        blank=True,
        default="",
        help_text="Color hexadecimal (#RRGGBB) usado para representar la prioridad. Vacío = neutro.",
    )
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["orden"]
        verbose_name = "Prioridad"
        verbose_name_plural = "Prioridades"

    def __str__(self):
        return self.nombre


def default_tipo_solicitud():
    obj, _ = TipoSolicitud.objects.get_or_create(
        codigo="OTROS",
        defaults={
            "nombre": "Otros",
            "requiere_detalle": True,
            "orden": 5,
        },
    )
    return obj.pk


def default_prioridad():
    obj, _ = Prioridad.objects.get_or_create(
        codigo="MEDIA",
        defaults={
            "nombre": "Media",
            "orden": 2,
        },
    )
    return obj.pk


class Tarea(models.Model):

    class Estado(models.TextChoices):
        EN_ESPERA_SUPERIORES = "EN_ESPERA_SUPERIORES", "En espera de superiores"
        EN_ESPERA_EQUIPO = "EN_ESPERA_EQUIPO", "En espera del equipo"
        APROBADO = "APROBADO", "Aprobado"
        EN_DESARROLLO = "EN_DESARROLLO", "En desarrollo"
        RECHAZADO = "RECHAZADO", "Rechazado"
        EN_REVISION_FINAL = "EN_REVISION_FINAL", "En revisión final"
        SOLUCIONADO = "SOLUCIONADO", "Solucionado"
        STAND_BY = "STAND_BY", "En pausa"
        CANCELADO = "CANCELADO", "Cancelado"
        REAPERTURA_PENDIENTE = "REAPERTURA_PENDIENTE", "Reapertura pendiente"

    ESTADOS_EN_ESPERA = (Estado.EN_ESPERA_SUPERIORES, Estado.EN_ESPERA_EQUIPO)
    ESTADOS_FINALIZADOS = (Estado.EN_REVISION_FINAL, Estado.SOLUCIONADO)

    class PasoAprobacion(models.TextChoices):
        APROBADORES = "APROBADORES", "Aprobadores"
        LIDER = "LIDER", "Revisión del líder"
        COMPLETADO = "COMPLETADO", "Completado"


    ticket = models.CharField(max_length=20, unique=True, blank=True, null=True, db_index=True)

    asunto = models.CharField(max_length=200)
    tipo_solicitud = models.ForeignKey(
        TipoSolicitud,
        on_delete=models.PROTECT,
        related_name="tareas",
        default=default_tipo_solicitud,
        verbose_name="Tipo de solicitud",
    )
    detalle_tipo_solicitud = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name="Detalle de otros",
        help_text="Especificar cuando el tipo de solicitud sea Otros.",
    )
    descripcion = models.TextField()

    prioridad = models.ForeignKey(
        Prioridad,
        on_delete=models.PROTECT,
        related_name="tareas",
        default=default_prioridad,
    )

    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.EN_ESPERA_SUPERIORES
    )

    paso_aprobacion = models.CharField(
        max_length=20,
        choices=PasoAprobacion.choices,
        default=PasoAprobacion.APROBADORES,
        db_index=True,
        help_text="Fase de aprobación que debe resolverse: aprobadores del equipo o su líder.",
    )

    aprobador = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="tareas_aprobadas",
        null=True,
        blank=True,
    )

    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_limite_aprobacion = models.DateTimeField(
    null=True,
    blank=True,
    db_index=True,
    help_text="Fecha límite para aprobar o rechazar la solicitud.",
    )
    fecha_respuesta = models.DateTimeField(null=True, blank=True)
    fecha_inicio = models.DateTimeField(null=True, blank=True)
    fecha_entrega_aproximada = models.DateTimeField(null=True, blank=True)
    fecha_entrega_base = models.DateTimeField(
        null=True,
        blank=True,
        help_text=(
            "Fecha de entrega original congelada al primer reapertura. "
            "El plan efectivo suma las extensiones de reaperturas."
        ),
    )
    extension_reapertura_segundos = models.BigIntegerField(
        default=0,
        help_text=(
            "Tiempo laboral adicional acumulado por reaperturas aprobadas."
        ),
    )

    solicitante = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tareas_solicitadas"
    )

    equipo = models.ForeignKey(
        Equipo,
        on_delete=models.PROTECT,
        related_name="tareas"
    )

    motivo_rechazo = models.TextField(blank=True)
    motivo_cancelacion = models.TextField(blank=True)

    motivo_standby = models.TextField(blank=True)
    fecha_standby = models.DateTimeField(null=True, blank=True)
    fecha_fin_standby = models.DateTimeField(null=True, blank=True)
    standby_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tareas_standby",
    )
    fecha_solucion = models.DateTimeField(null=True, blank=True)

    class ConfirmacionCliente(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        CONFIRMADA = "CONFIRMADA", "Confirmada"
        REABIERTA = "REABIERTA", "Reabierta"

    confirmacion_cliente = models.CharField(
        max_length=20,
        choices=ConfirmacionCliente.choices,
        null=True,
        blank=True,
        db_index=True,
        help_text="Estado de conformidad del cliente con la solución.",
    )
    fecha_limite_confirmacion = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
        help_text="Fecha límite para que el cliente confirme o reabra la solicitud.",
    )
    fecha_confirmacion_cliente = models.DateTimeField(null=True, blank=True)
    reaperturas_cliente = models.PositiveSmallIntegerField(
        default=0,
        help_text="Cantidad de veces que el cliente reabrió la solicitud.",
    )
    fecha_ultima_reapertura = models.DateTimeField(null=True, blank=True)
    motivo_reapertura = models.TextField(blank=True)
    fecha_solicitud_reapertura = models.DateTimeField(null=True, blank=True)
    plazo_reapertura_dias = models.PositiveSmallIntegerField(null=True, blank=True)
    motivo_rechazo_reapertura = models.TextField(blank=True)

    horas_limite_aprobacion_snapshot = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text=(
            "Horas límite de aprobación vigentes al crear la solicitud. "
            "Se usa para recalcular el plazo sin alterar su configuración original."
        ),
    )
    horas_confirmacion_snapshot = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text=(
            "Horas de confirmación vigentes al crear la solicitud. "
            "Se usa para que cambios posteriores de configuración no afecten "
            "a esta solicitud."
        ),
    )
    reaperturas_permitidas_snapshot = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text=(
            "Cantidad de reaperturas permitidas vigente al crear la solicitud. "
            "Se usa para que cambios posteriores de configuración no afecten "
            "a esta solicitud."
        ),
    )

    incluye_sabado = models.BooleanField(default=False, help_text="Si está activo, el contador incluye sábados de 9am a 1pm; si no, solo L-V 9-18.")

    activo = models.BooleanField(default=True, db_index=True)
    fecha_inactivacion = models.DateTimeField(null=True, blank=True)
    inactivada_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tareas_inactivadas",
    )

    progreso = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        db_index=True,
    )

    subcampana = models.ForeignKey(
        "entidades.SubCampana",
        on_delete=models.PROTECT,
        related_name="tareas",
        null=True,
        blank=True,
    )

    dependencias = models.ManyToManyField(
        "self",
        symmetrical=False,
        through="DependenciaTarea",
        related_name="tareas_bloqueadas",
        blank=True,
    )

    class Meta:
        indexes = [
            models.Index(fields=["estado", "equipo"]),
            models.Index(fields=["solicitante", "estado"]),
            models.Index(fields=["subcampana", "estado"]),
            models.Index(fields=["fecha_creacion"]),
        ]
        constraints = [
            CheckConstraint(check=Q(progreso__gte=0, progreso__lte=100), name="chk_tarea_progreso_0_100"),
        ]


    def save(self, *args, **kwargs):
        estado_en_espera = self.estado in self.ESTADOS_EN_ESPERA

        if self._state.adding and self.equipo_id and estado_en_espera:
            from usuarios.jerarquia import (
                niveles_aprobador_de_equipo,
                solicitante_autoaprueba_equipo,
            )
            from tasks.permissions import hay_aprobadores_con_permiso

            # Niveles superiores del equipo destino.
            niveles_superiores = niveles_aprobador_de_equipo(self.equipo)

            # Solo se aplica autoaprobación si el solicitante pertenece a un
            # nivel superior al del equipo y ese nivel tiene auto_aprobar.
            auto_aprobar_solicitante = solicitante_autoaprueba_equipo(
                self.solicitante,
                self.equipo,
            )

            # Pasa directamente al líder únicamente si:
            # 1. El equipo no tiene niveles superiores.
            # 2. El solicitante es superior y tiene autoaprobación.
            # 3. Ningún superior tiene permiso para la subcampaña.
            if (
                not niveles_superiores
                or auto_aprobar_solicitante
                or not hay_aprobadores_con_permiso(self)
            ):
                self.paso_aprobacion = self.PasoAprobacion.LIDER

            if self.paso_aprobacion == self.PasoAprobacion.LIDER:
                self.estado = self.Estado.EN_ESPERA_EQUIPO
            else:
                self.estado = self.Estado.EN_ESPERA_SUPERIORES

        if self._state.adding:
            config = ConfiguracionAprobacion.obtener()

            if self.horas_limite_aprobacion_snapshot is None:
                self.horas_limite_aprobacion_snapshot = config.horas_limite

            if self.horas_confirmacion_snapshot is None:
                self.horas_confirmacion_snapshot = config.horas_confirmacion

            if self.reaperturas_permitidas_snapshot is None:
                self.reaperturas_permitidas_snapshot = config.reaperturas_permitidas

        if not self.ticket:
            from .services.tickets import asignar_ticket_tarea
            asignar_ticket_tarea(self)

        if (
            self._state.adding
            and self.estado in self.ESTADOS_EN_ESPERA
            and not self.fecha_limite_aprobacion
        ):
            from .services.tiempo_laboral import sumar_tiempo_laboral

            horas = (
                self.horas_limite_aprobacion_snapshot
                or ConfiguracionAprobacion.obtener().horas_limite
            )

            self.fecha_limite_aprobacion = sumar_tiempo_laboral(
                timezone.now(),
                timedelta(hours=horas),
            )

        super().save(*args, **kwargs)


    def __str__(self):
        return f"[{self.ticket}] {self.asunto}" if self.ticket else self.asunto

class ArchivoTarea(models.Model):

    tarea = models.ForeignKey(
        Tarea,
        on_delete=models.CASCADE,
        related_name="archivos"
    )

    archivo = models.FileField(upload_to="tareas/")
    nombre = models.CharField(max_length=255)
    fecha_subida = models.DateTimeField(auto_now_add=True)

    subido_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="archivos_subidos",
    )

    informacion_log = models.ForeignKey(
        "TareaLog",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="archivos_informacion",
        help_text="Entrada de información adicional del cliente a la que pertenece el archivo.",
    )

    class Meta:
        indexes = [
            models.Index(fields=["tarea"]),
        ]

class CierreTarea(models.Model):
    """Cierre (informe final) de una solicitud. Puede haber uno por ciclo de reapertura."""

    tarea = models.ForeignKey(
        Tarea,
        on_delete=models.CASCADE,
        related_name="cierres",
    )

    contenido = models.TextField(
        blank=True,
        default="",
        help_text="Texto enriquecido (HTML saneado) que describe el cierre.",
    )

    autor = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cierres_realizados",
    )

    reapertura_numero = models.PositiveSmallIntegerField(
        default=0,
        help_text="Valor de reaperturas_cliente al momento del cierre; define el ciclo.",
    )

    fecha_creacion = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["fecha_creacion", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["tarea", "reapertura_numero"],
                name="uniq_cierre_por_ciclo",
            ),
        ]
        indexes = [
            models.Index(fields=["tarea", "fecha_creacion"]),
        ]

    def __str__(self):
        return f"[{self.tarea_id}] Cierre {self.reapertura_numero}"


class ArchivoCierre(models.Model):
    cierre = models.ForeignKey(
        CierreTarea,
        on_delete=models.CASCADE,
        related_name="archivos",
    )

    archivo = models.FileField(upload_to="cierres/")
    nombre = models.CharField(max_length=255)
    fecha_subida = models.DateTimeField(auto_now_add=True)

    subido_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="archivos_cierre_subidos",
    )

    class Meta:
        indexes = [
            models.Index(fields=["cierre"]),
        ]

    def __str__(self):
        return self.nombre


class Reapertura(models.Model):
    """Vincula una solicitud solucionada con la nueva solicitud creada por reapertura."""

    tarea = models.OneToOneField(
        Tarea,
        on_delete=models.CASCADE,
        related_name="datos_reapertura",
        help_text="Nueva solicitud de trabajo creada por la reapertura.",
    )
    tarea_original = models.ForeignKey(
        Tarea,
        on_delete=models.CASCADE,
        related_name="reaperturas_creadas",
        help_text="Solicitud solucionada que originó la reapertura.",
    )
    motivo_reapertura = models.TextField()
    imagen_adjunto = models.FileField(
        upload_to="reaperturas/",
        null=True,
        blank=True,
    )
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    creado_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reaperturas_solicitadas",
    )

    class Meta:
        ordering = ["fecha_creacion", "id"]
        indexes = [
            models.Index(
                fields=["tarea_original", "fecha_creacion"],
                name="idx_reapertura_original_fecha",
            ),
        ]
        constraints = [
            CheckConstraint(
                check=~Q(tarea=models.F("tarea_original")),
                name="chk_reapertura_no_auto",
            ),
        ]

    def __str__(self):
        return f"Reapertura {self.tarea_original_id} -> {self.tarea_id}"


class Subtarea(models.Model):

    class Estado(models.TextChoices):
        EN_ESPERA = "EN_ESPERA", "En espera"
        EN_DESARROLLO = "EN_DESARROLLO", "En desarrollo"
        SOLUCIONADO = "SOLUCIONADO", "Solucionado"
        STAND_BY = "STAND_BY", "En pausa"

    tarea = models.ForeignKey(
        Tarea,
        on_delete=models.CASCADE,
        related_name="subtareas"
    )

    descripcion = models.TextField()

    asignados = models.ManyToManyField(
        User,
        related_name="subtareas_asignadas",
        blank=False,
    )

    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.EN_ESPERA,
        db_index=True,
    )

    peso = models.PositiveIntegerField(validators=[MinValueValidator(1)])

    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_inicio = models.DateTimeField(null=True, blank=True)
    fecha_fin = models.DateTimeField(null=True, blank=True)

    # Fase 3: STAND_BY justificación
    motivo_standby = models.TextField(blank=True)
    fecha_standby = models.DateTimeField(null=True, blank=True)
    fecha_fin_standby = models.DateTimeField(null=True, blank=True)
    standby_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="standbys_realizados",
    )

    # Fase 4: dependencias
    dependencias = models.ManyToManyField(
        "self",
        symmetrical=False,
        through="DependenciaSubtarea",
        related_name="bloqueadas",
        blank=True,
    )

    codigo = models.CharField(max_length=30, unique=True, blank=True, null=True, db_index=True, help_text="Formato YYYYMMDD00001-001 basado en ticket de la tarea")

    # Inactivación soft para pestaña Asignaciones
    activo = models.BooleanField(default=True, db_index=True)
    fecha_inactivacion = models.DateTimeField(null=True, blank=True)
    inactivada_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="subtareas_inactivadas",
    )

    class Meta:
        indexes = [
            models.Index(fields=["tarea", "estado"]),
            models.Index(fields=["tarea", "activo"]),
        ]
        constraints = [
            CheckConstraint(check=Q(peso__gte=1), name="chk_subtarea_peso_gte1"),
            CheckConstraint(
                check=~Q(estado="STAND_BY") | ~Q(motivo_standby=""),
                name="chk_standby_motivo",
            ),
        ]

    def clean(self):
        super().clean()
        if (
            self.estado == self.Estado.STAND_BY
            and not (self.motivo_standby or "").strip()
        ):
            raise ValidationError({
                "motivo_standby": "El motivo es obligatorio en STAND_BY."
            })

    def save(self, *args, **kwargs):
        if not self.codigo and self.tarea_id:
            from .services.tickets import asignar_codigo_subtarea

            asignar_codigo_subtarea(self)

        super().save(*args, **kwargs)

    def __str__(self):
        return f"[{self.codigo}] {self.descripcion}" if self.codigo else f"#{self.tarea_id} - {self.descripcion}"
    

class SolicitudOtorgamiento(models.Model):

    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        ACEPTADA = "ACEPTADA", "Aceptada"
        RECHAZADA = "RECHAZADA", "Rechazada"
        CANCELADA = "CANCELADA", "Cancelada"

    tarea = models.ForeignKey(
        Tarea,
        on_delete=models.CASCADE,
        related_name="solicitudes_otorgamiento",
    )
    subtarea = models.ForeignKey(
        Subtarea,
        on_delete=models.CASCADE,
        related_name="solicitudes_otorgamiento",
    )
    solicitante = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="otorgamientos_solicitados",
    )
    destinatario = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="otorgamientos_recibidos",
        help_text="Destinatario específico. Vacío indica que puede ser cualquier miembro.",
    )
    motivo = models.TextField()
    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.PENDIENTE,
        db_index=True,
    )
    fecha_creacion = models.DateTimeField(auto_now_add=True, db_index=True)
    fecha_resolucion = models.DateTimeField(null=True, blank=True)
    resuelto_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="otorgamientos_resueltos",
    )
    asignado_final = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="otorgamientos_asignados",
    )
    motivo_aceptacion = models.TextField(blank=True)
    motivo_rechazo = models.TextField(blank=True)

    class Meta:
        ordering = ["fecha_creacion", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["subtarea"],
                condition=Q(estado="PENDIENTE"),
                name="uniq_otorgamiento_pendiente_subtarea",
            ),
        ]
        indexes = [
            models.Index(fields=["tarea", "estado"]),
            models.Index(fields=["subtarea", "estado"]),
        ]

    def __str__(self):
        destino = self.destinatario or "Cualquiera"
        return f"[{self.subtarea_id}] {self.solicitante_id} -> {destino} ({self.estado})"


#LOGS
class TareaLog(models.Model):

    class TipoEvento(models.TextChoices):
        CREACION = "CREACION", "Creación"
        INICIO = "INICIO", "Inicio"
        CAMBIO_ESTADO = "CAMBIO_ESTADO", "Cambio de estado"
        STANDBY_INICIO = "STANDBY_INICIO", "Inicio de standby"
        STANDBY_FIN = "STANDBY_FIN", "Fin de standby"
        FIN = "FIN", "Fin"
        CAMBIO_ASIGNADO = "CAMBIO_ASIGNADO", "Cambio de asignado"
        CAMBIO_PROGRESO = "CAMBIO_PROGRESO", "Cambio de progreso"
        CANCELACION = "CANCELACION", "Cancelación"
        INFORMACION_ADICIONAL = "INFORMACION_ADICIONAL", "Información adicional"
        CONFIRMACION_CLIENTE = "CONFIRMACION_CLIENTE", "Confirmación del cliente"
        CONFIRMACION_AUTOMATICA = "CONFIRMACION_AUTOMATICA", "Confirmación automática"
        REAPERTURA = "REAPERTURA", "Reapertura"
        SOLICITUD_REAPERTURA = "SOLICITUD_REAPERTURA", "Solicitud de reapertura"
        REAPERTURA_RECHAZADA = "REAPERTURA_RECHAZADA", "Reapertura rechazada"
        CAMBIO_PRIORIDAD = "CAMBIO_PRIORIDAD", "Cambio de prioridad"
        CAMBIO_NOMBRE_SUBTAREA = "CAMBIO_NOMBRE_SUBTAREA", "Cambio de nombre de subtarea"
        CIERRE = "CIERRE", "Cierre de la solicitud"
        CREACION_REAPERTURA = "CREACION_REAPERTURA", "Creación de reapertura"

    tarea = models.ForeignKey(
        Tarea,
        on_delete=models.CASCADE,
        related_name="logs",
    )

    subtarea = models.ForeignKey(
        Subtarea,
        on_delete=models.CASCADE,
        related_name="logs",
        null=True,
        blank=True,
    )

    usuario = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tarea_logs",
    )

    tipo_evento = models.CharField(
        max_length=30,
        choices=TipoEvento.choices,
    )

    estado_anterior = models.CharField(
        max_length=20,
        null=True,
        blank=True,
    )

    estado_nuevo = models.CharField(
        max_length=20,
        null=True,
        blank=True,
    )

    fecha = models.DateTimeField(
        auto_now_add=True,
        db_index=True,
    )

    detalle = models.TextField(
        blank=True,
    )

    standby_excluido = models.BooleanField(
        default=True,
        help_text=(
            "Si es True, el tiempo de este período de standby se excluye del "
            "contador. Al elegir cómo reanudar se guarda False y el efecto pasa "
            "a la fecha de entrega."
        ),
    )

    class Meta:
        ordering = ["fecha"]

        indexes = [
            models.Index(fields=["tarea", "fecha"]),
            models.Index(fields=["subtarea", "fecha"]),
            models.Index(fields=["tipo_evento", "fecha"]),
        ]

    def __str__(self):
        objeto = (
            f"Subtarea #{self.subtarea_id}"
            if self.subtarea_id
            else f"Tarea #{self.tarea_id}"
        )

        return f"{objeto} - {self.tipo_evento} - {self.fecha}"



class DependenciaSubtarea(models.Model):
    bloqueada = models.ForeignKey(Subtarea, on_delete=models.CASCADE, related_name="dependencias_origen")
    bloqueadora = models.ForeignKey(Subtarea, on_delete=models.CASCADE, related_name="dependencias_destino")

    class Meta:
        unique_together = ("bloqueada", "bloqueadora")
        constraints = [
            CheckConstraint(check=~Q(bloqueada=models.F("bloqueadora")), name="chk_dep_no_self"),
        ]

    def __str__(self):
        return f"{self.bloqueada_id} depende de {self.bloqueadora_id}"


class DependenciaTarea(models.Model):
    bloqueada = models.ForeignKey(Tarea, on_delete=models.CASCADE, related_name="dependencias_origen")
    bloqueadora = models.ForeignKey(Tarea, on_delete=models.CASCADE, related_name="dependencias_destino")

    class Meta:
        unique_together = ("bloqueada", "bloqueadora")
        constraints = [
            CheckConstraint(check=~Q(bloqueada=models.F("bloqueadora")), name="chk_dep_tarea_no_self"),
        ]

    def __str__(self):
        return f"Tarea {self.bloqueada_id} depende de {self.bloqueadora_id}"


class AprobacionTarea(models.Model):
    """Historial de acciones de la cadena de aprobación de una solicitud."""

    class Accion(models.TextChoices):
        APROBADO = "APROBADO", "Aprobado"
        RECHAZADO = "RECHAZADO", "Rechazado"

    tarea = models.ForeignKey(
        Tarea,
        on_delete=models.CASCADE,
        related_name="aprobaciones",
    )

    nivel = models.CharField(
        max_length=20,
        choices=Tarea.PasoAprobacion.choices,
    )

    usuario = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="aprobaciones_realizadas",
    )

    accion = models.CharField(
        max_length=20,
        choices=Accion.choices,
    )

    motivo = models.TextField(blank=True)

    fecha = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["fecha", "id"]
        indexes = [
            models.Index(fields=["tarea", "fecha"]),
            models.Index(fields=["nivel"]),
        ]

    def __str__(self):
        return f"[{self.tarea_id}] {self.nivel} - {self.accion}"

class TipoDia(models.Model):
    nombre = models.CharField(
        max_length=100,
        unique=True,
        verbose_name="Nombre del tipo de día",
    )
    color = models.CharField(
        max_length=7,
        default="#64748b",
        verbose_name="Color",
        help_text="Color hexadecimal (#RRGGBB) para identificar el tipo en el calendario.",
    )
    orden = models.PositiveSmallIntegerField(default=0)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["orden", "nombre"]
        verbose_name = "Tipo de día"
        verbose_name_plural = "Tipos de día"

    @property
    def es_laborable(self):
        return self.tramos.exists()

    def __str__(self):
        return self.nombre


class TramoDia(models.Model):
    tipo_dia = models.ForeignKey(
        TipoDia,
        on_delete=models.CASCADE,
        related_name="tramos",
    )
    hora_inicio = models.TimeField(verbose_name="Hora de inicio")
    hora_fin = models.TimeField(verbose_name="Hora de fin")
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["orden", "hora_inicio"]
        verbose_name = "Tramo horario"
        verbose_name_plural = "Tramos horarios"

    def clean(self):
        super().clean()
        if self.hora_inicio and self.hora_fin and self.hora_inicio >= self.hora_fin:
            raise ValidationError({
                "hora_fin": "La hora de fin debe ser posterior a la hora de inicio.",
            })

    def __str__(self):
        return (
            f"{self.tipo_dia.nombre} "
            f"{self.hora_inicio.strftime('%H:%M')}-{self.hora_fin.strftime('%H:%M')}"
        )


class CalendarioDia(models.Model):
    fecha = models.DateField(unique=True, verbose_name="Fecha")
    tipo_dia = models.ForeignKey(
        TipoDia,
        on_delete=models.PROTECT,
        related_name="dias",
        verbose_name="Tipo de día",
    )
    nota = models.CharField(max_length=255, blank=True, default="")
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["fecha"]
        verbose_name = "Día del calendario"
        verbose_name_plural = "Días del calendario"

    def __str__(self):
        return f"{self.fecha.isoformat()} - {self.tipo_dia.nombre}"


class Feriado(models.Model):
    nombre = models.CharField(max_length=150, verbose_name="Nombre del feriado")
    fecha = models.DateField(unique=True, verbose_name="Fecha")
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["fecha", "nombre"]
        verbose_name = "Feriado"
        verbose_name_plural = "Feriados"

    def __str__(self):
        return f"{self.nombre} ({self.fecha.isoformat()})"


from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver


@receiver([post_save, post_delete], sender=TipoDia)
@receiver([post_save, post_delete], sender=TramoDia)
@receiver([post_save, post_delete], sender=CalendarioDia)
@receiver([post_save, post_delete], sender=Feriado)
def _invalidar_cache_calendario_laboral(sender, instance, **kwargs):
    from django.core.cache import cache

    cache.delete("calendario_laboral_overrides")


class ConfiguracionAprobacion(models.Model):
    horas_limite = models.PositiveSmallIntegerField(
        default=72,
        validators=[
            MinValueValidator(1),
            MaxValueValidator(72),
        ],
        verbose_name="Horas límite de aprobación",
    )

    horas_confirmacion = models.PositiveSmallIntegerField(
        default=45,
        validators=[
            MinValueValidator(0),
            MaxValueValidator(270),
        ],
        verbose_name="Horas laborales para confirmación del cliente",
        help_text="Configura 0 para confirmar automáticamente la solución.",
    )

    reaperturas_permitidas = models.PositiveSmallIntegerField(
        default=2,
        validators=[
            MinValueValidator(0),
            MaxValueValidator(10),
        ],
        verbose_name="Reaperturas permitidas al solicitante",
        help_text=(
            "Solo configurable cuando el plazo de confirmación es mayor a 0. "
            "Con plazo 0 se fuerza a 0."
        ),
    )

    hora_alerta_diaria = models.TimeField(
        default=time(9, 0),
        verbose_name="Hora de la alerta diaria",
    )

    max_adjunto_mb = models.PositiveSmallIntegerField(
        default=10,
        validators=[
            MinValueValidator(1),
            MaxValueValidator(50),
        ],
        verbose_name="Peso máximo de archivos adjuntos (MB)",
        help_text="Límite total por envío de archivos adjuntos, en megabytes.",
    )

    class Meta:
        verbose_name = "Configuración de aprobación"
        verbose_name_plural = "Configuración de aprobación"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def obtener(cls):
        config, _ = cls.objects.get_or_create(
            pk=1,
            defaults={
                "horas_limite": 72,
                "horas_confirmacion": 45,
                "reaperturas_permitidas": 2,
            },
        )
        return config


class ConfiguracionCorreo(models.Model):
    """Credenciales de correo (Resend) configurables desde el admin."""

    resend_api_key = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name="API Key de Resend",
    )
    from_email = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name="Correo remitente",
        help_text="Puede ser correo@dominio o Nombre <correo@dominio>.",
    )

    class Meta:
        verbose_name = "Configuración de correo"
        verbose_name_plural = "Configuración de correo"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def obtener(cls):
        config, _ = cls.objects.get_or_create(pk=1)
        return config