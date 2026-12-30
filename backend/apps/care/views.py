from datetime import date

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status, permissions
from rest_framework.views import APIView
from rest_framework.response import Response
from apps.core.permissions import IsStateScopedAdmin
from apps.clients.models import Client
from apps.caregivers.models import Caregiver
from apps.compliance.audit import record_audit_log
from apps.compliance.notifications import create_notification
from apps.documents.services import (
    CAREGIVER_CREDENTIAL_POLICY,
    calculate_document_compliance,
)
from .models import CarePlan, CarePlanActivity, CareSchedule, CaregiverClientAssignment
from .serializers import (
    CarePlanSerializer,
    CareScheduleSerializer,
    CaregiverClientAssignmentSerializer,
)

class AdminClientCarePlanView(APIView):
    """GET/PUT /api/v1/admin/clients/{client_id}/care-plan"""
    permission_classes = [IsStateScopedAdmin]

    def get(self, request, client_id):
        client = get_object_or_404(Client, id=client_id)
        if request.user.role.name == "administrator" and client.state_id != request.user.state_id:
            return Response({"detail": "Forbidden: Client outside state jurisdiction."}, status=status.HTTP_403_FORBIDDEN)

        plan = CarePlan.objects.filter(client_id=client.pk, deleted_at__isnull=True).first()
        if not plan:
            return Response({"care_plan": None}, status=status.HTTP_200_OK)
        return Response({"care_plan": CarePlanSerializer(plan).data}, status=status.HTTP_200_OK)

    @transaction.atomic
    def put(self, request, client_id):
        client = get_object_or_404(Client, id=client_id, deleted_at__isnull=True)
        if request.user.role.name == "administrator" and client.state_id != request.user.state_id:
            return Response({"detail": "Forbidden: Client outside state jurisdiction."}, status=status.HTTP_403_FORBIDDEN)

        data = request.data
        caregiver_id = data.get("caregiver_id") or None
        if caregiver_id:
            caregiver = Caregiver.objects.filter(
                id=caregiver_id, deleted_at__isnull=True
            ).first()
            if not caregiver or caregiver.state_id != client.state_id:
                return Response(
                    {"detail": "Caregiver must exist in the client's state jurisdiction."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        defaults = {
            "state": client.state,
            "caregiver_id": caregiver_id,
            "primary_nurse": (data.get("primary_nurse") or "").strip() or "Unassigned",
            "emergency_protocol": (data.get("emergency_protocol") or "").strip() or "Call 911",
            "created_by": request.user,
            "status": data.get("status", "active"),
            "deleted_at": None,
            "deleted_by": None,
        }
        if data.get("effective_date"):
            defaults["effective_date"] = data["effective_date"]

        plan, created = CarePlan.objects.update_or_create(
            client_id=client.pk,
            defaults=defaults,
        )

        if "activities" in data:
            activities_data = data.get("activities") or []
            plan.activities.all().delete()
            for idx, act in enumerate(activities_data):
                CarePlanActivity.objects.create(
                    care_plan=plan,
                    task=act.get("task", ""),
                    frequency=act.get("frequency", "Daily"),
                    notes=act.get("notes", ""),
                    sort_order=act.get("sort_order", idx),
                )

        record_audit_log(
            action="CREATE_CARE_PLAN" if created else "UPDATE_CARE_PLAN",
            table_name="care_plans",
            record_id=plan.id,
            request=request,
            entity_state=client.state,
            new_values={
                "status": plan.status,
                "primary_nurse": plan.primary_nurse,
                "effective_date": str(plan.effective_date),
            },
        )

        return Response({"care_plan": CarePlanSerializer(plan).data}, status=status.HTTP_200_OK)

class AdminClientScheduleCreateView(APIView):
    """GET/POST /api/v1/admin/clients/{client_id}/schedule"""
    permission_classes = [IsStateScopedAdmin]

    def get(self, request, client_id):
        client = get_object_or_404(Client, id=client_id)
        if request.user.role.name == "administrator" and client.state_id != request.user.state_id:
            return Response({"detail": "Forbidden: Client outside state jurisdiction."}, status=status.HTTP_403_FORBIDDEN)

        schedules = CareSchedule.objects.filter(client_id=client.pk, deleted_at__isnull=True)
        return Response({"schedule": CareScheduleSerializer(schedules, many=True).data})

    def post(self, request, client_id):
        client = get_object_or_404(Client, id=client_id, deleted_at__isnull=True)
        if request.user.role.name == "administrator" and client.state_id != request.user.state_id:
            return Response({"detail": "Forbidden: Client outside state jurisdiction."}, status=status.HTTP_403_FORBIDDEN)

        data = request.data
        day_of_week = data.get("day_of_week")
        start_time = data.get("start_time")
        end_time = data.get("end_time")
        if not day_of_week or not start_time or not end_time:
            return Response(
                {"detail": "day_of_week, start_time, and end_time are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        valid_days = {choice[0] for choice in CareSchedule.DAYS_OF_WEEK}
        if day_of_week not in valid_days:
            return Response(
                {"detail": "Invalid day_of_week."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if str(end_time) <= str(start_time):
            return Response(
                {"detail": "end_time must be after start_time."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        caregiver_id = data.get("caregiver_id") or None
        if caregiver_id:
            caregiver = Caregiver.objects.filter(
                id=caregiver_id, deleted_at__isnull=True
            ).first()
            if not caregiver or caregiver.state_id != client.state_id:
                return Response(
                    {"detail": "Caregiver must exist in the client's state jurisdiction."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        schedule = CareSchedule.objects.create(
            client_id=client.pk,
            caregiver_id=caregiver_id,
            state=client.state,
            day_of_week=day_of_week,
            start_time=start_time,
            end_time=end_time,
            service=data.get("service") or data.get("service_type", "Personal Care"),
            notes=data.get("notes", ""),
            status=data.get("status", "scheduled"),
        )
        return Response({"schedule": CareScheduleSerializer(schedule).data}, status=status.HTTP_201_CREATED)

class AdminClientScheduleDeleteView(APIView):
    """DELETE /api/v1/admin/clients/{client_id}/schedule/{schedule_id}"""
    permission_classes = [IsStateScopedAdmin]

    def delete(self, request, client_id, schedule_id):
        schedule = get_object_or_404(CareSchedule, id=schedule_id, client_id=client_id, deleted_at__isnull=True)
        if request.user.role.name == "administrator" and schedule.state_id != request.user.state_id:
            return Response({"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN)

        schedule.soft_delete(request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)

class AdminClientAssignmentView(APIView):
    """GET/POST /api/v1/admin/clients/{client_id}/assignments, DELETE /api/v1/admin/clients/{client_id}/assignments/{caregiver_id}"""
    permission_classes = [IsStateScopedAdmin]

    def get(self, request, client_id):
        client = get_object_or_404(Client, id=client_id)
        if request.user.role.name == "administrator" and client.state_id != request.user.state_id:
            return Response({"detail": "Forbidden: Client outside state jurisdiction."}, status=status.HTTP_403_FORBIDDEN)

        assignments = CaregiverClientAssignment.objects.filter(
            client=client,
            ended_at__isnull=True,
        ).select_related("caregiver", "client")
        return Response({"assignments": CaregiverClientAssignmentSerializer(assignments, many=True).data})

    def post(self, request, client_id):
        client = get_object_or_404(Client, id=client_id, deleted_at__isnull=True)
        caregiver_id = request.data.get("caregiver_id")
        role = request.data.get("role", "primary")
        caregiver = get_object_or_404(Caregiver, id=caregiver_id, deleted_at__isnull=True)

        # Enforce state boundary
        if request.user.role.name == "administrator" and client.state_id != request.user.state_id:
            return Response({"detail": "Forbidden: Client outside state jurisdiction."}, status=status.HTTP_403_FORBIDDEN)

        if caregiver.state_id != client.state_id:
            return Response({"detail": "Caregiver state jurisdiction does not match client state."}, status=status.HTTP_400_BAD_REQUEST)

        # Unified compliance check including expiration dates
        compliance = calculate_document_compliance(
            owner=caregiver.id,
            state=client.state,
            role="caregiver",
            evaluation_date=date.today(),
            policy=CAREGIVER_CREDENTIAL_POLICY,
        )
        missing = [item.name for item in compliance.missing_types]
        expired = [item.name for item in compliance.expired]
        if not compliance.compliant:
            return Response(
                {
                    "detail": "Caregiver cannot be assigned: Missing or expired mandatory compliance credentials.",
                    "missing_requirements": missing,
                    "expired_requirements": expired,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        assignment, created = CaregiverClientAssignment.objects.update_or_create(
            caregiver=caregiver,
            client=client,
            ended_at__isnull=True,
            defaults={
                "role": role,
                "assigned_by": request.user,
                "assigned_at": timezone.now(),
            }
        )
        create_notification(
            caregiver.id,
            type="caregiver_assignment",
            title=f"New Client Assignment: {client.first_name} {client.last_name}",
            body=f"You have been assigned as {role} caregiver for {client.first_name} {client.last_name}.",
            reference_id=assignment.id,
        )
        create_notification(
            client.id,
            type="caregiver_assignment",
            title="Caregiver Assigned to Your Care Team",
            body=f"{caregiver.first_name} {caregiver.last_name} has been assigned as your {role} caregiver.",
            reference_id=assignment.id,
        )
        return Response(CaregiverClientAssignmentSerializer(assignment).data, status=status.HTTP_201_CREATED)

    def delete(self, request, client_id, caregiver_id):
        assignment = get_object_or_404(
            CaregiverClientAssignment,
            client_id=client_id,
            caregiver_id=caregiver_id,
            ended_at__isnull=True,
        )
        if request.user.role.name == "administrator" and assignment.client.state_id != request.user.state_id:
            return Response({"detail": "Forbidden: Client outside state jurisdiction."}, status=status.HTTP_403_FORBIDDEN)

        assignment.ended_at = timezone.now()
        assignment.save()
        return Response({"message": "Assignment terminated."}, status=status.HTTP_200_OK)
