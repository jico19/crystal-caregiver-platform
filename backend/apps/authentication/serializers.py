from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password as django_validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from apps.core.models import Role, State

PUBLIC_REGISTRATION_ROLES = ("caregiver", "client")

User = get_user_model()

class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    """Custom SimpleJWT serializer providing user metadata in token and response."""
    username_field = User.USERNAME_FIELD

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["user_id"] = str(user.id)
        token["role"] = user.role.name if user.role else None
        token["state_id"] = user.state_id
        token["email"] = user.email
        return token

    def validate(self, attrs):
        if self.username_field in attrs and isinstance(attrs[self.username_field], str):
            attrs[self.username_field] = attrs[self.username_field].strip().lower()
        data = super().validate(attrs)
        user = self.user

        if user.status != "active" or user.deleted_at is not None:
            raise serializers.ValidationError(
                {"detail": "User account is suspended or inactive."}
            )

        data["user_id"] = str(user.id)
        data["role"] = user.role.name if user.role else None
        data["state_id"] = user.state_id
        return data

class UserSerializer(serializers.ModelSerializer):
    role = serializers.CharField(source="role.name", read_only=True)
    state_id = serializers.IntegerField(source="state.id", read_only=True, allow_null=True)
    state_code = serializers.CharField(source="state.code", read_only=True, allow_null=True)
    state_name = serializers.CharField(source="state.name", read_only=True, allow_null=True)

    class Meta:
        model = User
        fields = ["id", "email", "role", "state_id", "state_code", "state_name", "status", "created_at"]
        read_only_fields = ["id", "created_at"]

class UserRegisterSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=8)
    role = serializers.CharField(default="caregiver")
    state_id = serializers.IntegerField(required=False, allow_null=True)
    first_name = serializers.CharField(max_length=100, required=False, allow_blank=True, allow_null=True)
    last_name = serializers.CharField(max_length=100, required=False, allow_blank=True, allow_null=True)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True, allow_null=True)

    def validate_email(self, value):
        norm_email = value.strip().lower()
        if User.objects.filter(email__iexact=norm_email).exists():
            raise serializers.ValidationError("An account with this email address already exists.")
        return norm_email

    def validate_password(self, value):
        try:
            django_validate_password(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))
        return value

    def validate_role(self, value):
        if value not in PUBLIC_REGISTRATION_ROLES:
            raise serializers.ValidationError(
                "Public registration is restricted to caregiver and client roles."
            )
        return value

    def create(self, validated_data):
        email = validated_data["email"]
        password = validated_data["password"]
        role_name = validated_data.get("role", "caregiver")
        state_id = validated_data.get("state_id")
        first_name = (validated_data.get("first_name") or "").strip()
        last_name = (validated_data.get("last_name") or "").strip()
        phone = (validated_data.get("phone") or "").strip()

        role, _ = Role.objects.get_or_create(
            name=role_name,
            defaults={"description": f"Role for {role_name}"}
        )

        state = None
        if state_id:
            try:
                state = State.objects.get(id=state_id)
            except State.DoesNotExist:
                raise serializers.ValidationError({"state_id": "Invalid state ID provided."})
        elif role_name == "caregiver" and (first_name or last_name):
            state = State.objects.filter(active=True).order_by("id").first()

        user = User.objects.create_user(
            email=email,
            password=password,
            role=role,
            state=state,
            status="active",
        )

        if role_name == "caregiver" and state is not None:
            from apps.caregivers.models import Caregiver

            Caregiver.objects.get_or_create(
                id=user,
                defaults={
                    "state": state,
                    "first_name": first_name or email.split("@")[0],
                    "last_name": last_name or "Caregiver",
                    "phone": phone,
                },
            )
        return user
