import re

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .models import UserProfile
from .permissions import get_role

User = get_user_model()


def check_password(value):
    if re.search(r"\s", value):
        raise serializers.ValidationError("Password must not contain spaces.")
    validate_password(value)  # Django's validators from settings.py
    return value


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)


class UserSerializer(serializers.ModelSerializer):
    """What the API returns for a user (never the password)."""

    role = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "username", "role", "is_active"]

    def get_role(self, obj):
        return get_role(obj)


class UserCreateSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    role = serializers.ChoiceField(choices=UserProfile.Role.choices)

    def validate_username(self, value):
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("A user with this username already exists.")
        return value

    def validate_password(self, value):
        return check_password(value)

    def create(self, validated_data):
        user = User.objects.create_user(
            username=validated_data["username"], password=validated_data["password"]
        )
        UserProfile.objects.create(user=user, role=validated_data["role"])
        return user


class UserRoleSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=UserProfile.Role.choices)


class PasswordResetSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_password(self, value):
        return check_password(value)