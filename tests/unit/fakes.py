import copy
from dataclasses import replace

from grpc_platform.errors import NotFoundError, PreconditionFailedError
from grpc_platform.kafka.events import PaymentEvent
from grpc_platform.services.accounts.repository import AccountRecord
from grpc_platform.services.notifications.repository import NotificationRecord
from grpc_platform.services.payments.repository import PaymentRecord


class InMemoryAccountRepo:
    def __init__(self) -> None:
        self._items: dict[str, AccountRecord] = {}

    def create(self, record: AccountRecord) -> AccountRecord:
        stored = copy.deepcopy(record)
        self._items[stored.id] = stored
        return copy.deepcopy(stored)

    def get(self, account_id: str) -> AccountRecord | None:
        rec = self._items.get(account_id)
        return copy.deepcopy(rec) if rec is not None else None

    def get_by_email(self, email: str) -> AccountRecord | None:
        for rec in self._items.values():
            if rec.email == email:
                return copy.deepcopy(rec)
        return None

    def list(
        self,
        limit: int,
        offset: int,
        currency: str | None = None,
    ) -> tuple[list[AccountRecord], int]:
        rows = list(self._items.values())
        if currency is not None:
            rows = [r for r in rows if r.currency == currency]
        rows.sort(key=lambda r: r.created_at, reverse=True)
        total = len(rows)
        return [copy.deepcopy(r) for r in rows[offset : offset + limit]], total

    def update_balance(self, account_id: str, new_balance_minor: int) -> AccountRecord:
        rec = self._items.get(account_id)
        if rec is None:
            raise NotFoundError(f"account {account_id} not found")
        updated = replace(rec, balance_minor=new_balance_minor)
        self._items[account_id] = updated
        return copy.deepcopy(updated)

    def update_status(self, account_id: str, status: str) -> AccountRecord:
        rec = self._items.get(account_id)
        if rec is None:
            raise NotFoundError(f"account {account_id} not found")
        updated = replace(rec, status=status)
        self._items[account_id] = updated
        return copy.deepcopy(updated)


class InMemoryPaymentRepo:
    def __init__(self, accounts_repo: InMemoryAccountRepo) -> None:
        self._accounts = accounts_repo
        self._items: dict[str, PaymentRecord] = {}
        self._by_idem: dict[str, str] = {}

    def get(self, payment_id: str) -> PaymentRecord | None:
        rec = self._items.get(payment_id)
        return copy.deepcopy(rec) if rec is not None else None

    def get_by_idempotency_key(self, key: str) -> PaymentRecord | None:
        pid = self._by_idem.get(key)
        return self.get(pid) if pid is not None else None

    def list_by_account(
        self,
        account_id: str,
        limit: int,
        offset: int,
    ) -> tuple[list[PaymentRecord], int]:
        rows = [
            r
            for r in self._items.values()
            if r.from_account_id == account_id or r.to_account_id == account_id
        ]
        rows.sort(key=lambda r: r.created_at, reverse=True)
        total = len(rows)
        return [copy.deepcopy(r) for r in rows[offset : offset + limit]], total

    def create_and_transfer(self, record: PaymentRecord) -> tuple[PaymentRecord, bool]:
        existing = self.get_by_idempotency_key(record.idempotency_key)
        if existing is not None:
            return existing, False

        sender = self._accounts.get(record.from_account_id)
        if sender is None:
            raise NotFoundError(f"sender account {record.from_account_id} not found")
        receiver = self._accounts.get(record.to_account_id)
        if receiver is None:
            raise NotFoundError(f"receiver account {record.to_account_id} not found")

        if sender.status != "ACTIVE":
            raise PreconditionFailedError(f"sender account {sender.id} is {sender.status}")
        if receiver.status != "ACTIVE":
            raise PreconditionFailedError(f"receiver account {receiver.id} is {receiver.status}")
        if sender.currency != record.currency or receiver.currency != record.currency:
            raise PreconditionFailedError("currency mismatch")
        if sender.balance_minor < record.amount_minor:
            raise PreconditionFailedError("insufficient funds")

        self._accounts.update_balance(sender.id, sender.balance_minor - record.amount_minor)
        self._accounts.update_balance(receiver.id, receiver.balance_minor + record.amount_minor)

        stored = copy.deepcopy(record)
        self._items[stored.id] = stored
        self._by_idem[stored.idempotency_key] = stored.id
        return copy.deepcopy(stored), True

    def insert_raw(self, record: PaymentRecord) -> PaymentRecord:
        stored = copy.deepcopy(record)
        self._items[stored.id] = stored
        self._by_idem[stored.idempotency_key] = stored.id
        return copy.deepcopy(stored)

    def update_status(
        self,
        payment_id: str,
        status: str,
        failure_reason: str = "",
    ) -> PaymentRecord:
        rec = self._items.get(payment_id)
        if rec is None:
            raise NotFoundError(f"payment {payment_id} not found")
        updated = replace(rec, status=status, failure_reason=failure_reason or rec.failure_reason)
        self._items[payment_id] = updated
        return copy.deepcopy(updated)


class InMemoryNotificationRepo:
    def __init__(self) -> None:
        self._items: dict[str, NotificationRecord] = {}
        self._seen_keys: set[tuple[str, str]] = set()

    def save_if_new(self, record: NotificationRecord) -> NotificationRecord | None:
        key = (record.event_id, record.account_id)
        if key in self._seen_keys:
            return None
        self._seen_keys.add(key)
        stored = copy.deepcopy(record)
        self._items[stored.id] = stored
        return copy.deepcopy(stored)

    def list_by_account(
        self,
        account_id: str,
        unread_only: bool,
        limit: int,
        offset: int,
    ) -> tuple[list[NotificationRecord], int]:
        rows = [r for r in self._items.values() if r.account_id == account_id]
        if unread_only:
            rows = [r for r in rows if not r.is_read]
        rows.sort(key=lambda r: r.created_at, reverse=True)
        total = len(rows)
        return [copy.deepcopy(r) for r in rows[offset : offset + limit]], total

    def mark_as_read(self, notification_id: str) -> NotificationRecord:
        rec = self._items.get(notification_id)
        if rec is None:
            raise NotFoundError(f"notification {notification_id} not found")
        updated = replace(rec, is_read=True)
        self._items[notification_id] = updated
        return copy.deepcopy(updated)

    def count_unread(self, account_id: str) -> int:
        return sum(1 for r in self._items.values() if r.account_id == account_id and not r.is_read)


class RecordingEventPublisher:
    def __init__(self) -> None:
        self.events: list[PaymentEvent] = []

    def publish(self, event: PaymentEvent) -> None:
        self.events.append(event)
