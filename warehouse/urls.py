from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("users", views.UserViewSet, basename="user")

urlpatterns = [
    path("auth/login/", views.LoginView.as_view()),
    path("auth/logout/", views.LogoutView.as_view()),
    path("me/", views.MeView.as_view()),
    path("warehouse/map/", views.WarehouseMapView.as_view()),
    path("operations/load/", views.LoadView.as_view()),
    path("operations/unload/", views.UnloadView.as_view()),
    path("shuttle/", views.ShuttleView.as_view()),
    path("dashboard/occupancy/", views.DashboardView.as_view()),
    path("", include(router.urls)),
]