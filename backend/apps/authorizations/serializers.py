from rest_framework import serializers
from .models import Authorization

def _validate_authorization_fields(attrs, instance=None):
    start_date = attrs.get(
        "start_date", instance.start_date if instance else None
    )
    end_date = attrs.get(
        "end_date", instance.end_date if instance else None
    )
    if start_date and end_date and end_date < start_date:
        raise serializers.ValidationError(
            {"end_date": "End date cannot be earlier than start date."}
        )

    for field in ("total_units_authorized", "units_used", "max_weekly_hours"):
        value = attrs.get(field)
        if value is not None and value < 0:
            raise serializers.ValidationError(
                {field: "Value cannot be negative."}
            )
    return attrs


class AuthorizationSerializer(serializers.ModelSerializer):
    client_name = serializers.SerializerMethodField()
    client_medicaid_number = serializers.CharField(source="client.medicaid_number", read_only=True)
    state_code = serializers.CharField(source="state.code", read_only=True)
    remaining_units = serializers.ReadOnlyField()
    burndown_percentage = serializers.ReadOnlyField()

    class Meta:
        model = Authorization
        fields = [
            "id", "client_id", "client_name", "client_medicaid_number",
            "state_id", "state_code", "caregiver_id",
            "authorization_number", "hcpcs_code", "service_description",
            "unit_type", "total_units_authorized", "units_used", "remaining_units",
            "burndown_percentage", "max_weekly_hours", "start_date", "end_date",
            "status", "source", "reviewed_at", "document_id", "created_at", "updated_at"
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        return _validate_authorization_fields(attrs, self.instance)

    def get_client_name(self, obj):
        return f"{obj.client.first_name} {obj.client.last_name}"

class AuthorizationCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Authorization
        fields = [
            "authorization_number", "hcpcs_code", "service_description",
            "unit_type", "total_units_authorized", "max_weekly_hours",
            "start_date", "end_date", "caregiver", "document"
        ]

    def validate(self, attrs):
        return _validate_authorization_fields(attrs, self.instance)
