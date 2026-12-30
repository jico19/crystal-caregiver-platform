from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status, permissions, generics
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.serializers import UserSerializer
from apps.authorizations.models import Authorization
from apps.care.models import CaregiverClientAssignment
from apps.care.serializers import CaregiverClientAssignmentSerializer
from apps.caregivers.models import Caregiver, CaregiverApplication
from apps.caregivers.serializers import (
    CaregiverProfileSerializer,
    CaregiverApplicationSerializer,
)
from apps.caregivers.services import review_caregiver_application
from apps.clients.models import Client, ClientReferral, ClientAgreement
from apps.clients.serializers import (
    ClientAgreementSerializer,
    ClientSerializer,
    ClientReferralSerializer,
)
from apps.clients.services import admit_client
from apps.compliance.audit import record_audit_log
from apps.compliance.models import Announcement
from apps.compliance.serializers import AnnouncementSerializer
from apps.core.middleware import get_client_ip
from apps.core.mixins import ScopedStateQuerySetMixin
from apps.core.models import State, Role
from apps.core.pagination import StandardResultsSetPagination
from apps.core.permissions import IsStateScopedAdmin, IsSuperAdmin
from apps.documents.models import Document
from apps.documents.serializers import DocumentSerializer
from apps.documents.services import (
    ADMIN_CAREGIVER_POLICY,
    CAREGIVER_CREDENTIAL_POLICY,
    calculate_document_compliance,
)
from apps.training.models import TrainingEnrollment, TrainingCourse
from apps.training.serializers import TrainingEnrollmentSerializer

from .serializers import (
    CaregiverApplicationReviewActionSerializer,
    ClientAdmissionActionSerializer,
)

User = get_user_model()


