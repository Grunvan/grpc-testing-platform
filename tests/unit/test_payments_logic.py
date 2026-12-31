from datetime import UTC, datetime

import pytest

from grpc_platform.errors import (
    ConflictError,
    NotFoundError,
    PreconditionFailedError,
    ValidationError,
)
from grpc_platform.services.accounts.logic import AccountsLogic
from grpc_platform.services.payments.logic import MAX_PAYMENT_MINOR, PaymentsLogic
from grpc_platform.services.payments.repository import PaymentRecord
from tests.unit.fakes import InMemoryPaymentRepo, RecordingEventPublisher


def _make_pair(
    accounts_logic: AccountsLogic,
    sender_balance: int = 100_000,
    receiver_balance: int = 10_000,
    currency: str = "RUB",
) -> tuple[str, str]:
    s = accounts_logic.create_account("sender@test.dev", "Sender", sender_balance, currency)
    r = accounts_logic.create_account("receiver@test.dev", "Receiver", receiver_balance, currency)
    return s.id, r.id


@pytest.mark.smoke
def test_create_payment_transfers_funds_and_publishes_events(
    accounts_logic: AccountsLogic,
    payments_logic: PaymentsLogic,
    event_publisher: RecordingEventPublisher,
) -> None:
    sender_id, receiver_id = _make_pair(accounts_logic)
    payment = payments_logic.create_payment(
        from_account_id=sender_id,
        to_account_id=receiver_id,
        amount_minor=25_000,
        currency="RUB",
        idempotency_key="idem-001",
        description="invoice #42",
    )
    assert payment.status == "COMPLETED"
    assert payment.amount_minor == 25_000
    assert accounts_logic.get_account(sender_id).balance_minor == 75_000
    assert accounts_logic.get_account(receiver_id).balance_minor == 35_000
    assert [e.event_type for e in event_publisher.events] == [
        "payment.created",
        "payment.completed",
    ]


@pytest.mark.regression
def test_create_payment_idempotency_replay_returns_same_without_double_debit(
    accounts_logic: AccountsLogic,
    payments_logic: PaymentsLogic,
    event_publisher: RecordingEventPublisher,
) -> None:
    sender_id, receiver_id = _make_pair(accounts_logic)
    first = payments_logic.create_payment(sender_id, receiver_id, 15_000, "RUB", "idem-same")
    second = payments_logic.create_payment(sender_id, receiver_id, 15_000, "RUB", "idem-same")

    assert first.id == second.id
    assert accounts_logic.get_account(sender_id).balance_minor == 85_000
    assert accounts_logic.get_account(receiver_id).balance_minor == 25_000
    assert len(event_publisher.events) == 2


@pytest.mark.regression
def test_create_payment_idempotency_conflict_with_different_amount(
    accounts_logic: AccountsLogic,
    payments_logic: PaymentsLogic,
) -> None:
    sender_id, receiver_id = _make_pair(accounts_logic)
    payments_logic.create_payment(sender_id, receiver_id, 10_000, "RUB", "idem-conflict")

    with pytest.raises(ConflictError, match="different payload"):
        payments_logic.create_payment(sender_id, receiver_id, 20_000, "RUB", "idem-conflict")


@pytest.mark.regression
def test_create_payment_same_account_rejected(
    accounts_logic: AccountsLogic,
    payments_logic: PaymentsLogic,
) -> None:
    acc = accounts_logic.create_account("solo@test.dev", "Solo", 10_000, "RUB")
    with pytest.raises(ValidationError, match="same account"):
        payments_logic.create_payment(acc.id, acc.id, 1_000, "RUB", "idem-self")


@pytest.mark.regression
@pytest.mark.parametrize("bad_amount", [0, -1, -50_000, MAX_PAYMENT_MINOR + 1])
def test_create_payment_invalid_amount_rejected(
    accounts_logic: AccountsLogic,
    payments_logic: PaymentsLogic,
    bad_amount: int,
) -> None:
    sender_id, receiver_id = _make_pair(accounts_logic)
    with pytest.raises(ValidationError, match="amount"):
        payments_logic.create_payment(sender_id, receiver_id, bad_amount, "RUB", "idem-amt")


@pytest.mark.regression
@pytest.mark.parametrize("bad_key", ["", "   ", "k" * 129])
def test_create_payment_invalid_idempotency_key_rejected(
    accounts_logic: AccountsLogic,
    payments_logic: PaymentsLogic,
    bad_key: str,
) -> None:
    sender_id, receiver_id = _make_pair(accounts_logic)
    with pytest.raises(ValidationError, match="idempotency_key"):
        payments_logic.create_payment(sender_id, receiver_id, 100, "RUB", bad_key)


@pytest.mark.regression
def test_create_payment_long_description_and_bad_currency_rejected(
    accounts_logic: AccountsLogic,
    payments_logic: PaymentsLogic,
) -> None:
    sender_id, receiver_id = _make_pair(accounts_logic)
    with pytest.raises(ValidationError, match="description"):
        payments_logic.create_payment(
            sender_id, receiver_id, 100, "RUB", "idem-desc", description="a" * 256
        )
    with pytest.raises(ValidationError, match="currency"):
        payments_logic.create_payment(sender_id, receiver_id, 100, "GBP", "idem-cur")


