from concurrent.futures import ThreadPoolExecutor

import allure
import grpc
import pytest

from grpc_platform.generated.platform.v1 import accounts_pb2, payments_pb2
from platform_tests.clients.payments import PaymentsClient
from platform_tests.utils.retry import expect_grpc_error


@allure.feature("Payments Streaming")
@pytest.mark.smoke
def test_watch_payment_status_streams_ordered_transitions(
    payments_client: PaymentsClient,
    account_pair: tuple[accounts_pb2.Account, accounts_pb2.Account],
) -> None:
    sender, receiver = account_pair
    payment = payments_client.create_payment(sender.id, receiver.id, 5_000, "RUB")

    updates = payments_client.watch_payment_status(payment.id, timeout=10.0)
    statuses = [u.status for u in updates]
    assert statuses == [
        payments_pb2.PAYMENT_STATUS_PENDING,
        payments_pb2.PAYMENT_STATUS_PROCESSING,
        payments_pb2.PAYMENT_STATUS_COMPLETED,
    ]
    assert all(u.payment_id == payment.id for u in updates)
    assert all(u.updated_at for u in updates)


@allure.feature("Payments Streaming")
@pytest.mark.regression
def test_watch_nonexistent_payment_returns_not_found(
    payments_client: PaymentsClient,
) -> None:
    with expect_grpc_error(grpc.StatusCode.NOT_FOUND):
        payments_client.watch_payment_status("00000000-0000-0000-0000-000000000000")


@allure.feature("Payments Streaming")
@pytest.mark.slow
def test_concurrent_watchers_receive_identical_status_sequence(
    payments_client: PaymentsClient,
    account_pair: tuple[accounts_pb2.Account, accounts_pb2.Account],
) -> None:
    sender, receiver = account_pair
    payment = payments_client.create_payment(sender.id, receiver.id, 2_500, "RUB")

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(
            pool.map(
                lambda _: [
                    u.status for u in payments_client.watch_payment_status(payment.id, timeout=10.0)
                ],
                range(4),
            )
        )

    expected = [
        payments_pb2.PAYMENT_STATUS_PENDING,
        payments_pb2.PAYMENT_STATUS_PROCESSING,
        payments_pb2.PAYMENT_STATUS_COMPLETED,
    ]
    assert all(seq == expected for seq in results)