class AdminDashboardView(APIView):
    """GET /api/v1/admin/dashboard - Real-time state metrics."""

    permission_classes = [IsStateScopedAdmin]

    def get(self, request):
        user = request.user
        role_name = getattr(user.role, "name", None)
        state_id = user.state_id if role_name == "administrator" else None

        state_param = request.query_params.get("state")
        selected_state_id = state_id
        if not selected_state_id and state_param and state_param != "all":
            state_obj = State.objects.filter(
                Q(slug__iexact=state_param)
                | Q(code__iexact=state_param)
                | Q(name__iexact=state_param)
            ).first()
            if state_obj:
                selected_state_id = state_obj.id

        cg_qs = Caregiver.objects.filter(deleted_at__isnull=True)
        cl_qs = Client.objects.filter(deleted_at__isnull=True)
        app_qs = CaregiverApplication.objects.filter(deleted_at__isnull=True)
        ref_qs = ClientReferral.objects.filter(deleted_at__isnull=True)
        doc_qs = Document.objects.filter(deleted_at__isnull=True)
        auth_qs = Authorization.objects.filter(deleted_at__isnull=True)

        if selected_state_id:
            cg_qs = cg_qs.filter(state_id=selected_state_id)
            cl_qs = cl_qs.filter(state_id=selected_state_id)
            app_qs = app_qs.filter(state_id=selected_state_id)
            ref_qs = ref_qs.filter(state_id=selected_state_id)
            doc_qs = doc_qs.filter(state_id=selected_state_id)
            auth_qs = auth_qs.filter(state_id=selected_state_id)

        thirty_days = date.today() + timedelta(days=30)
        expiring_docs_count = doc_qs.filter(
            status="approved",
            expiration_date__lte=thirty_days,
            expiration_date__gte=date.today(),
        ).count()

        active_caregivers = cg_qs.count()
        active_clients = cl_qs.filter(status="active").count()
        pending_clients = cl_qs.filter(status="pending").count()
        pending_apps = app_qs.filter(status="submitted").count()
        pending_review_docs = doc_qs.filter(status="pending_review").count()
        pending_refs = ref_qs.filter(status="new").count()
        active_auths = auth_qs.filter(status="active").count()

        recent_intakes = [
            {
                "id": str(c.pk),
                "first_name": c.first_name,
                "last_name": c.last_name,
                "state_code": c.state.code if c.state_id else None,
                "status": c.status,
                "created_at": c.created_at.isoformat() if c.created_at else None,
            }
            for c in cl_qs.select_related("state").order_by("-created_at")[:5]
        ]

        open_tasks = []
        for app in app_qs.filter(status="submitted").select_related("caregiver", "state").order_by("-submitted_at")[:4]:
            open_tasks.append({
                "id": f"app-{app.id}",
                "type": "application",
                "title": f"Review {app.caregiver.first_name} {app.caregiver.last_name}",
                "subtitle": f"Caregiver Application · {app.state.code}",
                "link": f"/admin/caregivers/{app.id}",
                "status": app.status,
                "created_at": app.submitted_at.isoformat() if app.submitted_at else None,
            })
        for doc in doc_qs.filter(status="pending_review").select_related("document_type", "owner", "state").order_by("-created_at")[:3]:
            open_tasks.append({
                "id": f"doc-{doc.id}",
                "type": "document",
                "title": f"Verify {doc.document_type.name}",
                "subtitle": f"{doc.owner.email} · {doc.state.code}",
                "link": "/admin/documents",
                "status": doc.status,
                "created_at": doc.created_at.isoformat() if doc.created_at else None,
            })
        for ref in ref_qs.filter(status="new").select_related("state").order_by("-created_at")[:3]:
            open_tasks.append({
                "id": f"ref-{ref.id}",
                "type": "referral",
                "title": f"Contact {ref.first_name} {ref.last_name}",
                "subtitle": f"Referral ({ref.referral_source or 'Website'}) · {ref.state.code}",
                "link": "/admin/referrals",
                "status": ref.status,
                "created_at": ref.created_at.isoformat() if ref.created_at else None,
            })

        ann_qs = Announcement.objects.filter(
            active=True, deleted_at__isnull=True
        )
        if selected_state_id:
            ann_qs = ann_qs.filter(
                Q(state_id=selected_state_id) | Q(state__isnull=True)
            )
        ann_qs = ann_qs.filter(audience__in=["all", "administrator"]).order_by(
            "-created_at"
        )[:10]
        announcements_data = AnnouncementSerializer(ann_qs, many=True).data

        # Real 6-month trajectory ending with current month
        today = timezone.localdate()
        monthly_trends = []
        month_names = [
            "Jan", "Feb", "Mar", "Apr", "May", "Jun",
            "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
        ]
        for offset in range(5, -1, -1):
            total_months = (today.year * 12 + today.month - 1) - offset
            yr, mo_idx = divmod(total_months, 12)
            mo = mo_idx + 1
            monthly_trends.append({
                "month": month_names[mo_idx],
                "referrals": ref_qs.filter(
                    created_at__year=yr, created_at__month=mo
                ).count(),
                "applications": app_qs.filter(
                    submitted_at__year=yr, submitted_at__month=mo
                ).count(),
            })

        return Response(
            {
                "state_scope": selected_state_id or "ALL",
                "active_caregivers": active_caregivers,
                "active_clients": active_clients,
                "pending_clients": pending_clients,
                "pending_applications": pending_apps,
                "pending_referrals": pending_refs,
                "expiring_documents": expiring_docs_count,
                "pending_documents": pending_review_docs,
                "active_authorizations": active_auths,
                "metrics": {
                    "total_caregivers": active_caregivers,
                    "total_clients": active_clients,
                    "pending_applications": pending_apps,
                    "pending_documents": pending_review_docs,
                    "new_referrals": pending_refs,
                    "pending_compliance": expiring_docs_count + pending_review_docs,
                },
                "monthly_trends": monthly_trends,
                "recent_intakes": recent_intakes,
                "open_tasks": open_tasks,
                "announcements": announcements_data,
            }
        )


