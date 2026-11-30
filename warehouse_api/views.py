from django.contrib.auth import authenticate, get_user_model
from django.db import transaction
from rest_framework import status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import UserProfile
from .permissions import IsAdmin
from .serializers import (
    LoginSerializer,
    PasswordResetSerializer,
    UserCreateSerializer,
    UserRoleSerializer,
    UserSerializer,
)

User = get_user_model()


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
        return Response({"token": token.key, "user": UserSerializer(user).data})


class LogoutView(APIView):
    def post(self, request):
        request.auth.delete()  # invalidate this token
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    """UI calls this on page load to learn who is logged in and their role."""

    def get(self, request):
        return Response(UserSerializer(request.user).data)


class UserViewSet(viewsets.ModelViewSet):
    """Admin only: list / create / change role / reset password / delete."""

    permission_classes = [IsAdmin]
    queryset = User.objects.select_related("profile").order_by("id")
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_serializer_class(self):
        if self.action == "create":
            return UserCreateSerializer
        if self.action == "partial_update":
            return UserRoleSerializer
        return UserSerializer

    def create(self, request, *args, **kwargs):
        s = UserCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        user = s.save()
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        user = self.get_object()
        s = UserRoleSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        if user == request.user:
            return Response(
                {"detail": "You cannot change your own role."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        with transaction.atomic():
            UserProfile.objects.update_or_create(
                user=user, defaults={"role": s.validated_data["role"]}
            )
            Token.objects.filter(user=user).delete()  # force re-login with new role
        user.refresh_from_db()
        return Response(UserSerializer(User.objects.get(pk=user.pk)).data)

    def destroy(self, request, *args, **kwargs):
        user = self.get_object()
        if user == request.user:
            return Response(
                {"detail": "You cannot remove your own account."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        user.delete()  
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"], url_path="reset-password")
    def reset_password(self, request, pk=None):
        user = self.get_object()
        s = PasswordResetSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        user.set_password(s.validated_data["password"])
        user.save()
        Token.objects.filter(user=user).delete()  # log them out everywhere
        return Response({"detail": "Password updated."})