from rest_framework.routers import DefaultRouter
from .views import (
    TaskViewSet,
    HorarioLaboralViewSet,
    ConfiguracionAprobacionViewSet,
    ConfiguracionCorreoViewSet,
    TipoSolicitudViewSet,
    PrioridadViewSet,
)

router = DefaultRouter()

router.register(r"tasks", TaskViewSet, basename="task")
router.register(r"horarios-laborales", HorarioLaboralViewSet, basename="horario-laboral")
router.register(r"configuracion-aprobacion", ConfiguracionAprobacionViewSet, basename="configuracion-aprobacion")
router.register(r"configuracion-correo", ConfiguracionCorreoViewSet, basename="configuracion-correo")
router.register(r"tipos-solicitud", TipoSolicitudViewSet, basename="tipo-solicitud")
router.register(r"prioridades", PrioridadViewSet, basename="prioridad")

urlpatterns = router.urls