class AdminReportsView(APIView):
    """GET /api/v1/admin/reports - Operational reports snapshot."""

    permission_classes = [IsStateScopedAdmin]

    def get(self, request):
        states = State.objects.filter(active=True)
        if request.user.role.name == "administrator" and request.user.state_id:
            states = states.filter(id=request.user.state_id)
        state_ids = list(states.values_list("id", flat=True))
        today = date.today()
        thirty_days = today + timedelta(days=30)

        by_state = []
        for s in states:
            by_state.append(
                {
                    "state_code": s.code,
                    "state_name": s.name,
                    "caregivers_count": Caregiver.objects.filter(
                        state=s, deleted_at__isnull=True
                    ).count(),
                    "clients_count": Client.objects.filter(
                        state=s, deleted_at__isnull=True
                    ).count(),
                    "open_referrals": ClientReferral.objects.filter(
                        state=s, status="new", deleted_at__isnull=True
                    ).count(),
                    "active_authorizations": Authorization.objects.filter(
                        state=s, status="active", deleted_at__isnull=True
                    ).count(),
                }
            )

        # Caregiver compliance
        cg_qs = Caregiver.objects.filter(
            state_id__in=state_ids, deleted_at__isnull=True
        ).select_related("id", "state")
        compliance_rows = []
        compliant_count = 0
        for cg in cg_qs:
            res = calculate_document_compliance(
                owner=cg.id,
                state=cg.state,
                role="caregiver",
                evaluation_date=today,
                policy=CAREGIVER_CREDENTIAL_POLICY,
            )
            if res.compliant:
                compliant_count += 1
            compliance_rows.append({
                "caregiver_id": str(cg.pk),
                "name": f"{cg.first_name} {cg.last_name}".strip(),
                "email": cg.id.email if cg.id_id else None,
                "state_code": cg.state.code if cg.state_id else None,
                "missing": len(res.missing_types),
                "expired": len(res.expired),
                "expiring_soon": len(res.expiring_soon),
                "valid": len(res.approved),
                "compliant": res.compliant,
                "missing_names": [item.name for item in res.missing_types],
            })

        # Expiring / expired credentials
        caregiver_map = {str(cg.pk): cg for cg in cg_qs}
        exp_docs = Document.objects.filter(
            state_id__in=state_ids,
            deleted_at__isnull=True,
            expiration_date__isnull=False,
            expiration_date__lte=thirty_days,
            status__in=("approved", "expired"),
        ).select_related("document_type", "state", "owner").order_by("expiration_date")
        cred_rows = []
        for doc in exp_docs:
            cg = caregiver_map.get(str(doc.owner_id))
            if not cg:
                continue
            days_remaining = (doc.expiration_date - today).days
            cred_rows.append({
                "caregiver_id": str(doc.owner_id),
                "caregiver_name": f"{cg.first_name} {cg.last_name}".strip(),
                "document_name": doc.document_type.name,
                "state_code": doc.state.code if doc.state_id else None,
                "expiration_date": doc.expiration_date.isoformat(),
                "status": "expired" if days_remaining < 0 else "expiring_soon",
                "days_remaining": days_remaining,
            })

        # In-service training completion
        courses = TrainingCourse.objects.filter(active=True).order_by("name")
        training_rows = []
        enr_qs = TrainingEnrollment.objects.filter(
            caregiver__state_id__in=state_ids,
            caregiver__deleted_at__isnull=True,
        )
        for course in courses:
            course_enrs = enr_qs.filter(course=course)
            enrolled = course_enrs.count()
            completed = course_enrs.filter(status="completed").count()
            if enrolled == 0:
                continue
            training_rows.append({
                "course_id": course.id,
                "name": course.name,
                "state_code": "ALL" if len(state_ids) > 1 else (states[0].code if states else "—"),
                "enrolled": enrolled,
                "completed": completed,
                "completion_pct": round((completed / enrolled) * 100),
            })

        # Client authorizations
        auth_qs = Authorization.objects.filter(
            state_id__in=state_ids, deleted_at__isnull=True
        ).select_related("client", "state").order_by("end_date")
        auth_summary = {
            "active": 0, "expiring_soon": 0, "expired": 0,
            "pending": 0, "rejected": 0,
        }
        auth_rows = []
        for auth in auth_qs:
            if auth.status in auth_summary:
                auth_summary[auth.status] += 1
            days_left = (auth.end_date - today).days if auth.end_date else None
            auth_rows.append({
                "authorization_number": auth.authorization_number,
                "client_name": f"{auth.client.first_name} {auth.client.last_name}".strip(),
                "state_code": auth.state.code if auth.state_id else None,
                "start_date": auth.start_date.isoformat() if auth.start_date else None,
                "end_date": auth.end_date.isoformat() if auth.end_date else None,
                "status": auth.status,
                "days_left": days_left,
            })

        # Referral sources
        ref_qs = ClientReferral.objects.filter(
            state_id__in=state_ids, deleted_at__isnull=True
        ).select_related("state")
        source_map = {}
        state_inquiries = {}
        for ref in ref_qs:
            src = ref.referral_source or "Website"
            code = ref.state.code if ref.state_id else "—"
            entry = source_map.setdefault(src, {"source": src, "count": 0, "by_state": {}})
            entry["count"] += 1
            entry["by_state"][code] = entry["by_state"].get(code, 0) + 1
            state_inquiries[code] = state_inquiries.get(code, 0) + 1
        source_rows = sorted(
            [
                {
                    "source": e["source"],
                    "count": e["count"],
                    "states": [
                        {"code": k, "count": v}
                        for k, v in sorted(e["by_state"].items())
                    ],
                }
                for e in source_map.values()
            ],
            key=lambda x: -x["count"],
        )

        recent_inquiries = [
            {
                "id": str(r.id),
                "first_name": r.first_name,
                "last_name": r.last_name,
                "state_code": r.state.code if r.state_id else None,
                "phone": r.phone,
                "email": r.email,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "status": r.status,
            }
            for r in ref_qs.order_by("-created_at")[:15]
        ]

        return Response({
            "generated_at": timezone.now().isoformat(),
            "by_state": by_state,
            "caregiver_compliance": {
                "total": len(compliance_rows),
                "compliant": compliant_count,
                "rows": compliance_rows,
            },
            "expiring_credentials": {
                "total": len(cred_rows),
                "rows": cred_rows,
            },
            "training_completion": {
                "total_courses": len(courses),
                "rows": training_rows,
            },
            "client_authorizations": {
                "summary": auth_summary,
                "rows": auth_rows,
            },
            "referral_sources": {
                "total": ref_qs.count(),
                "rows": source_rows,
            },
            "website_inquiries": {
                "total": ref_qs.count(),
                "by_state": [
                    {"code": k, "count": v}
                    for k, v in sorted(state_inquiries.items())
                ],
                "recent": recent_inquiries,
            },
        })


