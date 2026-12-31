import time
from collections.abc import Callable
from contextlib import contextmanager
from typing import TypeVar

import grpc
import pytest

T = TypeVar("T")


def wait_until(
    fn: Callable[[], T],
    predicate: Callable[[T], bool] = bool,
    timeout: float = 10.0,
    interval: float = 0.25,
    description: str = "condition",
) -> T:
    deadline = time.monotonic() + timeout
    last_value: T | None = None
    last_error: Exception | None = None

    while time.monotonic() < deadline:
        try:
            value = fn()
            last_value = value
            if predicate(value):
                return value
        except Exception as exc:
            last_error = exc
        time.sleep(interval)

    detail = (
        f"last_error={last_error!r}" if last_error is not None else f"last_value={last_value!r}"
    )
    raise TimeoutError(f"Timed out after {timeout:.1f}s waiting for {description} ({detail})")


@contextmanager
def expect_grpc_error(
    expected_code: grpc.StatusCode,
    detail_contains: str | None = None,
):
    with pytest.raises(grpc.RpcError) as exc_info:
        yield exc_info
    err = exc_info.value
    assert err.code() == expected_code, (
        f"Expected gRPC status {expected_code.name}, got {err.code().name}: {err.details()}"
    )
    if detail_contains is not None:
        details = err.details() or ""
        assert detail_contains.lower() in details.lower(), (
            f"Expected {detail_contains!r} in gRPC details, got {details!r}"
        )
