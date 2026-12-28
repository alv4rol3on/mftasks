from rest_framework.routers import DefaultRouter
from .views import (
    TaskViewSet,
    TipoDiaViewSet,
    CalendarioDiaViewSet,
    FeriadoViewSet,
    ConfiguracionAprobacionViewSet,
    ConfiguracionCorreoViewSet,
    TipoSolicitudViewSet,
    PrioridadViewSet,
)

router = DefaultRouter()

router.register(r"tasks", TaskViewSet, basename="task")
router.register(r"tipos-dia", TipoDiaViewSet, basename="tipo-dia")
router.register(r"calendario-dias", CalendarioDiaViewSet, basename="calendario-dia")
router.register(r"feriados", FeriadoViewSet, basename="feriado")
router.register(r"configuracion-aprobacion", ConfiguracionAprobacionViewSet, basename="configuracion-aprobacion")
router.register(r"configuracion-correo", ConfiguracionCorreoViewSet, basename="configuracion-correo")
router.register(r"tipos-solicitud", TipoSolicitudViewSet, basename="tipo-solicitud")
router.register(r"prioridades", PrioridadViewSet, basename="prioridad")

urlpatterns = router.urls