@pytest.mark.regression
def test_create_payment_missing_accounts_raise_not_found(
    accounts_logic: AccountsLogic,
    payments_logic: PaymentsLogic,
) -> None:
    acc = accounts_logic.create_account("only@test.dev", "Only", 50_000, "RUB")
    with pytest.raises(NotFoundError, match="sender"):
        payments_logic.create_payment("missing-sender", acc.id, 100, "RUB", "idem-ns")
    with pytest.raises(NotFoundError, match="receiver"):
        payments_logic.create_payment(acc.id, "missing-receiver", 100, "RUB", "idem-nr")


@pytest.mark.regression
def test_create_payment_insufficient_funds_leaves_balances_intact(
    accounts_logic: AccountsLogic,
    payments_logic: PaymentsLogic,
    event_publisher: RecordingEventPublisher,
) -> None:
    sender_id, receiver_id = _make_pair(accounts_logic, sender_balance=500, receiver_balance=100)
    with pytest.raises(PreconditionFailedError, match="insufficient"):
        payments_logic.create_payment(sender_id, receiver_id, 501, "RUB", "idem-insuff")
    assert accounts_logic.get_account(sender_id).balance_minor == 500
    assert accounts_logic.get_account(receiver_id).balance_minor == 100
    assert event_publisher.events == []


@pytest.mark.regression
def test_create_payment_currency_mismatch_and_frozen_rejected(
    accounts_logic: AccountsLogic,
    payments_logic: PaymentsLogic,
) -> None:
    s = accounts_logic.create_account("s@test.dev", "S", 50_000, "RUB")
    r_usd = accounts_logic.create_account("r@test.dev", "R", 0, "USD")
    with pytest.raises(PreconditionFailedError, match="currency"):
        payments_logic.create_payment(s.id, r_usd.id, 100, "RUB", "idem-mm")

    r_rub = accounts_logic.create_account("r2@test.dev", "R2", 0, "RUB")
    accounts_logic.update_status(s.id, "FROZEN")
    with pytest.raises(PreconditionFailedError, match="FROZEN"):
        payments_logic.create_payment(s.id, r_rub.id, 100, "RUB", "idem-frz")


@pytest.mark.regression
def test_get_and_list_payments_by_account(
    accounts_logic: AccountsLogic,
    payments_logic: PaymentsLogic,
) -> None:
    sender_id, receiver_id = _make_pair(accounts_logic)
    p1 = payments_logic.create_payment(sender_id, receiver_id, 1_000, "RUB", "idem-l1")
    payments_logic.create_payment(sender_id, receiver_id, 2_000, "RUB", "idem-l2")

    assert payments_logic.get_payment(p1.id).id == p1.id
    rows, total = payments_logic.list_payments(receiver_id, limit=1, offset=0)
    assert total == 2
    assert len(rows) == 1

    with pytest.raises(NotFoundError):
        payments_logic.get_payment("no-such-payment")
    with pytest.raises(ValidationError):
        payments_logic.list_payments("", limit=10)
    with pytest.raises(ValidationError):
        payments_logic.list_payments(sender_id, limit=101)


@pytest.mark.regression
def test_cancel_payment_only_allowed_when_pending(
    accounts_logic: AccountsLogic,
    payments_logic: PaymentsLogic,
    payment_repo: InMemoryPaymentRepo,
    event_publisher: RecordingEventPublisher,
) -> None:
    sender_id, receiver_id = _make_pair(accounts_logic)
    completed = payments_logic.create_payment(sender_id, receiver_id, 1_000, "RUB", "idem-c1")
    with pytest.raises(PreconditionFailedError, match="COMPLETED"):
        payments_logic.cancel_payment(completed.id)

    now = datetime.now(UTC)
    pending = payment_repo.insert_raw(
        PaymentRecord(
            id="pending-1",
            from_account_id=sender_id,
            to_account_id=receiver_id,
            amount_minor=500,
            currency="RUB",
            status="PENDING",
            idempotency_key="idem-pending",
            description="",
            failure_reason="",
            created_at=now,
            updated_at=now,
        )
    )
    cancelled = payments_logic.cancel_payment(pending.id)
    assert cancelled.status == "CANCELLED"
    assert event_publisher.events[-1].event_type == "payment.failed"


@pytest.mark.regression
def test_build_status_timeline_for_completed_and_pending(
    accounts_logic: AccountsLogic,
    payments_logic: PaymentsLogic,
    payment_repo: InMemoryPaymentRepo,
) -> None:
    sender_id, receiver_id = _make_pair(accounts_logic)
    completed = payments_logic.create_payment(sender_id, receiver_id, 1_000, "RUB", "idem-tl")
    timeline = payments_logic.build_status_timeline(completed.id)
    assert [s for s, _ in timeline] == ["PENDING", "PROCESSING", "COMPLETED"]

    now = datetime.now(UTC)
    payment_repo.insert_raw(
        PaymentRecord(
            id="proc-1",
            from_account_id=sender_id,
            to_account_id=receiver_id,
            amount_minor=500,
            currency="RUB",
            status="PROCESSING",
            idempotency_key="idem-proc",
            description="",
            failure_reason="",
            created_at=now,
            updated_at=now,
        )
    )
    assert [s for s, _ in payments_logic.build_status_timeline("proc-1")] == [
        "PENDING",
        "PROCESSING",
    ]