class AdminCaregiverListView(ScopedStateQuerySetMixin, generics.ListAPIView):
    """GET /api/v1/admin/caregivers - Paginated roster."""

    permission_classes = [IsStateScopedAdmin]
    serializer_class = CaregiverProfileSerializer
    queryset = Caregiver.objects.filter(
        deleted_at__isnull=True
    ).select_related("state", "id")

    def get_queryset(self):
        qs = super().get_queryset()
        status_param = self.request.query_params.get("status")
        if status_param and status_param != "all":
            qs = qs.filter(
                applications__status=status_param,
                applications__deleted_at__isnull=True,
            ).distinct()
        return qs.order_by("-created_at")


class AdminCaregiverAnalyticsView(APIView):
    """
    GET /api/v1/admin/caregivers/analytics - Application funnel
    conversion counts.
    """

    permission_classes = [IsStateScopedAdmin]

    def get(self, request):
        qs = CaregiverApplication.objects.filter(deleted_at__isnull=True)
        cg_qs = Caregiver.objects.filter(deleted_at__isnull=True)
        if request.user.role.name == "administrator" and request.user.state_id:
            qs = qs.filter(state_id=request.user.state_id)
            cg_qs = cg_qs.filter(state_id=request.user.state_id)

        submitted_count = qs.filter(status="submitted").count()
        under_review_count = qs.filter(status="under_review").count()
        onboarding_count = qs.filter(status="onboarding").count()
        by_state = {
            str(row["state_id"]): row["count"]
            for row in cg_qs.values("state_id").annotate(count=Count("id"))
        }

        return Response(
            {
                "total_applications": qs.count(),
                "total_caregivers": cg_qs.count(),
                "pending_applications": submitted_count + under_review_count,
                "in_onboarding": onboarding_count,
                "submitted": submitted_count,
                "under_review": under_review_count,
                "approved": qs.filter(status="approved").count(),
                "rejected": qs.filter(status="rejected").count(),
                "onboarding": onboarding_count,
                "by_state": by_state,
            }
        )


