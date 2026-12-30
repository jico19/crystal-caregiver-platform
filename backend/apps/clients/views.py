from datetime import date

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authorizations.models import Authorization
from apps.authorizations.serializers import (
    AuthorizationCreateSerializer,
    AuthorizationSerializer,
)
from apps.care.models import CarePlan, CareSchedule, CaregiverClientAssignment
from apps.care.serializers import CarePlanSerializer, CareScheduleSerializer
from apps.compliance.notifications import notify_state_admins
from apps.core.middleware import get_client_ip
from apps.core.permissions import IsClient
from apps.documents.models import DocumentType
from apps.documents.services import (
    allocate_document_upload,
    upload_document_file,
)
from apps.documents.validators import (
    sanitize_upload_filename,
    validate_uploaded_bytes,
)

from .models import Client
from .serializers import (
    ClientSerializer,
    ClientIntakeSerializer,
    ClientAgreementSerializer,
    SignAgreementSerializer,
)
from .services import (
    submit_client_intake,
    sign_client_agreement,
    list_latest_client_agreements,
)


class ClientMeView(APIView):
    """
    GET /api/v1/clients/me - Returns demographic profile for
    authenticated client.
    """

    permission_classes = [IsClient]

    def get(self, request):
        client = get_object_or_404(Client, id=request.user)
        return Response(ClientSerializer(client).data)

    def patch(self, request):
        client = get_object_or_404(Client, id=request.user)
        serializer = ClientSerializer(client, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class ClientIntakeView(APIView):
    """
    POST /api/v1/clients/intake - Submits digital intake packet and
    consent signature.
    """

    permission_classes = [IsClient]

    def post(self, request):
        serializer = ClientIntakeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        client, created = submit_client_intake(
            owner=request.user,
            validated_data=serializer.validated_data,
        )
        return Response(
            ClientSerializer(client).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class ClientAgreementsListView(APIView):
    """
    GET /api/v1/clients/me/agreements - Lists agreements on file for the
    client (deduplicated by key).
    """

    permission_classes = [IsClient]

    def get(self, request):
        agreements = list_latest_client_agreements(owner=request.user)
        return Response(ClientAgreementSerializer(agreements, many=True).data)


class ClientAgreementSignView(APIView):
    """
    POST /api/v1/clients/me/agreements/{key}/sign - Digitally signs
    legal agreement.
    """

    permission_classes = [IsClient]

    def post(self, request, key):
        serializer = SignAgreementSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        client = get_object_or_404(Client, id=request.user)
        agreement = sign_client_agreement(
            client=client,
            key=key,
            validated_data=serializer.validated_data,
        )
        return Response(
            ClientAgreementSerializer(agreement).data,
            status=status.HTTP_201_CREATED,
        )


class ClientAuthorizationsView(APIView):
    """
    GET /api/v1/clients/me/authorizations, POST
    /api/v1/clients/me/authorizations
    """

    permission_classes = [IsClient]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):

        auths = Authorization.objects.filter(
            client_id=request.user.id, deleted_at__isnull=True
        )
        return Response(AuthorizationSerializer(auths, many=True).data)

    def post(self, request):
        client = get_object_or_404(Client, id=request.user)
        uploaded_file = request.FILES.get("file")

        if uploaded_file is not None:
            try:
                safe_name = sanitize_upload_filename(uploaded_file.name)
            except ValueError as exc:
                return Response(
                    {"detail": str(exc)},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            raw_bytes = uploaded_file.read()
            is_valid, err_msg = validate_uploaded_bytes(raw_bytes, safe_name)
            if not is_valid:
                return Response(
                    {"detail": err_msg},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            start_raw = request.data.get("start_date")
            end_raw = request.data.get("end_date")
            if not start_raw or not end_raw:
                return Response(
                    {"detail": "start_date and end_date are required."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                start_date = date.fromisoformat(str(start_raw))
                end_date = date.fromisoformat(str(end_raw))
            except ValueError:
                return Response(
                    {"detail": "Dates must be in YYYY-MM-DD format."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if end_date < start_date:
                return Response(
                    {"detail": "end_date cannot be earlier than start_date."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            doc_type, _ = DocumentType.objects.get_or_create(
                name="Authorization Notice",
                defaults={
                    "for_role": "client",
                    "requires_expiration": True,
                    "description": (
                        "Medicaid or MCO Prior Authorization Notice of Decision"
                    ),
                },
            )
            intent = allocate_document_upload(
                owner=request.user,
                document_type=doc_type,
                validated_data={
                    "filename": safe_name,
                    "content_type": uploaded_file.content_type
                    or "application/pdf",
                    "expiration_date": end_date,
                },
            )
            upload_document_file(
                document=intent.document,
                validated_bytes=raw_bytes,
                actor=request.user,
                ip_address=get_client_ip(request),
                user_agent=request.META.get("HTTP_USER_AGENT", ""),
                request_id=getattr(request, "request_id", None),
            )
            notes_text = (request.data.get("notes") or "").strip()
            auth = Authorization.objects.create(
                client=client,
                state=client.state,
                authorization_number=(
                    f"PENDING-{str(intent.document.id)[:8].upper()}"
                ),
                service_description=(
                    notes_text or "Submitted Authorization Notice"
                )[:150],
                start_date=start_date,
                end_date=end_date,
                status="pending",
                source="client",
                document=intent.document,
            )
            notify_state_admins(
                client.state,
                type="authorization_submitted",
                title=(
                    f"Authorization Notice Uploaded: "
                    f"{client.first_name} {client.last_name}"
                ),
                body=(
                    f"Coverage {start_date} to {end_date}. "
                    "Review document to transcribe PA number and units."
                ),
                reference_id=auth.id,
            )
            return Response(
                AuthorizationSerializer(auth).data,
                status=status.HTTP_201_CREATED,
            )

        serializer = AuthorizationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        document = serializer.validated_data.get("document")
        if document is not None and (
            document.owner_id != request.user.id
            or document.deleted_at is not None
        ):
            return Response(
                {"detail": "Document does not belong to this client."},
                status=status.HTTP_403_FORBIDDEN,
            )

        caregiver = serializer.validated_data.get("caregiver")
        if caregiver is not None:
            is_assigned = CaregiverClientAssignment.objects.filter(
                client=client,
                caregiver=caregiver,
                ended_at__isnull=True,
            ).exists()
            if (
                not is_assigned
                or caregiver.state_id != client.state_id
                or caregiver.deleted_at is not None
            ):
                return Response(
                    {"detail": "Caregiver is not actively assigned to this client."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        auth = serializer.save(
            client=client, state=client.state, source="client"
        )
        return Response(
            AuthorizationSerializer(auth).data, status=status.HTTP_201_CREATED
        )


class ClientCarePlanView(APIView):
    """GET /api/v1/clients/me/care-plan"""

    permission_classes = [IsClient]

    def get(self, request):

        plan = CarePlan.objects.filter(
            client_id=request.user.id, deleted_at__isnull=True
        ).first()
        if not plan:
            return Response({"care_plan": None}, status=status.HTTP_200_OK)
        return Response(
            {"care_plan": CarePlanSerializer(plan).data},
            status=status.HTTP_200_OK,
        )


class ClientScheduleView(APIView):
    """GET /api/v1/clients/me/schedule"""

    permission_classes = [IsClient]

    def get(self, request):

        schedules = CareSchedule.objects.filter(
            client_id=request.user.id, deleted_at__isnull=True
        )
        return Response(CareScheduleSerializer(schedules, many=True).data)
