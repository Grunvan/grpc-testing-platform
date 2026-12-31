from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from grpc_platform.db.models import NotificationModel
from grpc_platform.errors import NotFoundError


@dataclass
class NotificationRecord:
    id: str
    event_id: str
    account_id: str
    payment_id: str
    notification_type: str
    message: str
    is_read: bool
    created_at: datetime


class NotificationRepository(Protocol):
    def save_if_new(self, record: NotificationRecord) -> NotificationRecord | None: ...
    def list_by_account(
        self,
        account_id: str,
        unread_only: bool,
        limit: int,
        offset: int,
    ) -> tuple[list[NotificationRecord], int]: ...
    def mark_as_read(self, notification_id: str) -> NotificationRecord: ...
    def count_unread(self, account_id: str) -> int: ...


def _to_record(model: NotificationModel) -> NotificationRecord:
    return NotificationRecord(
        id=model.id,
        event_id=model.event_id,
        account_id=model.account_id,
        payment_id=model.payment_id,
        notification_type=model.notification_type,
        message=model.message,
        is_read=model.is_read,
        created_at=model.created_at,
    )


class SqlNotificationRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def save_if_new(self, record: NotificationRecord) -> NotificationRecord | None:
        with self._session_factory() as session:
            model = NotificationModel(
                id=record.id,
                event_id=record.event_id,
                account_id=record.account_id,
                payment_id=record.payment_id,
                notification_type=record.notification_type,
                message=record.message,
                is_read=record.is_read,
                created_at=record.created_at,
            )
            session.add(model)
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                return None
            session.refresh(model)
            return _to_record(model)

    def list_by_account(
        self,
        account_id: str,
        unread_only: bool,
        limit: int,
        offset: int,
    ) -> tuple[list[NotificationRecord], int]:
        with self._session_factory() as session:
            stmt = select(NotificationModel).where(NotificationModel.account_id == account_id)
            count_stmt = (
                select(func.count())
                .select_from(NotificationModel)
                .where(NotificationModel.account_id == account_id)
            )
            if unread_only:
                stmt = stmt.where(NotificationModel.is_read.is_(False))
                count_stmt = count_stmt.where(NotificationModel.is_read.is_(False))

            total = int(session.scalar(count_stmt) or 0)
            rows = session.scalars(
                stmt.order_by(NotificationModel.created_at.desc()).limit(limit).offset(offset)
            ).all()
            return [_to_record(r) for r in rows], total

    def mark_as_read(self, notification_id: str) -> NotificationRecord:
        with self._session_factory() as session:
            model = session.get(NotificationModel, notification_id)
            if model is None:
                raise NotFoundError(f"notification {notification_id} not found")
            model.is_read = True
            session.commit()
            session.refresh(model)
            return _to_record(model)

    def count_unread(self, account_id: str) -> int:
        with self._session_factory() as session:
            stmt = (
                select(func.count())
                .select_from(NotificationModel)
                .where(
                    NotificationModel.account_id == account_id,
                    NotificationModel.is_read.is_(False),
                )
            )
            return int(session.scalar(stmt) or 0)
