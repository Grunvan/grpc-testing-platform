import uuid

import grpc

from grpc_platform.generated.platform.v1 import common_pb2, payments_pb2, payments_pb2_grpc
from platform_tests.clients.accounts import CURRENCY_MAP
from platform_tests.clients.interceptor import AllureGrpcInterceptor


class PaymentsClient:
    def __init__(
        self,
        address: str,
        timeout: float = 5.0,
        interceptor: AllureGrpcInterceptor | None = None,
    ) -> None:
        self._timeout = timeout
        self._raw_channel = grpc.insecure_channel(address)
        self.interceptor = interceptor or AllureGrpcInterceptor()
        self._channel = grpc.intercept_channel(self._raw_channel, self.interceptor)
        self._stub = payments_pb2_grpc.PaymentsServiceStub(self._channel)

    def create_payment(
        self,
        from_account_id: str,
        to_account_id: str,
        amount_minor: int,
        currency: str = "RUB",
        idempotency_key: str | None = None,
        description: str = "",
        metadata: list[tuple[str, str]] | None = None,
    ) -> payments_pb2.Payment:
        req = payments_pb2.CreatePaymentRequest(
            from_account_id=from_account_id,
            to_account_id=to_account_id,
            amount=common_pb2.Money(
                minor_units=amount_minor,
                currency=CURRENCY_MAP.get(currency, common_pb2.CURRENCY_UNSPECIFIED),
            ),
            idempotency_key=idempotency_key if idempotency_key is not None else str(uuid.uuid4()),
            description=description,
        )
        resp = self._stub.CreatePayment(req, timeout=self._timeout, metadata=metadata)
        return resp.payment

    def get_payment(self, payment_id: str) -> payments_pb2.Payment:
        req = payments_pb2.GetPaymentRequest(payment_id=payment_id)
        resp = self._stub.GetPayment(req, timeout=self._timeout)
        return resp.payment

    def list_payments(
        self,
        account_id: str,
        limit: int = 20,
        offset: int = 0,
    ) -> payments_pb2.ListPaymentsResponse:
        req = payments_pb2.ListPaymentsRequest(
            account_id=account_id,
            limit=limit,
            offset=offset,
        )
        return self._stub.ListPayments(req, timeout=self._timeout)

    def cancel_payment(self, payment_id: str) -> payments_pb2.Payment:
        req = payments_pb2.CancelPaymentRequest(payment_id=payment_id)
        resp = self._stub.CancelPayment(req, timeout=self._timeout)
        return resp.payment

    def watch_payment_status(
        self,
        payment_id: str,
        timeout: float | None = None,
    ) -> list[payments_pb2.PaymentStatusUpdate]:
        req = payments_pb2.WatchPaymentStatusRequest(payment_id=payment_id)
        stream = self._stub.WatchPaymentStatus(req, timeout=timeout or self._timeout)
        return list(stream)

    def close(self) -> None:
        self._raw_channel.close()
