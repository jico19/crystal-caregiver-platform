from datetime import date

from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status, permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.care.models import CaregiverClientAssignment, CarePlan, CareSchedule
from apps.care.serializers import CarePlanSerializer, CareScheduleSerializer
from apps.clients.serializers import CaregiverAssignedClientSerializer
from apps.core.permissions import IsCaregiver
from apps.documents.services import (
    CAREGIVER_CREDENTIAL_POLICY,
    calculate_document_compliance,
)

from .models import Caregiver, CaregiverApplication
from .serializers import (
    CaregiverProfileSerializer,
    CaregiverApplicationSerializer,
    CaregiverApplyPublicSerializer,
)
from .services import compute_content_hash


class ApplyPublicView(APIView):
    """
    POST /api/v1/caregivers/apply-public - Atomic applicant onboarding.
    """

    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = CaregiverApplyPublicSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        application = serializer.save()
        return Response(
            {
                "application_id": str(application.id),
                "status": application.status,
            },
            status=status.HTTP_201_CREATED,
        )


class CaregiverMeProfileView(APIView):
    """GET /api/v1/caregivers/me, PATCH /api/v1/caregivers/me/profile"""

    permission_classes = [IsCaregiver]

    def get(self, request):
        caregiver = get_object_or_404(Caregiver, id=request.user)
        return Response(CaregiverProfileSerializer(caregiver).data)

    def patch(self, request):
        caregiver = get_object_or_404(Caregiver, id=request.user)
        serializer = CaregiverProfileSerializer(
            caregiver, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class CaregiverMeApplicationView(APIView):
    """GET /api/v1/caregivers/me/application"""

    permission_classes = [IsCaregiver]

    def get(self, request):
        caregiver = get_object_or_404(Caregiver, id=request.user)
        app = (
            CaregiverApplication.objects.filter(
                caregiver=caregiver, deleted_at__isnull=True
            )
            .order_by("-submitted_at")
            .first()
        )
        if not app:
            return Response(
                {"detail": "No active application found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(CaregiverApplicationSerializer(app).data)


class CaregiverApplicationResubmitView(APIView):
    """POST /api/v1/caregivers/applications/resubmit"""

    permission_classes = [IsCaregiver]

    def post(self, request):
        caregiver = get_object_or_404(Caregiver, id=request.user)
        app = (
            CaregiverApplication.objects.filter(
                caregiver=caregiver, deleted_at__isnull=True
            )
            .order_by("-submitted_at")
            .first()
        )
        if app and app.status in ("approved", "onboarding"):
            return Response(
                {
                    "detail": (
                        "Approved or onboarding applications "
                        "cannot be resubmitted."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        signature_data = request.data.get("signature_data")
        signed_name = request.data.get(
            "signed_name", f"{caregiver.first_name} {caregiver.last_name}"
        )

        if not signature_data:
            return Response(
                {"detail": "signature_data is required for resubmission."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        profile_fields = (
            "first_name",
            "last_name",
            "phone",
            "address",
            "date_of_birth",
            "ssn_last4",
        )
        updated_fields = []
        for field in profile_fields:
            val = request.data.get(field)
            if val is not None and val != "":
                setattr(caregiver, field, val)
                updated_fields.append(field)
        if updated_fields:
            caregiver.save(update_fields=updated_fields)

        now = timezone.now()
        version = (app.version + 1) if app else 1
        payload_to_hash = {
            "email": request.user.email,
            "first_name": caregiver.first_name,
            "last_name": caregiver.last_name,
            "state_id": caregiver.state_id,
            "date_of_birth": str(caregiver.date_of_birth or ""),
            "ssn_last4": caregiver.ssn_last4 or "",
        }
        content_hash = compute_content_hash(
            payload_to_hash, signed_name, now.isoformat()
        )
        new_app = CaregiverApplication.objects.create(
            caregiver=caregiver,
            state=caregiver.state,
            status="submitted",
            submitted_at=now,
            signature_data=signature_data,
            signed_name=signed_name,
            signed_at=now,
            version=version,
            content_hash=content_hash,
        )
        return Response(
            {
                "application_id": str(new_app.id),
                "status": new_app.status,
                "version": new_app.version,
                "application": CaregiverApplicationSerializer(new_app).data,
            },
            status=status.HTTP_201_CREATED,
        )


class CaregiverCredentialStatusView(APIView):
    """GET /api/v1/caregivers/me/credential-status"""

    permission_classes = [IsCaregiver]

    def get(self, request):
        caregiver = get_object_or_404(Caregiver, id=request.user)
        result = calculate_document_compliance(
            owner=request.user,
            state=caregiver.state,
            role="caregiver",
            evaluation_date=date.today(),
            policy=CAREGIVER_CREDENTIAL_POLICY,
        )

        return Response(
            {
                "compliant": result.compliant,
                "missing_requirements": [
                    item.name for item in result.missing_types
                ],
                "expiring_soon": [item.name for item in result.expiring_soon],
                "expired": [item.name for item in result.expired],
                "approved": [item.name for item in result.approved],
            }
        )


class CaregiverAssignedClientsView(APIView):
    """GET /api/v1/caregivers/me/clients"""

    permission_classes = [IsCaregiver]

    def get(self, request):
        caregiver = get_object_or_404(Caregiver, id=request.user)

        assignments = CaregiverClientAssignment.objects.filter(
            caregiver=caregiver,
            ended_at__isnull=True,
            client__deleted_at__isnull=True,
        ).select_related("client", "client__state")

        payload = []
        for assignment in assignments:
            item = CaregiverAssignedClientSerializer(assignment.client).data
            item["assignment_role"] = assignment.role
            payload.append(item)
        return Response(payload)


class CaregiverClientCarePlanView(APIView):
    """GET /api/v1/caregivers/me/clients/{client_id}/care-plan"""

    permission_classes = [IsCaregiver]

    def get(self, request, client_id):
        caregiver = get_object_or_404(Caregiver, id=request.user)

        # Ensure assignment exists
        is_assigned = CaregiverClientAssignment.objects.filter(
            caregiver=caregiver, client_id=client_id, ended_at__isnull=True
        ).exists()

        if (
            not is_assigned
            and getattr(request.user.role, "name", None) != "super_admin"
        ):
            return Response(
                {
                    "detail": (
                        "Not authorized to view care plan "
                        "for unassigned client."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        care_plan = get_object_or_404(
            CarePlan, client_id=client_id, deleted_at__isnull=True
        )
        return Response(CarePlanSerializer(care_plan).data)


class CaregiverClientScheduleView(APIView):
    """GET /api/v1/caregivers/me/clients/{client_id}/schedule"""

    permission_classes = [IsCaregiver]

    def get(self, request, client_id):
        caregiver = get_object_or_404(Caregiver, id=request.user)

        is_assigned = CaregiverClientAssignment.objects.filter(
            caregiver=caregiver, client_id=client_id, ended_at__isnull=True
        ).exists()

        if (
            not is_assigned
            and getattr(request.user.role, "name", None) != "super_admin"
        ):
            return Response(
                {
                    "detail": (
                        "Not authorized to view schedule "
                        "for unassigned client."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        schedules = CareSchedule.objects.filter(
            client_id=client_id, deleted_at__isnull=True
        )
        if getattr(request.user.role, "name", None) != "super_admin":
            schedules = schedules.filter(
                Q(caregiver=caregiver) | Q(caregiver__isnull=True)
            )
        return Response(CareScheduleSerializer(schedules, many=True).data)


class CaregiverMyScheduleView(APIView):
    """GET /api/v1/caregivers/me/schedule - Own confirmed weekly shifts."""

    permission_classes = [IsCaregiver]

    def get(self, request):
        caregiver = get_object_or_404(
            Caregiver, id=request.user, deleted_at__isnull=True
        )
        schedules = CareSchedule.objects.filter(
            caregiver=caregiver, deleted_at__isnull=True
        ).select_related("state", "caregiver")
        return Response(CareScheduleSerializer(schedules, many=True).data)
