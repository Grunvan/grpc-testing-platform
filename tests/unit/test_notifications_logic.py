import pytest

from grpc_platform.errors import NotFoundError, ValidationError
from grpc_platform.kafka.events import PaymentEvent
from grpc_platform.services.notifications.logic import NotificationsLogic


def _event(
    event_type: str = "payment.completed",
    event_id: str = "evt-1",
    payment_id: str = "pay-1",
    from_acc: str = "acc-sender",
    to_acc: str = "acc-receiver",
    amount_minor: int = 12_345,
    currency: str = "RUB",
    failure_reason: str = "",
) -> PaymentEvent:
    return PaymentEvent(
        event_id=event_id,
        event_type=event_type,  # type: ignore[arg-type]
        payment_id=payment_id,
        from_account_id=from_acc,
        to_account_id=to_acc,
        amount_minor=amount_minor,
        currency=currency,
        status="COMPLETED" if event_type == "payment.completed" else "PENDING",
        failure_reason=failure_reason,
    )


@pytest.mark.smoke
def test_payment_completed_notifies_both_sender_and_receiver(
    notifications_logic: NotificationsLogic,
) -> None:
    created = notifications_logic.handle_payment_event(_event("payment.completed"))
    assert len(created) == 2
    by_account = {n.account_id: n for n in created}
    assert "Sent 123.45 RUB" in by_account["acc-sender"].message
    assert "Received 123.45 RUB" in by_account["acc-receiver"].message
    assert all(n.notification_type == "PAYMENT_COMPLETED" for n in created)


@pytest.mark.regression
def test_payment_created_notifies_only_sender(
    notifications_logic: NotificationsLogic,
) -> None:
    created = notifications_logic.handle_payment_event(_event("payment.created"))
    assert len(created) == 1
    assert created[0].account_id == "acc-sender"
    assert created[0].notification_type == "PAYMENT_CREATED"


@pytest.mark.regression
def test_payment_failed_includes_failure_reason(
    notifications_logic: NotificationsLogic,
) -> None:
    created = notifications_logic.handle_payment_event(
        _event("payment.failed", failure_reason="limit exceeded")
    )
    assert len(created) == 1
    assert "limit exceeded" in created[0].message
    assert created[0].notification_type == "PAYMENT_FAILED"


@pytest.mark.regression
def test_duplicate_event_id_is_deduplicated(
    notifications_logic: NotificationsLogic,
) -> None:
    evt = _event("payment.completed", event_id="evt-dup")
    first = notifications_logic.handle_payment_event(evt)
    second = notifications_logic.handle_payment_event(evt)
    assert len(first) == 2
    assert second == []
    assert notifications_logic.get_unread_count("acc-sender") == 1
    assert notifications_logic.get_unread_count("acc-receiver") == 1


@pytest.mark.regression
def test_mark_as_read_and_unread_filter(
    notifications_logic: NotificationsLogic,
) -> None:
    n1 = notifications_logic.handle_payment_event(_event("payment.created", event_id="e1"))[0]
    notifications_logic.handle_payment_event(_event("payment.created", event_id="e2"))

    assert notifications_logic.get_unread_count("acc-sender") == 2
    updated = notifications_logic.mark_as_read(n1.id)
    assert updated.is_read is True
    assert notifications_logic.get_unread_count("acc-sender") == 1

    unread_rows, unread_total = notifications_logic.list_notifications(
        "acc-sender", unread_only=True
    )
    assert unread_total == 1
    assert len(unread_rows) == 1
    assert unread_rows[0].id != n1.id


@pytest.mark.regression
def test_notifications_validation_and_not_found(
    notifications_logic: NotificationsLogic,
) -> None:
    with pytest.raises(ValidationError):
        notifications_logic.list_notifications("")
    with pytest.raises(ValidationError):
        notifications_logic.list_notifications("acc-1", limit=101)
    with pytest.raises(ValidationError):
        notifications_logic.list_notifications("acc-1", offset=-1)
    with pytest.raises(ValidationError):
        notifications_logic.mark_as_read(" ")
    with pytest.raises(ValidationError):
        notifications_logic.get_unread_count("")
    with pytest.raises(NotFoundError):
        notifications_logic.mark_as_read("missing-notif")
