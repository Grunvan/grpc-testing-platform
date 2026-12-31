from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import allure
import pytest

from grpc_platform.generated.platform.v1 import accounts_pb2, notifications_pb2, payments_pb2
from platform_tests.clients.accounts import AccountsClient
from platform_tests.clients.notifications import NotificationsClient
from platform_tests.clients.payments import PaymentsClient
from platform_tests.db.assertions import DatabaseHelper
from platform_tests.kafka.listener import KafkaEventListener
from platform_tests.utils.retry import wait_until


@allure.feature("End-to-End")
@pytest.mark.e2e
@pytest.mark.kafka
@pytest.mark.db
def test_full_transfer_lifecycle_across_all_services(
    accounts_client: AccountsClient,
    payments_client: PaymentsClient,
    notifications_client: NotificationsClient,
    kafka_listener: KafkaEventListener,
    db_helper: DatabaseHelper,
    make_account: Callable[..., accounts_pb2.Account],
) -> None:
    with allure.step("Create sender and receiver accounts"):
        sender = make_account(initial_balance_minor=200_000, currency="RUB")
        receiver = make_account(initial_balance_minor=50_000, currency="RUB")

    with allure.step("Execute payment and verify streaming status"):
        payment = payments_client.create_payment(
            sender.id, receiver.id, 45_000, "RUB", description="e2e transfer"
        )
        stream_statuses = [u.status for u in payments_client.watch_payment_status(payment.id)]
        assert stream_statuses[-1] == payments_pb2.PAYMENT_STATUS_COMPLETED

    with allure.step("Verify balances in Accounts gRPC and PostgreSQL"):
        assert accounts_client.get_account(sender.id).balance.minor_units == 155_000
        assert accounts_client.get_account(receiver.id).balance.minor_units == 95_000
        db_helper.assert_account_balance(sender.id, 155_000)
        db_helper.assert_account_balance(receiver.id, 95_000)

    with allure.step("Verify Kafka event and Notifications delivery"):
        evt = kafka_listener.wait_for_payment_event(payment.id, "payment.completed", timeout=15.0)
        assert evt.amount_minor == 45_000

        notif_resp = wait_until(
            lambda: notifications_client.list_notifications(receiver.id),
            predicate=lambda r: any(
                n.payment_id == payment.id
                and n.type == notifications_pb2.NOTIFICATION_TYPE_PAYMENT_COMPLETED
                for n in r.notifications
            ),
            timeout=15.0,
            description="receiver notification in e2e flow",
        )
        notif = next(n for n in notif_resp.notifications if n.payment_id == payment.id)
        assert "450.00 RUB" in notif.message
        assert notifications_client.mark_as_read(notif.id).is_read is True


@allure.feature("End-to-End")
@pytest.mark.e2e
@pytest.mark.db
def test_multi_hop_transfer_chain_preserves_total_balance(
    payments_client: PaymentsClient,
    db_helper: DatabaseHelper,
    make_account: Callable[..., accounts_pb2.Account],
) -> None:
    a = make_account(initial_balance_minor=100_000, currency="USD")
    b = make_account(initial_balance_minor=0, currency="USD")
    c = make_account(initial_balance_minor=0, currency="USD")

    payments_client.create_payment(a.id, b.id, 40_000, "USD")
    payments_client.create_payment(b.id, c.id, 25_000, "USD")
    payments_client.create_payment(c.id, a.id, 10_000, "USD")

    db_helper.assert_account_balance(a.id, 70_000)
    db_helper.assert_account_balance(b.id, 15_000)
    db_helper.assert_account_balance(c.id, 15_000)


@allure.feature("End-to-End")
@pytest.mark.e2e
@pytest.mark.slow
@pytest.mark.db
def test_concurrent_bidirectional_transfers_conserve_money_without_deadlock(
    payments_client: PaymentsClient,
    db_helper: DatabaseHelper,
    make_account: Callable[..., accounts_pb2.Account],
) -> None:
    acc_a = make_account(initial_balance_minor=500_000, currency="RUB")
    acc_b = make_account(initial_balance_minor=500_000, currency="RUB")

    def _transfer(idx: int) -> None:
        if idx % 2 == 0:
            payments_client.create_payment(acc_a.id, acc_b.id, 1_000, "RUB")
        else:
            payments_client.create_payment(acc_b.id, acc_a.id, 1_000, "RUB")

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(_transfer, range(16)))

    bal_a = db_helper.get_account(acc_a.id)
    bal_b = db_helper.get_account(acc_b.id)
    assert bal_a is not None and bal_b is not None
    assert bal_a.balance_minor == 500_000
    assert bal_b.balance_minor == 500_000