class AdminCaregiverApplicationDetailView(APIView):
    """GET /api/v1/admin/caregivers/{application_id}"""

    permission_classes = [IsStateScopedAdmin]

    def get(self, request, application_id):
        app = get_object_or_404(
            CaregiverApplication, id=application_id, deleted_at__isnull=True
        )
        if (
            request.user.role.name == "administrator"
            and app.state_id != request.user.state_id
        ):
            return Response(
                {"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN
            )

        data = CaregiverApplicationSerializer(app).data
        cg = app.caregiver
        cg_profile = CaregiverProfileSerializer(cg).data
        state = cg.state if cg.state_id else None
        cg_profile["states"] = (
            {
                "id": state.id,
                "code": state.code,
                "name": state.name,
            }
            if state
            else None
        )
        cg_user = cg.id if cg else None
        cg_profile["users"] = (
            {
                "id": cg_user.id,
                "email": cg_user.email,
                "role": cg_user.role.name if cg_user.role else None,
                "status": cg_user.status,
                "is_active": cg_user.is_active,
            }
            if cg_user
            else None
        )
        data["caregivers"] = cg_profile
        data["users"] = cg_profile["users"]
        data["states"] = cg_profile["states"]

        enrollments = TrainingEnrollment.objects.filter(
            caregiver=app.caregiver
        ).select_related("course")
        return Response(
            {
                "application": data,
                "enrollments": TrainingEnrollmentSerializer(
                    enrollments, many=True
                ).data,
            }
        )


class AdminCaregiverApplicationReviewView(APIView):
    """POST /api/v1/admin/caregivers/{application_id}/review"""

    permission_classes = [IsStateScopedAdmin]

    def post(self, request, application_id):
        app = get_object_or_404(
            CaregiverApplication, id=application_id, deleted_at__isnull=True
        )
        if (
            request.user.role.name == "administrator"
            and app.state_id != request.user.state_id
        ):
            return Response(
                {"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN
            )

        serializer = CaregiverApplicationReviewActionSerializer(
            data=request.data
        )
        serializer.is_valid(raise_exception=True)
        app = review_caregiver_application(
            app,
            actor=request.user,
            **serializer.validated_data,
            ip_address=get_client_ip(request),
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
            request_id=getattr(request, "request_id", None),
        )

        return Response(CaregiverApplicationSerializer(app).data)


class AdminCaregiverComplianceView(APIView):
    """GET /api/v1/admin/caregivers/{caregiver_id}/compliance"""

    permission_classes = [IsStateScopedAdmin]

    def get(self, request, caregiver_id):
        cg = get_object_or_404(Caregiver, id=caregiver_id)
        if (
            request.user.role.name == "administrator"
            and cg.state_id != request.user.state_id
        ):
            return Response(
                {"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN
            )

        result = calculate_document_compliance(
            owner=cg.id,
            state=cg.state,
            role="caregiver",
            evaluation_date=date.today(),
            policy=ADMIN_CAREGIVER_POLICY,
        )
        return Response(
            {
                "caregiver_id": str(cg.pk),
                "compliant": result.compliant,
                "missing_requirements": [
                    item.name for item in result.missing_types
                ],
                "approved_credentials": [
                    item.name for item in result.approved
                ],
            }
        )


class AdminCaregiverAssignmentsView(APIView):
    """GET /api/v1/admin/caregivers/{caregiver_id}/assignments"""

    permission_classes = [IsStateScopedAdmin]

    def get(self, request, caregiver_id):
        cg = get_object_or_404(Caregiver, id=caregiver_id)
        if (
            request.user.role.name == "administrator"
            and cg.state_id != request.user.state_id
        ):
            return Response(
                {"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN
            )

        assignments = CaregiverClientAssignment.objects.filter(
            caregiver=cg,
            ended_at__isnull=True,
        ).select_related("caregiver", "client")
        return Response(
            {
                "assignments": CaregiverClientAssignmentSerializer(
                    assignments, many=True
                ).data
            }
        )


class AdminClientListView(ScopedStateQuerySetMixin, generics.ListAPIView):
    """
    GET /api/v1/admin/clients - Paginated client list with search &
    filters.
    """

    permission_classes = [IsStateScopedAdmin]
    serializer_class = ClientSerializer
    queryset = Client.objects.filter(deleted_at__isnull=True).select_related(
        "state", "id"
    )

    def get_queryset(self):
        qs = super().get_queryset()
        params = getattr(
            self.request, "query_params", getattr(self.request, "GET", {})
        )
        status_param = params.get("status")
        if status_param and status_param != "all":
            qs = qs.filter(status=status_param)

        state_param = params.get("state")
        if state_param and state_param != "all":
            qs = qs.filter(
                Q(state__code__iexact=state_param)
                | Q(state__slug__iexact=state_param)
            )

        search = params.get("search")
        if search:
            qs = qs.filter(
                Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(medicaid_number__icontains=search)
                | Q(phone__icontains=search)
                | Q(id__email__icontains=search)
            )

        sort_by = params.get("sort_by")
        if sort_by == "service_start_date":
            qs = qs.order_by("service_start_date", "-created_at")
        else:
            qs = qs.order_by("-created_at")

        return qs


class AdminClientDetailView(APIView):
    """GET /api/v1/admin/clients/{client_id}"""

    permission_classes = [IsStateScopedAdmin]

    def get(self, request, client_id):
        client = get_object_or_404(
            Client, id=client_id, deleted_at__isnull=True
        )
        if (
            request.user.role.name == "administrator"
            and client.state_id != request.user.state_id
        ):
            return Response(
                {"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN
            )

        agreements = ClientAgreement.objects.filter(client_id=client.id)

        return Response(
            {
                "client": ClientSerializer(client).data,
                "agreements": ClientAgreementSerializer(
                    agreements, many=True
                ).data,
            }
        )


class AdminClientAdmissionView(APIView):
    """POST /api/v1/admin/clients/{client_id}/admission"""

    permission_classes = [IsStateScopedAdmin]

    def post(self, request, client_id):
        client = get_object_or_404(
            Client, id=client_id, deleted_at__isnull=True
        )
        if (
            request.user.role.name == "administrator"
            and client.state_id != request.user.state_id
        ):
            return Response(
                {"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN
            )

        serializer = ClientAdmissionActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        client = admit_client(
            client,
            actor=request.user,
            **serializer.validated_data,
            ip_address=get_client_ip(request),
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
            request_id=getattr(request, "request_id", None),
        )

        return Response(ClientSerializer(client).data)


class AdminReferralsListView(ScopedStateQuerySetMixin, generics.ListAPIView):
    """GET /api/v1/admin/referrals - Inbound leads pipeline."""

    permission_classes = [IsStateScopedAdmin]
    serializer_class = ClientReferralSerializer
    queryset = ClientReferral.objects.filter(
        deleted_at__isnull=True
    ).select_related("state")

    def get_queryset(self):
        qs = super().get_queryset()
        params = self.request.query_params
        if self.request.user.role.name == "super_admin":
            state_id = params.get("state_id")
            if state_id and state_id != "all":
                qs = qs.filter(state_id=state_id)
        status_param = params.get("status")
        if status_param and status_param != "all":
            qs = qs.filter(status=status_param)
        if str(params.get("unassigned", "")).lower() in ("true", "1"):
            qs = qs.filter(assigned_to__isnull=True)
        return qs.order_by("-created_at")


class AdminReferralDetailView(APIView):
    """PATCH /api/v1/admin/referrals/{referral_id}"""

    permission_classes = [IsStateScopedAdmin]

    def patch(self, request, referral_id):
        referral = get_object_or_404(
            ClientReferral, id=referral_id, deleted_at__isnull=True
        )
        if (
            request.user.role.name == "administrator"
            and referral.state_id != request.user.state_id
        ):
            return Response(
                {"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN
            )

        old_status = referral.status
        serializer = ClientReferralSerializer(
            referral, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)

        assigned_to = serializer.validated_data.get("assigned_to")
        if assigned_to is not None:
            assigned_role = getattr(assigned_to.role, "name", None)
            if assigned_role != "super_admin" and assigned_to.state_id != referral.state_id:
                return Response(
                    {"detail": "Assigned user must belong to the referral's state jurisdiction."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        converted_client = serializer.validated_data.get("converted_client")
        if converted_client is not None:
            if (
                converted_client.state_id != referral.state_id
                or converted_client.deleted_at is not None
            ):
                return Response(
                    {"detail": "Converted client must be an active client in the referral's state jurisdiction."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        with transaction.atomic():
            updated_referral = serializer.save()

            if (
                updated_referral.status == "converted"
                and updated_referral.converted_client_id is None
            ):
                candidate_email = (updated_referral.email or "").strip().lower()
                if (
                    not candidate_email
                    or User.objects.filter(email__iexact=candidate_email).exists()
                ):
                    candidate_email = (
                        f"client.{str(updated_referral.id)[:8]}"
                        "@careplatform.example.com"
                    )
                client_role, _ = Role.objects.get_or_create(name="client")
                new_user = User.objects.create_user(
                    email=candidate_email,
                    password=None,
                    role=client_role,
                    state=updated_referral.state,
                    status="active",
                )
                new_user.set_unusable_password()
                new_user.save(update_fields=["password"])
                new_client = Client.objects.create(
                    id=new_user,
                    state=updated_referral.state,
                    first_name=updated_referral.first_name,
                    last_name=updated_referral.last_name,
                    date_of_birth=date(1950, 1, 1),
                    phone=updated_referral.phone or "",
                    status="pending",
                    admission_notes=(
                        updated_referral.handled_notes
                        or updated_referral.notes
                        or ""
                    ),
                )
                updated_referral.converted_client = new_client
                updated_referral.save(update_fields=["converted_client", "updated_at"])

        record_audit_log(
            action="UPDATE_REFERRAL_STATUS",
            table_name="client_referrals",
            record_id=updated_referral.id,
            request=request,
            entity_state=updated_referral.state,
            old_values={"status": old_status},
            new_values={
                "status": updated_referral.status,
                "handled_notes": updated_referral.handled_notes,
                "converted_client_id": (
                    str(updated_referral.converted_client_id)
                    if updated_referral.converted_client_id
                    else None
                ),
            },
        )
        response_data = ClientReferralSerializer(updated_referral).data
        response_data["client_id"] = (
            str(updated_referral.converted_client_id)
            if updated_referral.converted_client_id
            else None
        )
        return Response(response_data)


class AdminReferralsAnalyticsView(APIView):
    """GET /api/v1/admin/referrals/analytics"""

    permission_classes = [IsStateScopedAdmin]

    def get(self, request):
        qs = ClientReferral.objects.filter(deleted_at__isnull=True)
        if request.user.role.name == "administrator" and request.user.state_id:
            qs = qs.filter(state_id=request.user.state_id)
        else:
            state_id = request.query_params.get("state_id")
            if state_id and state_id != "all":
                qs = qs.filter(state_id=state_id)

        total = qs.count()
        by_status = {
            "new": qs.filter(status="new").count(),
            "contacted": qs.filter(status="contacted").count(),
            "converted": qs.filter(status="converted").count(),
            "closed": qs.filter(status="closed").count(),
        }
        source_rows = (
            qs.values("referral_source")
            .annotate(
                count=Count("id"),
            )
            .order_by("-count")
        )
        conversion_rate_pct = (
            round((by_status["converted"] / total * 100), 1) if total else 0.0
        )

        return Response(
            {
                "total_referrals": total,
                "by_status": by_status,
                "by_source": [
                    {
                        "source": r["referral_source"] or "Unknown",
                        "count": r["count"],
                    }
                    for r in source_rows
                ],
                "conversion_rate_pct": conversion_rate_pct,
            }
        )


class AdminTrainingListCreateView(APIView):
    """GET/POST /api/v1/admin/training - Paginated enrollment roster."""

    permission_classes = [IsStateScopedAdmin]

    def get(self, request):
        qs = TrainingEnrollment.objects.select_related(
            "course", "caregiver", "caregiver__id", "caregiver__state"
        )
        user = request.user
        if user.role.name == "administrator" and user.state_id:
            qs = qs.filter(caregiver__state_id=user.state_id)
        status_filter = request.query_params.get("status")
        if status_filter in ("not_started", "in_progress", "completed"):
            qs = qs.filter(status=status_filter)
        qs = qs.order_by("-enrolled_at")

        page = self.paginate_queryset(qs)
        if page is not None:
            serializer = TrainingEnrollmentSerializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = TrainingEnrollmentSerializer(qs, many=True)
        return Response(serializer.data)

    @property
    def paginator(self):
        if not hasattr(self, "_paginator"):
            self._paginator = StandardResultsSetPagination()
        return self._paginator

    def paginate_queryset(self, queryset):
        return self.paginator.paginate_queryset(
            queryset, self.request, view=self
        )

    def get_paginated_response(self, data):
        return self.paginator.get_paginated_response(data)

    def post(self, request):
        user = request.user
        caregiver_id = request.data.get("caregiver_id")
        course_id = request.data.get("course_id")
        if not caregiver_id or not course_id:
            return Response(
                {"detail": "caregiver_id and course_id are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        caregiver = get_object_or_404(Caregiver, id=caregiver_id)
        if (
            user.role.name == "administrator"
            and caregiver.state_id != user.state_id
        ):
            return Response(
                {"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN
            )

        course = get_object_or_404(TrainingCourse, id=course_id)
        enrollment, created = TrainingEnrollment.objects.get_or_create(
            course=course,
            caregiver=caregiver,
            defaults={
                "status": "in_progress",
                "due_at": date.today() + timedelta(days=30),
            },
        )
        return Response(
            TrainingEnrollmentSerializer(enrollment).data,
            status=status.HTTP_201_CREATED,
        )


class AdminLegalHoldToggleView(APIView):
    """PATCH /api/v1/admin/{resource}/{id}/legal-hold"""

    permission_classes = [IsStateScopedAdmin]

    def patch(self, request, resource, id):
        model_map = {
            "clients": Client,
            "caregivers": Caregiver,
            "documents": Document,
        }
        model = model_map.get(resource)
        if not model:
            return Response(
                {"detail": f"Unknown resource '{resource}'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        obj = get_object_or_404(model, id=id)
        if (
            request.user.role.name == "administrator"
            and obj.state_id != request.user.state_id
        ):
            return Response(
                {"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN
            )

        old_hold = obj.legal_hold
        obj.legal_hold = not obj.legal_hold
        obj.save()

        record_audit_log(
            action="TOGGLE_LEGAL_HOLD",
            table_name=resource,
            record_id=obj.pk,
            request=request,
            entity_state=getattr(obj, "state", None),
            old_values={"legal_hold": old_hold},
            new_values={"legal_hold": obj.legal_hold},
        )

        return Response({"id": str(obj.pk), "legal_hold": obj.legal_hold})


class AdminRestoreEntityView(APIView):
    """POST /api/v1/admin/{resource}/{id}/restore"""

    permission_classes = [IsStateScopedAdmin]

    def post(self, request, resource, id):
        model_map = {
            "clients": Client,
            "caregivers": Caregiver,
            "documents": Document,
            "referrals": ClientReferral,
            "authorizations": Authorization,
        }
        model = model_map.get(resource)
        if not model:
            return Response(
                {"detail": f"Unknown resource '{resource}'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        obj = get_object_or_404(model, id=id)
        if (
            request.user.role.name == "administrator"
            and obj.state_id != request.user.state_id
        ):
            return Response(
                {"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN
            )

        obj.restore()

        record_audit_log(
            action="RESTORE_ENTITY",
            table_name=resource,
            record_id=obj.pk,
            request=request,
            entity_state=getattr(obj, "state", None),
            new_values={"status": "restored"},
        )

        return Response(
            {
                "message": f"{resource.rstrip('s')} restored successfully.",
                "id": str(obj.pk),
            }
        )


class AdminUsersListView(generics.ListAPIView):
    """GET /api/v1/admin/users - User management (Super Admin)."""

    permission_classes = [IsSuperAdmin]
    serializer_class = UserSerializer
    queryset = User.objects.filter(deleted_at__isnull=True).select_related(
        "role", "state"
    )

    def get_queryset(self):
        qs = super().get_queryset()
        params = self.request.query_params
        role_param = params.get("role")
        if role_param and role_param != "all":
            qs = qs.filter(role__name=role_param)
        status_param = params.get("status")
        if status_param and status_param != "all":
            qs = qs.filter(status=status_param)
        state_id = params.get("state_id")
        if state_id and state_id != "all":
            qs = qs.filter(state_id=state_id)
        return qs.order_by("-created_at")


class AdminUserStatusView(APIView):
    """POST /api/v1/admin/users/{user_id}/status"""

    permission_classes = [IsSuperAdmin]

    def post(self, request, user_id):
        target_user = get_object_or_404(User, id=user_id)
        new_status = request.data.get("status")
        if new_status not in ("active", "inactive", "suspended"):
            return Response(
                {"detail": "Invalid user status."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        old_status = target_user.status
        target_user.status = new_status
        target_user.is_active = new_status == "active"
        target_user.save()

        record_audit_log(
            action="UPDATE_USER_STATUS",
            table_name="users",
            record_id=target_user.id,
            request=request,
            entity_state=target_user.state,
            old_values={"status": old_status},
            new_values={
                "status": target_user.status,
                "is_active": target_user.is_active,
            },
        )
        return Response(UserSerializer(target_user).data)


class AdminUserRoleView(APIView):
    """POST /api/v1/admin/users/{user_id}/role"""

    permission_classes = [IsSuperAdmin]

    def post(self, request, user_id):
        target_user = get_object_or_404(User, id=user_id)
        role_name = request.data.get("role")
        role = get_object_or_404(Role, name=role_name)
        target_user.role = role
        target_user.save()
        return Response(UserSerializer(target_user).data)


class AdminUserStateView(APIView):
    """POST /api/v1/admin/users/{user_id}/state"""

    permission_classes = [IsSuperAdmin]

    def post(self, request, user_id):
        target_user = get_object_or_404(User, id=user_id)
        state_id = request.data.get("state_id")
        state = get_object_or_404(State, id=state_id) if state_id else None
        target_user.state = state
        target_user.save()
        return Response(UserSerializer(target_user).data)


class AdminUserDeleteView(APIView):
    """DELETE /api/v1/admin/users/{user_id}"""

    permission_classes = [IsSuperAdmin]

    def delete(self, request, user_id):
        target_user = get_object_or_404(User, id=user_id)
        target_user.deleted_at = timezone.now()
        target_user.deleted_by = request.user
        target_user.is_active = False
        target_user.save()
        return Response(status=status.HTTP_204_NO_CONTENT)
