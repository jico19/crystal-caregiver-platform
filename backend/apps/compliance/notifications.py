import logging

from django.contrib.auth import get_user_model
from django.db.models import Q

from .models import Notification

logger = logging.getLogger(__name__)
User = get_user_model()


def create_notification(
    user,
    *,
    type: str,
    title: str,
    body: str,
    reference_id=None,
):
    """Best-effort in-app notification creation. Never blocks primary workflow."""
    if user is None:
        return None
    try:
        return Notification.objects.create(
            user=user,
            type=type,
            title=title[:200],
            body=body,
            reference_id=str(reference_id) if reference_id is not None else None,
        )
    except Exception:
        logger.exception("Failed to create notification '%s' for user %s", type, getattr(user, "pk", None))
        return None


def notify_state_admins(
    state,
    *,
    type: str,
    title: str,
    body: str,
    reference_id=None,
):
    """Notify super_admins and regional administrators assigned to `state`."""
    try:
        admin_filter = Q(role__name="super_admin")
        if state is not None:
            admin_filter |= Q(role__name="administrator", state=state)
        admins = User.objects.filter(
            admin_filter,
            status="active",
            is_active=True,
            deleted_at__isnull=True,
        ).distinct()
        created = []
        for admin_user in admins:
            notif = create_notification(
                admin_user,
                type=type,
                title=title,
                body=body,
                reference_id=reference_id,
            )
            if notif is not None:
                created.append(notif)
        return created
    except Exception:
        logger.exception("Failed to notify state admins for event '%s'", type)
        return []
