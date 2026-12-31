from dataclasses import dataclass
from typing import Any

import grpc
import pytest

from grpc_platform.generated.platform.v1 import accounts_pb2
from platform_tests.clients.interceptor import AllureGrpcInterceptor


@dataclass
class _CallDetails:
    method: str
    timeout: float | None = 5.0
    metadata: tuple[tuple[str, str], ...] | None = (("x-request-id", "req-1"),)
    credentials: Any = None
    wait_for_ready: bool | None = None
    compression: Any = None


class _FakeFuture:
    def __init__(self, result: Any = None, exc: Exception | None = None) -> None:
        self._result = result
        self._exc = exc

    def exception(self) -> Exception | None:
        return self._exc

    def result(self) -> Any:
        if self._exc is not None:
            raise self._exc
        return self._result


class _FakeRpcError(grpc.RpcError):
    def code(self) -> grpc.StatusCode:
        return grpc.StatusCode.NOT_FOUND

    def details(self) -> str:
        return "account missing"


@pytest.mark.smoke
def test_interceptor_records_successful_unary_call() -> None:
    interceptor = AllureGrpcInterceptor(attach_to_allure=False)
    req = accounts_pb2.GetAccountRequest(account_id="acc-1")
    resp = accounts_pb2.GetAccountResponse(
        account=accounts_pb2.Account(id="acc-1", email="u@test.dev")
    )

    fut = interceptor.intercept_unary_unary(
        continuation=lambda details, r: _FakeFuture(result=resp),
        client_call_details=_CallDetails(method="/platform.v1.AccountsService/GetAccount"),  # type: ignore[arg-type]
        request=req,
    )
    assert fut.result() == resp
    assert len(interceptor.history) == 1
    entry = interceptor.history[0]
    assert entry["status"] == "OK"
    assert entry["metadata"] == {"x-request-id": "req-1"}
    assert "acc-1" in entry["request"]
    assert "u@test.dev" in entry["response"]


@pytest.mark.regression
def test_interceptor_records_grpc_error_status() -> None:
    interceptor = AllureGrpcInterceptor(attach_to_allure=False)
    req = accounts_pb2.GetAccountRequest(account_id="missing")

    interceptor.intercept_unary_unary(
        continuation=lambda details, r: _FakeFuture(exc=_FakeRpcError()),
        client_call_details=_CallDetails(method="/platform.v1.AccountsService/GetAccount"),  # type: ignore[arg-type]
        request=req,
    )
    assert len(interceptor.history) == 1
    assert interceptor.history[0]["status"] == "NOT_FOUND"
    assert interceptor.history[0]["error"] == "account missing"


@pytest.mark.regression
def test_interceptor_records_streaming_call() -> None:
    interceptor = AllureGrpcInterceptor(attach_to_allure=False)
    req = accounts_pb2.GetAccountRequest(account_id="acc-stream")
    out = interceptor.intercept_unary_stream(
        continuation=lambda details, r: iter(["chunk-1", "chunk-2"]),
        client_call_details=_CallDetails(method="/platform.v1.PaymentsService/WatchPaymentStatus"),  # type: ignore[arg-type]
        request=req,
    )
    assert list(out) == ["chunk-1", "chunk-2"]
    assert interceptor.history[0]["streaming"] is True
