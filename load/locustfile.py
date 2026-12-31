import os
import time
import uuid

import grpc
import grpc.experimental.gevent as grpc_gevent
from locust import User, between, events, task

from grpc_platform.generated.platform.v1 import (
    accounts_pb2,
    accounts_pb2_grpc,
    common_pb2,
    payments_pb2,
    payments_pb2_grpc,
)

grpc_gevent.init_gevent()

ACCOUNTS_ADDR = os.getenv("TEST_ACCOUNTS_ADDR", "localhost:50051")
PAYMENTS_ADDR = os.getenv("TEST_PAYMENTS_ADDR", "localhost:50052")


class PaymentsGrpcUser(User):
    wait_time = between(0.1, 0.3)

    def on_start(self) -> None:
        self._acc_channel = grpc.insecure_channel(ACCOUNTS_ADDR)
        self._pay_channel = grpc.insecure_channel(PAYMENTS_ADDR)
        self._acc_stub = accounts_pb2_grpc.AccountsServiceStub(self._acc_channel)
        self._pay_stub = payments_pb2_grpc.PaymentsServiceStub(self._pay_channel)

        self._sender_id = self._create_account(initial_balance_minor=10_000_000)
        self._receiver_id = self._create_account(initial_balance_minor=0)
        self._last_payment_id: str | None = None

    def on_stop(self) -> None:
        self._acc_channel.close()
        self._pay_channel.close()

    def _create_account(self, initial_balance_minor: int) -> str:
        resp = self._acc_stub.CreateAccount(
            accounts_pb2.CreateAccountRequest(
                email=f"load-{uuid.uuid4().hex[:10]}@example.test",
                full_name="Load Test User",
                initial_balance=common_pb2.Money(
                    minor_units=initial_balance_minor,
                    currency=common_pb2.CURRENCY_RUB,
                ),
            ),
            timeout=5.0,
        )
        return resp.account.id

    def _record(
        self,
        name: str,
        start_time: float,
        exc: Exception | None = None,
        response_length: int = 0,
    ) -> None:
        elapsed_ms = (time.perf_counter() - start_time) * 1000.0
        events.request.fire(
            request_type="gRPC",
            name=name,
            response_time=elapsed_ms,
            response_length=response_length,
            exception=exc,
        )

    @task(3)
    def create_payment(self) -> None:
        start = time.perf_counter()
        try:
            resp = self._pay_stub.CreatePayment(
                payments_pb2.CreatePaymentRequest(
                    from_account_id=self._sender_id,
                    to_account_id=self._receiver_id,
                    amount=common_pb2.Money(
                        minor_units=100,
                        currency=common_pb2.CURRENCY_RUB,
                    ),
                    idempotency_key=f"load-{uuid.uuid4().hex}",
                    description="locust transfer",
                ),
                timeout=5.0,
            )
            self._last_payment_id = resp.payment.id
            self._record("PaymentsService/CreatePayment", start, response_length=resp.ByteSize())
        except Exception as exc:
            self._record("PaymentsService/CreatePayment", start, exc=exc)

    @task(1)
    def get_payment(self) -> None:
        if not self._last_payment_id:
            return
        start = time.perf_counter()
        try:
            resp = self._pay_stub.GetPayment(
                payments_pb2.GetPaymentRequest(payment_id=self._last_payment_id),
                timeout=5.0,
            )
            self._record("PaymentsService/GetPayment", start, response_length=resp.ByteSize())
        except Exception as exc:
            self._record("PaymentsService/GetPayment", start, exc=exc)
