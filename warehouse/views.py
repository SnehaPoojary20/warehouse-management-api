from django.contrib.auth import authenticate, get_user_model
from django.db import transaction
from rest_framework import status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from . import services
from .models import Location, Pallet, Shuttle, UserProfile
from .permissions import IsAdmin, IsAuditorOrAdmin, IsTechnicianOrAdmin, get_role
from .serializers import (
    LoadSerializer,
    LocationSerializer,
    LoginSerializer,
    PalletSerializer,
    ShuttleSerializer,
    UnloadSerializer,
    UserCreateSerializer,
    UserSerializer,
    UserUpdateSerializer,
)

User = get_user_model()


# --- auth ---------------------------------------------------------------
class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []  # a stale token in the header must not block login

    def post(self, request):
        s = LoginSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        user = authenticate(
            username=s.validated_data["username"], password=s.validated_data["password"]
        )
        if user is None:  # wrong credentials or deactivated account
            return Response(
                {"detail": "Invalid username or password."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        token, _ = Token.objects.get_or_create(user=user)
        return Response({**UserSerializer(user).data, "token": token.key})


class LogoutView(APIView):
    def post(self, request):
        request.auth.delete()  # invalidate this token
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    """The UI calls this on page load to learn who is logged in and their role."""

    def get(self, request):
        return Response(UserSerializer(request.user).data)


# --- user administration (admin only) -----------------------------------
class UserViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdmin]
    queryset = User.objects.select_related("profile").order_by("id")
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_serializer_class(self):
        return UserCreateSerializer if self.action == "create" else UserSerializer

    def create(self, request, *args, **kwargs):
        s = UserCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        user = s.save()
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        user = self.get_object()
        s = UserUpdateSerializer(data=request.data, context={"user": user})
        s.is_valid(raise_exception=True)
        data = s.validated_data
        is_self = user == request.user

        if "role" in data and is_self and data["role"] != get_role(user):
            return Response({"detail": "You cannot change your own role."},
                            status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            if "username" in data:
                user.username = data["username"]
            if "password" in data:
                user.set_password(data["password"])
            user.save()
            if "role" in data:
                UserProfile.objects.update_or_create(user=user, defaults={"role": data["role"]})
            # A new password or role takes effect on next login.
            if ("password" in data or "role" in data) and not is_self:
                Token.objects.filter(user=user).delete()

        return Response(UserSerializer(User.objects.get(pk=user.pk)).data)

    def destroy(self, request, *args, **kwargs):
        user = self.get_object()
        if user == request.user:
            return Response({"detail": "You cannot remove your own account."},
                            status=status.HTTP_400_BAD_REQUEST)
        user.delete()  # profile, token deleted with it; their pallets keep history
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- warehouse ----------------------------------------------------------
def stock_error_response(exc):
    return Response({"detail": exc.message}, status=exc.status_code)


class WarehouseMapView(APIView):
    """All roles. The UI polls this every few seconds."""

    def get(self, request):
        locations = Location.objects.select_related("pallet__loaded_by")
        occupied = services.occupied_count()
        return Response({
            "locations": LocationSerializer(locations, many=True).data,
            "occupied_count": occupied,
            "free_count": services.STORAGE_TOTAL - occupied,
        })


class LoadView(APIView):
    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request):
        s = LoadSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            pallet = services.load_pallet(request.user, s.validated_data)
        except services.StockError as exc:
            return stock_error_response(exc)
        return Response(
            {"detail": f"Pallet {pallet.pallet_number} loaded to {pallet.location.label}.",
             "pallet": PalletSerializer(pallet).data},
            status=status.HTTP_201_CREATED,
        )


class UnloadView(APIView):
    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request):
        s = UnloadSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        label = s.validated_data["location"]
        try:
            pallet = services.unload_pallet(label)
        except services.StockError as exc:
            return stock_error_response(exc)
        return Response({
            "detail": f"Pallet {pallet.pallet_number} unloaded from {label} and returned to A1.",
            "pallet": {"id": pallet.id, "pallet_number": pallet.pallet_number,
                       "product_name": pallet.item_name, "quantity": pallet.quantity,
                       "from_location": label},
        })


class ShuttleView(APIView):
    """All roles. Values are stored in the database, not simulated."""

    def get(self, request):
        shuttle = Shuttle.objects.first()
        if shuttle is None:
            return Response({"detail": "No shuttle configured."}, status=404)
        return Response(ShuttleSerializer(shuttle).data)


class DashboardView(APIView):
    permission_classes = [IsAuditorOrAdmin]

    def get(self, request):
        occupied = services.occupied_count()
        pallets = (Pallet.objects.filter(location__isnull=False)
                   .select_related("location", "loaded_by")
                   .order_by("location__row", "location__column"))
        return Response({
            "current": {
                "occupied_count": occupied,
                "free_count": services.STORAGE_TOTAL - occupied,
                "total_capacity": services.STORAGE_TOTAL,
            },
            "history": services.occupancy_history(7),
            # extra detail for inspection (the UI may use it later)
            "utilization_percent": round(occupied * 100 / services.STORAGE_TOTAL, 1),
            "total_quantity": sum(p.quantity for p in pallets),
            "pallets": PalletSerializer(pallets, many=True).data,
        })