from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    CampanaViewSet,
    EntidadViewSet,
    PermisoCampanaViewSet,
    SubCampanaViewSet,
)

entidad_router = DefaultRouter()
entidad_router.register(r"entidades", EntidadViewSet, basename="entidad")

campana_router = DefaultRouter()
campana_router.register(r"campanas", CampanaViewSet, basename="campana")
campana_router.register(r"subcampanas", SubCampanaViewSet, basename="subcampana")
campana_router.register(r"permisos", PermisoCampanaViewSet, basename="permiso-campana")

entidad_urlpatterns = [path("", include(entidad_router.urls))]
campana_urlpatterns = [path("", include(campana_router.urls))]
