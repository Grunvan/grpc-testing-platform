import uuid
from datetime import UTC, datetime

from grpc_platform.errors import ValidationError
from grpc_platform.kafka.events import PaymentEvent
from grpc_platform.services.notifications.repository import (
    NotificationRecord,
    NotificationRepository,
)


def _format_amount(minor_units: int, currency: str) -> str:
    return f"{minor_units / 100:.2f} {currency}"


class NotificationsLogic:
    def __init__(self, repo: NotificationRepository) -> None:
        self._repo = repo

    def handle_payment_event(self, event: PaymentEvent) -> list[NotificationRecord]:
        created: list[NotificationRecord] = []
        amount_str = _format_amount(event.amount_minor, event.currency)
        now = datetime.now(UTC)

        targets: list[tuple[str, str, str]] = []
        if event.event_type == "payment.created":
            targets.append(
                (
                    event.from_account_id,
                    "PAYMENT_CREATED",
                    f"Payment {event.payment_id} for {amount_str} initiated",
                )
            )
        elif event.event_type == "payment.completed":
            targets.append(
                (
                    event.from_account_id,
                    "PAYMENT_COMPLETED",
                    f"Sent {amount_str} (payment {event.payment_id})",
                )
            )
            targets.append(
                (
                    event.to_account_id,
                    "PAYMENT_COMPLETED",
                    f"Received {amount_str} (payment {event.payment_id})",
                )
            )
        elif event.event_type == "payment.failed":
            reason = f": {event.failure_reason}" if event.failure_reason else ""
            targets.append(
                (
                    event.from_account_id,
                    "PAYMENT_FAILED",
                    f"Payment {event.payment_id} for {amount_str} failed{reason}",
                )
            )

        for account_id, ntype, message in targets:
            saved = self._repo.save_if_new(
                NotificationRecord(
                    id=str(uuid.uuid4()),
                    event_id=event.event_id,
                    account_id=account_id,
                    payment_id=event.payment_id,
                    notification_type=ntype,
                    message=message,
                    is_read=False,
                    created_at=now,
                )
            )
            if saved is not None:
                created.append(saved)
        return created

    def list_notifications(
        self,
        account_id: str,
        unread_only: bool = False,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[NotificationRecord], int]:
        if not account_id or not account_id.strip():
            raise ValidationError("account_id is required")
        if limit <= 0:
            limit = 20
        if limit > 100:
            raise ValidationError("limit cannot exceed 100")
        if offset < 0:
            raise ValidationError("offset cannot be negative")
        return self._repo.list_by_account(
            account_id=account_id.strip(),
            unread_only=unread_only,
            limit=limit,
            offset=offset,
        )

    def mark_as_read(self, notification_id: str) -> NotificationRecord:
        if not notification_id or not notification_id.strip():
            raise ValidationError("notification_id is required")
        return self._repo.mark_as_read(notification_id.strip())

    def get_unread_count(self, account_id: str) -> int:
        if not account_id or not account_id.strip():
            raise ValidationError("account_id is required")
        return self._repo.count_unread(account_id.strip())
