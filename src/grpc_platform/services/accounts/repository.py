from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from grpc_platform.db.models import AccountModel
from grpc_platform.errors import ConflictError, NotFoundError


@dataclass
class AccountRecord:
    id: str
    email: str
    full_name: str
    balance_minor: int
    currency: str
    status: str
    created_at: datetime


class AccountRepository(Protocol):
    def create(self, record: AccountRecord) -> AccountRecord: ...
    def get(self, account_id: str) -> AccountRecord | None: ...
    def get_by_email(self, email: str) -> AccountRecord | None: ...
    def list(
        self,
        limit: int,
        offset: int,
        currency: str | None = None,
    ) -> tuple[list[AccountRecord], int]: ...
    def update_balance(self, account_id: str, new_balance_minor: int) -> AccountRecord: ...
    def update_status(self, account_id: str, status: str) -> AccountRecord: ...


def _to_record(model: AccountModel) -> AccountRecord:
    return AccountRecord(
        id=model.id,
        email=model.email,
        full_name=model.full_name,
        balance_minor=model.balance_minor,
        currency=model.currency,
        status=model.status,
        created_at=model.created_at,
    )


class SqlAccountRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def create(self, record: AccountRecord) -> AccountRecord:
        with self._session_factory() as session:
            model = AccountModel(
                id=record.id,
                email=record.email,
                full_name=record.full_name,
                balance_minor=record.balance_minor,
                currency=record.currency,
                status=record.status,
                created_at=record.created_at,
            )
            session.add(model)
            try:
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                raise ConflictError(f"account with email {record.email} already exists") from exc
            session.refresh(model)
            return _to_record(model)

    def get(self, account_id: str) -> AccountRecord | None:
        with self._session_factory() as session:
            model = session.get(AccountModel, account_id)
            return _to_record(model) if model is not None else None

    def get_by_email(self, email: str) -> AccountRecord | None:
        with self._session_factory() as session:
            stmt = select(AccountModel).where(AccountModel.email == email)
            model = session.scalar(stmt)
            return _to_record(model) if model is not None else None

    def list(
        self,
        limit: int,
        offset: int,
        currency: str | None = None,
    ) -> tuple[list[AccountRecord], int]:
        with self._session_factory() as session:
            base = select(AccountModel)
            count_stmt = select(func.count()).select_from(AccountModel)
            if currency is not None:
                base = base.where(AccountModel.currency == currency)
                count_stmt = count_stmt.where(AccountModel.currency == currency)

            total = int(session.scalar(count_stmt) or 0)
            rows = session.scalars(
                base.order_by(AccountModel.created_at.desc()).limit(limit).offset(offset)
            ).all()
            return [_to_record(r) for r in rows], total

    def update_balance(self, account_id: str, new_balance_minor: int) -> AccountRecord:
        with self._session_factory() as session:
            model = session.get(AccountModel, account_id)
            if model is None:
                raise NotFoundError(f"account {account_id} not found")
            model.balance_minor = new_balance_minor
            session.commit()
            session.refresh(model)
            return _to_record(model)

    def update_status(self, account_id: str, status: str) -> AccountRecord:
        with self._session_factory() as session:
            model = session.get(AccountModel, account_id)
            if model is None:
                raise NotFoundError(f"account {account_id} not found")
            model.status = status
            session.commit()
            session.refresh(model)
            return _to_record(model)
