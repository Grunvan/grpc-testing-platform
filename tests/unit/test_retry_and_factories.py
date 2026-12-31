import grpc
import pytest

from platform_tests.factories.accounts import build_account_payload
from platform_tests.factories.payments import build_payment_payload
from platform_tests.utils.retry import expect_grpc_error, wait_until


class _FakeRpcError(grpc.RpcError):
    def __init__(self, code: grpc.StatusCode, details: str) -> None:
        self._code = code
        self._details = details

    def code(self) -> grpc.StatusCode:
        return self._code

    def details(self) -> str:
        return self._details


@pytest.mark.smoke
def test_wait_until_returns_immediately_when_satisfied() -> None:
    result = wait_until(lambda: 42, predicate=lambda v: v == 42, timeout=1.0, interval=0.01)
    assert result == 42


@pytest.mark.regression
def test_wait_until_retries_transient_errors_then_succeeds() -> None:
    attempts = {"n": 0}

    def flaky() -> str:
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise RuntimeError("temporary")
        return "ready"

    assert (
        wait_until(flaky, predicate=lambda v: v == "ready", timeout=1.0, interval=0.01) == "ready"
    )
    assert attempts["n"] == 3


@pytest.mark.regression
def test_wait_until_raises_timeout_with_context() -> None:
    with pytest.raises(TimeoutError, match="never ready"):
        wait_until(
            lambda: False,
            predicate=bool,
            timeout=0.05,
            interval=0.01,
            description="never ready",
        )


@pytest.mark.regression
def test_expect_grpc_error_matches_code_and_details() -> None:
    with expect_grpc_error(grpc.StatusCode.INVALID_ARGUMENT, detail_contains="invalid email"):
        raise _FakeRpcError(grpc.StatusCode.INVALID_ARGUMENT, "Invalid email format")


@pytest.mark.regression
def test_expect_grpc_error_fails_on_wrong_status_code() -> None:
    with (
        pytest.raises(AssertionError, match="Expected gRPC status NOT_FOUND"),
        expect_grpc_error(grpc.StatusCode.NOT_FOUND),
    ):
        raise _FakeRpcError(grpc.StatusCode.INTERNAL, "boom")


@pytest.mark.regression
def test_account_factory_produces_unique_emails_and_defaults() -> None:
    a1 = build_account_payload()
    a2 = build_account_payload(currency="USD", initial_balance_minor=500)
    assert a1.email != a2.email
    assert a1.currency == "RUB"
    assert a2.currency == "USD"
    assert a2.initial_balance_minor == 500


@pytest.mark.regression
def test_payment_factory_produces_unique_idempotency_keys() -> None:
    p1 = build_payment_payload("a1", "a2")
    p2 = build_payment_payload("a1", "a2", amount_minor=777, currency="EUR")
    assert p1.idempotency_key != p2.idempotency_key
    assert p2.amount_minor == 777
    assert p2.currency == "EUR"
