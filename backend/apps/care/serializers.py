from rest_framework import serializers
from .models import CarePlan, CarePlanActivity, CareSchedule, CaregiverClientAssignment
from apps.caregivers.models import Caregiver
from apps.clients.models import Client

class CaregiverBriefSerializer(serializers.ModelSerializer):
    class Meta:
        model = Caregiver
        fields = ["id", "first_name", "last_name", "phone"]

class ClientBriefSerializer(serializers.ModelSerializer):
    class Meta:
        model = Client
        fields = ["id", "first_name", "last_name", "phone"]

class CarePlanActivitySerializer(serializers.ModelSerializer):
    class Meta:
        model = CarePlanActivity
        fields = ["id", "task", "frequency", "notes", "sort_order"]

class CarePlanSerializer(serializers.ModelSerializer):
    activities = CarePlanActivitySerializer(many=True, read_only=True)
    daily_activities = CarePlanActivitySerializer(source="activities", many=True, read_only=True)
    plan_status = serializers.CharField(source="status", read_only=True)
    client_name = serializers.SerializerMethodField()

    class Meta:
        model = CarePlan
        fields = [
            "id", "client_id", "state_id", "caregiver_id", "status", "plan_status",
            "effective_date", "primary_nurse", "emergency_protocol",
            "activities", "daily_activities", "client_name", "created_at", "updated_at"
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_client_name(self, obj):
        try:
            profile = getattr(obj.client, "client_profile", None)
            if profile:
                return f"{profile.first_name} {profile.last_name}"
            return obj.client.email
        except Exception:
            return "Client"

class CareScheduleSerializer(serializers.ModelSerializer):
    state_code = serializers.CharField(source="state.code", read_only=True)
    caregiver_name = serializers.SerializerMethodField()
    hours = serializers.SerializerMethodField()

    class Meta:
        model = CareSchedule
        fields = [
            "id", "client_id", "caregiver_id", "caregiver_name",
            "state_id", "state_code", "day_of_week",
            "start_time", "end_time", "hours", "service", "notes", "status", "created_at"
        ]
        read_only_fields = ["id", "created_at"]

    def get_caregiver_name(self, obj):
        if obj.caregiver_id and obj.caregiver:
            return f"{obj.caregiver.first_name} {obj.caregiver.last_name}"
        return None

    def get_hours(self, obj):
        if not obj.start_time or not obj.end_time:
            return 0
        start_mins = obj.start_time.hour * 60 + obj.start_time.minute
        end_mins = obj.end_time.hour * 60 + obj.end_time.minute
        if end_mins <= start_mins:
            return 0
        return round((end_mins - start_mins) / 60, 1)

class CaregiverClientAssignmentSerializer(serializers.ModelSerializer):
    caregiver_name = serializers.SerializerMethodField()
    client_name = serializers.SerializerMethodField()
    caregivers = CaregiverBriefSerializer(source="caregiver", read_only=True)
    clients = ClientBriefSerializer(source="client", read_only=True)

    class Meta:
        model = CaregiverClientAssignment
        fields = [
            "id", "caregiver_id", "caregiver_name", "client_id", "client_name",
            "caregivers", "clients",
            "role", "assigned_at", "ended_at", "created_at"
        ]
        read_only_fields = ["id", "assigned_at", "created_at"]

    def get_caregiver_name(self, obj):
        return f"{obj.caregiver.first_name} {obj.caregiver.last_name}"

    def get_client_name(self, obj):
        return f"{obj.client.first_name} {obj.client.last_name}"
