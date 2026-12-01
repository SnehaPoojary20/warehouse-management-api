import re

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .models import Location, Pallet, Shuttle, UserProfile
from .permissions import get_role

User = get_user_model()


def check_password(value):
    if re.search(r"\s", value):
        raise serializers.ValidationError("Password must not contain spaces.")
    validate_password(value)  # validators configured in settings.py
    return value


class RoleField(serializers.Field):
    """API speaks ADMIN / AUDITOR / TECHNICIAN; the database stores lowercase."""

    default_error_messages = {"invalid": "Role must be ADMIN, AUDITOR or TECHNICIAN."}

    def to_representation(self, value):
        return value.upper() if value else None

    def to_internal_value(self, data):
        if not isinstance(data, str) or data.lower() not in UserProfile.Role.values:
            self.fail("invalid")
        return data.lower()



class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)


class UserSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "username", "role"]

    def get_role(self, obj):
        role = get_role(obj)
        return role.upper() if role else None


class UserCreateSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    role = RoleField()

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


class UserUpdateSerializer(serializers.Serializer):
    """PATCH: any of username / password / role."""

    username = serializers.CharField(max_length=150, required=False)
    password = serializers.CharField(write_only=True, trim_whitespace=False, required=False)
    role = RoleField(required=False)

    def validate_username(self, value):
        others = User.objects.filter(username__iexact=value).exclude(pk=self.context["user"].pk)
        if others.exists():
            raise serializers.ValidationError("A user with this username already exists.")
        return value

    def validate_password(self, value):
        return check_password(value)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide at least one of username, password or role.")
        return attrs



class PalletSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="item_name", read_only=True)
    location = serializers.CharField(source="location.label", default=None, read_only=True)
    loaded_by = serializers.CharField(source="loaded_by.username", default=None, read_only=True)

    class Meta:
        model = Pallet
        fields = ["id", "pallet_number", "barcode", "product_name", "quantity",
                  "location", "loaded_by", "loaded_at"]


class LocationSerializer(serializers.ModelSerializer):
    code = serializers.CharField(source="label", read_only=True)
    is_occupied = serializers.SerializerMethodField()
    state = serializers.SerializerMethodField()
    pallet = serializers.SerializerMethodField()

    class Meta:
        model = Location
        fields = ["code", "row", "column", "is_transfer_point", "is_occupied", "state", "pallet"]

    def _pallet(self, obj):
        return getattr(obj, "pallet", None)  # reverse one-to-one; None when empty

    def get_is_occupied(self, obj):
        return (not obj.is_transfer_point) and self._pallet(obj) is not None

    def get_state(self, obj):  # text state so colour is never the only signal
        if obj.is_transfer_point:
            return "transfer"
        return "occupied" if self._pallet(obj) else "free"

    def get_pallet(self, obj):
        pallet = self._pallet(obj)
        return PalletSerializer(pallet).data if pallet else None


class LoadSerializer(serializers.Serializer):
    pallet_number = serializers.CharField(max_length=50)
    barcode = serializers.CharField(max_length=100)
    product_name = serializers.CharField(max_length=200, source="item_name")
    quantity = serializers.IntegerField(min_value=1, max_value=1_000_000)
    destination_location = serializers.CharField(max_length=2, source="location")

    def validate_pallet_number(self, value):
        if Pallet.objects.filter(pallet_number=value, unloaded_at__isnull=True).exists():
            raise serializers.ValidationError("This pallet number is already in the warehouse.")
        return value

    def validate_barcode(self, value):
        if Pallet.objects.filter(barcode=value, unloaded_at__isnull=True).exists():
            raise serializers.ValidationError("This barcode is already in the warehouse.")
        return value

    def validate_destination_location(self, value):
        return value.strip().upper()


class UnloadSerializer(serializers.Serializer):
    location = serializers.CharField(max_length=2)

    def validate_location(self, value):
        return value.strip().upper()


class ShuttleSerializer(serializers.ModelSerializer):
    battery_percentage = serializers.IntegerField(source="battery_percent", read_only=True)

    class Meta:
        model = Shuttle
        fields = ["identifier", "status", "battery_percentage"]