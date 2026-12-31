import uuid
from datetime import UTC, datetime

from grpc_platform.errors import (
    ConflictError,
    NotFoundError,
    PreconditionFailedError,
    ValidationError,
)
from grpc_platform.kafka.events import PaymentEvent
from grpc_platform.kafka.producer import EventPublisher
from grpc_platform.services.payments.repository import PaymentRecord, PaymentRepository

SUPPORTED_CURRENCIES = {"RUB", "USD", "EUR"}
MAX_PAYMENT_MINOR = 100_000_000_00


class PaymentsLogic:
    def __init__(
        self,
        repo: PaymentRepository,
        publisher: EventPublisher | None = None,
    ) -> None:
        self._repo = repo
        self._publisher = publisher

    def create_payment(
        self,
        from_account_id: str,
        to_account_id: str,
        amount_minor: int,
        currency: str,
        idempotency_key: str,
        description: str = "",
    ) -> PaymentRecord:
        from_id = from_account_id.strip()
        to_id = to_account_id.strip()
        idem_key = idempotency_key.strip()
        desc = description.strip()

        if not from_id or not to_id:
            raise ValidationError("from_account_id and to_account_id are required")
        if from_id == to_id:
            raise ValidationError("cannot transfer to the same account")
        if amount_minor <= 0:
            raise ValidationError("payment amount must be positive")
        if amount_minor > MAX_PAYMENT_MINOR:
            raise ValidationError("payment amount exceeds single-transfer limit")
        if currency not in SUPPORTED_CURRENCIES:
            raise ValidationError(f"unsupported currency: {currency}")
        if not idem_key or len(idem_key) > 128:
            raise ValidationError("idempotency_key must be between 1 and 128 characters")
        if len(desc) > 255:
            raise ValidationError("description cannot exceed 255 characters")

        now = datetime.now(UTC)
        candidate = PaymentRecord(
            id=str(uuid.uuid4()),
            from_account_id=from_id,
            to_account_id=to_id,
            amount_minor=amount_minor,
            currency=currency,
            status="COMPLETED",
            idempotency_key=idem_key,
            description=desc,
            failure_reason="",
            created_at=now,
            updated_at=now,
        )

        record, created = self._repo.create_and_transfer(candidate)
        if not created:
            self._ensure_idempotent_match(record, candidate)
            return record

        if self._publisher is not None:
            self._publisher.publish(
                PaymentEvent(
                    event_type="payment.created",
                    payment_id=record.id,
                    from_account_id=record.from_account_id,
                    to_account_id=record.to_account_id,
                    amount_minor=record.amount_minor,
                    currency=record.currency,
                    status="PENDING",
                )
            )
            self._publisher.publish(
                PaymentEvent(
                    event_type="payment.completed",
                    payment_id=record.id,
                    from_account_id=record.from_account_id,
                    to_account_id=record.to_account_id,
                    amount_minor=record.amount_minor,
                    currency=record.currency,
                    status=record.status,
                )
            )
        return record

    def _ensure_idempotent_match(self, existing: PaymentRecord, incoming: PaymentRecord) -> None:
        same_payload = (
            existing.from_account_id == incoming.from_account_id
            and existing.to_account_id == incoming.to_account_id
            and existing.amount_minor == incoming.amount_minor
            and existing.currency == incoming.currency
        )
        if not same_payload:
            raise ConflictError(
                f"idempotency_key '{incoming.idempotency_key}' already used with different payload"
            )

    def get_payment(self, payment_id: str) -> PaymentRecord:
        if not payment_id or not payment_id.strip():
            raise ValidationError("payment_id is required")
        record = self._repo.get(payment_id.strip())
        if record is None:
            raise NotFoundError(f"payment {payment_id} not found")
        return record

    def list_payments(
        self,
        account_id: str,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[PaymentRecord], int]:
        if not account_id or not account_id.strip():
            raise ValidationError("account_id is required")
        if limit <= 0:
            limit = 20
        if limit > 100:
            raise ValidationError("limit cannot exceed 100")
        if offset < 0:
            raise ValidationError("offset cannot be negative")
        return self._repo.list_by_account(account_id.strip(), limit=limit, offset=offset)

    def cancel_payment(self, payment_id: str) -> PaymentRecord:
        record = self.get_payment(payment_id)
        if record.status != "PENDING":
            raise PreconditionFailedError(f"cannot cancel payment in status {record.status}")
        updated = self._repo.update_status(record.id, "CANCELLED")
        if self._publisher is not None:
            self._publisher.publish(
                PaymentEvent(
                    event_type="payment.failed",
                    payment_id=updated.id,
                    from_account_id=updated.from_account_id,
                    to_account_id=updated.to_account_id,
                    amount_minor=updated.amount_minor,
                    currency=updated.currency,
                    status="CANCELLED",
                    failure_reason="cancelled by requester",
                )
            )
        return updated

    def build_status_timeline(self, payment_id: str) -> list[tuple[str, str]]:
        record = self.get_payment(payment_id)
        if record.status == "PENDING":
            return [("PENDING", "payment accepted")]
        if record.status == "PROCESSING":
            return [
                ("PENDING", "payment accepted"),
                ("PROCESSING", "transfer in progress"),
            ]
        return [
            ("PENDING", "payment accepted"),
            ("PROCESSING", "transfer in progress"),
            (record.status, record.failure_reason or "settled"),
        ]
