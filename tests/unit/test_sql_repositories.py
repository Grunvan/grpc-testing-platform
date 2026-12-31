from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from grpc_platform.db.models import Base
from grpc_platform.errors import ConflictError, NotFoundError, PreconditionFailedError
from grpc_platform.services.accounts.repository import AccountRecord, SqlAccountRepository
from grpc_platform.services.notifications.repository import (
    NotificationRecord,
    SqlNotificationRepository,
)
from grpc_platform.services.payments.repository import PaymentRecord, SqlPaymentRepository


@pytest.fixture
def session_factory() -> sessionmaker[Session]:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def _acc(acc_id: str, email: str, balance: int = 10_000, currency: str = "RUB") -> AccountRecord:
    return AccountRecord(
        id=acc_id,
        email=email,
        full_name="Test User",
        balance_minor=balance,
        currency=currency,
        status="ACTIVE",
        created_at=datetime.now(UTC),
    )


@pytest.mark.db
@pytest.mark.smoke
def test_sql_account_repo_crud_and_duplicate_email(
    session_factory: sessionmaker[Session],
) -> None:
    repo = SqlAccountRepository(session_factory)
    created = repo.create(_acc("a1", "a1@test.dev", 5_000))
    assert repo.get("a1") is not None
    assert repo.get_by_email("a1@test.dev") is not None
    assert created.balance_minor == 5_000

    with pytest.raises(ConflictError):
        repo.create(_acc("a2", "a1@test.dev", 1_000))

    updated = repo.update_balance("a1", 9_000)
    assert updated.balance_minor == 9_000
    frozen = repo.update_status("a1", "FROZEN")
    assert frozen.status == "FROZEN"

    rows, total = repo.list(limit=10, offset=0, currency="RUB")
    assert total == 1
    assert len(rows) == 1

    with pytest.raises(NotFoundError):
        repo.update_balance("missing", 100)
    with pytest.raises(NotFoundError):
        repo.update_status("missing", "ACTIVE")


@pytest.mark.db
@pytest.mark.regression
def test_sql_payment_repo_transfer_idempotency_and_errors(
    session_factory: sessionmaker[Session],
) -> None:
    acc_repo = SqlAccountRepository(session_factory)
    pay_repo = SqlPaymentRepository(session_factory)
    acc_repo.create(_acc("s1", "s1@test.dev", 20_000, "RUB"))
    acc_repo.create(_acc("r1", "r1@test.dev", 5_000, "RUB"))

    now = datetime.now(UTC)
    p = PaymentRecord(
        id="p1",
        from_account_id="s1",
        to_account_id="r1",
        amount_minor=7_500,
        currency="RUB",
        status="COMPLETED",
        idempotency_key="idem-sql-1",
        description="test",
        failure_reason="",
        created_at=now,
        updated_at=now,
    )
    saved, created = pay_repo.create_and_transfer(p)
    assert created is True
    assert saved.id == "p1"
    assert acc_repo.get("s1").balance_minor == 12_500  # type: ignore[union-attr]
    assert acc_repo.get("r1").balance_minor == 12_500  # type: ignore[union-attr]

    replay, created2 = pay_repo.create_and_transfer(p)
    assert created2 is False
    assert replay.id == "p1"
    assert acc_repo.get("s1").balance_minor == 12_500  # type: ignore[union-attr]

    rows, total = pay_repo.list_by_account("s1", limit=10, offset=0)
    assert total == 1
    assert rows[0].id == "p1"

    updated = pay_repo.update_status("p1", "CANCELLED", failure_reason="manual")
    assert updated.status == "CANCELLED"
    assert pay_repo.get("p1").failure_reason == "manual"  # type: ignore[union-attr]

    over = PaymentRecord(
        id="p2",
        from_account_id="s1",
        to_account_id="r1",
        amount_minor=99_999,
        currency="RUB",
        status="COMPLETED",
        idempotency_key="idem-sql-2",
        description="",
        failure_reason="",
        created_at=now,
        updated_at=now,
    )
    with pytest.raises(PreconditionFailedError, match="insufficient"):
        pay_repo.create_and_transfer(over)

    with pytest.raises(NotFoundError):
        pay_repo.update_status("missing-pay", "FAILED")


@pytest.mark.db
@pytest.mark.regression
def test_sql_notification_repo_dedup_and_mark_read(
    session_factory: sessionmaker[Session],
) -> None:
    repo = SqlNotificationRepository(session_factory)
    rec = NotificationRecord(
        id="n1",
        event_id="evt-1",
        account_id="a1",
        payment_id="p1",
        notification_type="PAYMENT_COMPLETED",
        message="Done",
        is_read=False,
        created_at=datetime.now(UTC),
    )
    assert repo.save_if_new(rec) is not None
    dup = NotificationRecord(
        id="n2",
        event_id="evt-1",
        account_id="a1",
        payment_id="p1",
        notification_type="PAYMENT_COMPLETED",
        message="Done",
        is_read=False,
        created_at=datetime.now(UTC),
    )
    assert repo.save_if_new(dup) is None
    assert repo.count_unread("a1") == 1

    rows, total = repo.list_by_account("a1", unread_only=True, limit=10, offset=0)
    assert total == 1
    assert rows[0].id == "n1"

    marked = repo.mark_as_read("n1")
    assert marked.is_read is True
    assert repo.count_unread("a1") == 0

    with pytest.raises(NotFoundError):
        repo.mark_as_read("missing-notif")
