import allure
import grpc
import pytest

from grpc_platform.generated.platform.v1 import accounts_pb2, notifications_pb2
from platform_tests.clients.notifications import NotificationsClient
from platform_tests.clients.payments import PaymentsClient
from platform_tests.db.assertions import DatabaseHelper
from platform_tests.kafka.listener import KafkaEventListener
from platform_tests.utils.retry import expect_grpc_error, wait_until


@allure.feature("Kafka & Notifications")
@pytest.mark.kafka
@pytest.mark.smoke
def test_payment_publishes_created_and_completed_kafka_events(
    payments_client: PaymentsClient,
    kafka_listener: KafkaEventListener,
    account_pair: tuple[accounts_pb2.Account, accounts_pb2.Account],
) -> None:
    sender, receiver = account_pair
    payment = payments_client.create_payment(sender.id, receiver.id, 8_500, "RUB")

    created_evt = kafka_listener.wait_for_payment_event(
        payment.id, event_type="payment.created", timeout=15.0
    )
    completed_evt = kafka_listener.wait_for_payment_event(
        payment.id, event_type="payment.completed", timeout=15.0
    )

    assert created_evt.amount_minor == 8_500
    assert created_evt.currency == "RUB"
    assert completed_evt.from_account_id == sender.id
    assert completed_evt.to_account_id == receiver.id
    assert completed_evt.status == "COMPLETED"


@allure.feature("Kafka & Notifications")
@pytest.mark.kafka
@pytest.mark.db
def test_notifications_service_consumes_kafka_and_persists_for_both_accounts(
    payments_client: PaymentsClient,
    notifications_client: NotificationsClient,
    db_helper: DatabaseHelper,
    account_pair: tuple[accounts_pb2.Account, accounts_pb2.Account],
) -> None:
    sender, receiver = account_pair
    payment = payments_client.create_payment(sender.id, receiver.id, 14_000, "RUB")

    sender_resp = wait_until(
        lambda: notifications_client.list_notifications(sender.id, limit=10),
        predicate=lambda r: any(
            n.payment_id == payment.id
            and n.type == notifications_pb2.NOTIFICATION_TYPE_PAYMENT_COMPLETED
            for n in r.notifications
        ),
        timeout=15.0,
        description="sender PAYMENT_COMPLETED notification",
    )
    receiver_resp = wait_until(
        lambda: notifications_client.list_notifications(receiver.id, limit=10),
        predicate=lambda r: any(
            n.payment_id == payment.id
            and n.type == notifications_pb2.NOTIFICATION_TYPE_PAYMENT_COMPLETED
            for n in r.notifications
        ),
        timeout=15.0,
        description="receiver PAYMENT_COMPLETED notification",
    )

    assert sender_resp.total >= 2
    assert receiver_resp.total >= 1
    db_rows = db_helper.get_notifications_for_payment(payment.id)
    assert len(db_rows) == 3


@allure.feature("Kafka & Notifications")
@pytest.mark.kafka
@pytest.mark.regression
def test_mark_notification_as_read_updates_unread_count(
    payments_client: PaymentsClient,
    notifications_client: NotificationsClient,
    account_pair: tuple[accounts_pb2.Account, accounts_pb2.Account],
) -> None:
    sender, receiver = account_pair
    payment = payments_client.create_payment(sender.id, receiver.id, 3_300, "RUB")

    receiver_resp = wait_until(
        lambda: notifications_client.list_notifications(receiver.id, unread_only=True),
        predicate=lambda r: any(n.payment_id == payment.id for n in r.notifications),
        timeout=15.0,
        description="unread notification for receiver",
    )
    notif = next(n for n in receiver_resp.notifications if n.payment_id == payment.id)
    assert notifications_client.get_unread_count(receiver.id) >= 1

    marked = notifications_client.mark_as_read(notif.id)
    assert marked.is_read is True
    assert notifications_client.get_unread_count(receiver.id) == 0


@allure.feature("Kafka & Notifications")
@pytest.mark.regression
def test_mark_nonexistent_notification_returns_not_found(
    notifications_client: NotificationsClient,
) -> None:
    with expect_grpc_error(grpc.StatusCode.NOT_FOUND):
        notifications_client.mark_as_read("00000000-0000-0000-0000-000000000000")
