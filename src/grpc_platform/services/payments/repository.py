from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from grpc_platform.db.models import AccountModel, PaymentModel
from grpc_platform.errors import ConflictError, NotFoundError, PreconditionFailedError


@dataclass
class PaymentRecord:
    id: str
    from_account_id: str
    to_account_id: str
    amount_minor: int
    currency: str
    status: str
    idempotency_key: str
    description: str
    failure_reason: str
    created_at: datetime
    updated_at: datetime


class PaymentRepository(Protocol):
    def get(self, payment_id: str) -> PaymentRecord | None: ...
    def get_by_idempotency_key(self, key: str) -> PaymentRecord | None: ...
    def list_by_account(
        self,
        account_id: str,
        limit: int,
        offset: int,
    ) -> tuple[list[PaymentRecord], int]: ...
    def create_and_transfer(self, record: PaymentRecord) -> tuple[PaymentRecord, bool]:
        """Atomically transfer balance and persist payment.

        Returns (payment_record, created_new). If idempotency_key already exists,
        returns (existing_record, False) without modifying balances.
        """
        ...

    def update_status(
        self,
        payment_id: str,
        status: str,
        failure_reason: str = "",
    ) -> PaymentRecord: ...


def _to_record(model: PaymentModel) -> PaymentRecord:
    return PaymentRecord(
        id=model.id,
        from_account_id=model.from_account_id,
        to_account_id=model.to_account_id,
        amount_minor=model.amount_minor,
        currency=model.currency,
        status=model.status,
        idempotency_key=model.idempotency_key,
        description=model.description,
        failure_reason=model.failure_reason,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


class SqlPaymentRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def get(self, payment_id: str) -> PaymentRecord | None:
        with self._session_factory() as session:
            model = session.get(PaymentModel, payment_id)
            return _to_record(model) if model is not None else None

    def get_by_idempotency_key(self, key: str) -> PaymentRecord | None:
        with self._session_factory() as session:
            stmt = select(PaymentModel).where(PaymentModel.idempotency_key == key)
            model = session.scalar(stmt)
            return _to_record(model) if model is not None else None

    def list_by_account(
        self,
        account_id: str,
        limit: int,
        offset: int,
    ) -> tuple[list[PaymentRecord], int]:
        with self._session_factory() as session:
            cond = or_(
                PaymentModel.from_account_id == account_id,
                PaymentModel.to_account_id == account_id,
            )
            total = int(
                session.scalar(select(func.count()).select_from(PaymentModel).where(cond)) or 0
            )
            rows = session.scalars(
                select(PaymentModel)
                .where(cond)
                .order_by(PaymentModel.created_at.desc())
                .limit(limit)
                .offset(offset)
            ).all()
            return [_to_record(r) for r in rows], total

    def create_and_transfer(self, record: PaymentRecord) -> tuple[PaymentRecord, bool]:
        with self._session_factory() as session:
            existing = session.scalar(
                select(PaymentModel).where(PaymentModel.idempotency_key == record.idempotency_key)
            )
            if existing is not None:
                return _to_record(existing), False

            ordered_ids = sorted([record.from_account_id, record.to_account_id])
            locked = session.scalars(
                select(AccountModel)
                .where(AccountModel.id.in_(ordered_ids))
                .order_by(AccountModel.id)
                .with_for_update()
            ).all()
            by_id = {acc.id: acc for acc in locked}

            sender = by_id.get(record.from_account_id)
            if sender is None:
                raise NotFoundError(f"sender account {record.from_account_id} not found")
            receiver = by_id.get(record.to_account_id)
            if receiver is None:
                raise NotFoundError(f"receiver account {record.to_account_id} not found")

            if sender.status != "ACTIVE":
                raise PreconditionFailedError(f"sender account {sender.id} is {sender.status}")
            if receiver.status != "ACTIVE":
                raise PreconditionFailedError(
                    f"receiver account {receiver.id} is {receiver.status}"
                )
            if sender.currency != record.currency or receiver.currency != record.currency:
                raise PreconditionFailedError(
                    f"currency mismatch: sender={sender.currency}, "
                    f"receiver={receiver.currency}, payment={record.currency}"
                )
            if sender.balance_minor < record.amount_minor:
                raise PreconditionFailedError("insufficient funds")

            sender.balance_minor -= record.amount_minor
            receiver.balance_minor += record.amount_minor

            model = PaymentModel(
                id=record.id,
                from_account_id=record.from_account_id,
                to_account_id=record.to_account_id,
                amount_minor=record.amount_minor,
                currency=record.currency,
                status=record.status,
                idempotency_key=record.idempotency_key,
                description=record.description,
                failure_reason=record.failure_reason,
                created_at=record.created_at,
                updated_at=record.updated_at,
            )
            session.add(model)
            try:
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                race_existing = self.get_by_idempotency_key(record.idempotency_key)
                if race_existing is not None:
                    return race_existing, False
                raise ConflictError("payment conflict") from exc

            session.refresh(model)
            return _to_record(model), True

    def update_status(
        self,
        payment_id: str,
        status: str,
        failure_reason: str = "",
    ) -> PaymentRecord:
        with self._session_factory() as session:
            model = session.get(PaymentModel, payment_id)
            if model is None:
                raise NotFoundError(f"payment {payment_id} not found")
            model.status = status
            if failure_reason:
                model.failure_reason = failure_reason
            session.commit()
            session.refresh(model)
            return _to_record(model)
