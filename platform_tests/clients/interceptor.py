import json
import time
from collections.abc import Callable
from typing import Any

import allure
import grpc
from google.protobuf.json_format import MessageToDict
from google.protobuf.message import Message


def _serialize_message(msg: Any) -> str:
    if isinstance(msg, Message):
        data = MessageToDict(msg, preserving_proto_field_name=True)
        return json.dumps(data, indent=2, ensure_ascii=False)
    return repr(msg)


def _format_metadata(metadata: Any) -> dict[str, str]:
    if not metadata:
        return {}
    return {str(k): str(v) for k, v in metadata}


class AllureGrpcInterceptor(
    grpc.UnaryUnaryClientInterceptor,
    grpc.UnaryStreamClientInterceptor,
):
    """Client interceptor attaching gRPC method, metadata, payloads and timing to Allure."""

    def __init__(self, attach_to_allure: bool = True) -> None:
        self.attach_to_allure = attach_to_allure
        self.history: list[dict[str, Any]] = []

    def intercept_unary_unary(
        self,
        continuation: Callable[..., Any],
        client_call_details: grpc.ClientCallDetails,
        request: Any,
    ) -> Any:
        method = str(client_call_details.method)
        req_meta = _format_metadata(client_call_details.metadata)
        started = time.perf_counter()

        response_future = continuation(client_call_details, request)
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)

        record: dict[str, Any] = {
            "method": method,
            "metadata": req_meta,
            "request": _serialize_message(request),
            "elapsed_ms": elapsed_ms,
        }

        exc = response_future.exception()
        if exc is not None:
            code = exc.code().name if isinstance(exc, grpc.RpcError) else type(exc).__name__
            details = exc.details() if isinstance(exc, grpc.RpcError) else str(exc)
            record["status"] = code
            record["error"] = details
        else:
            record["status"] = "OK"
            record["response"] = _serialize_message(response_future.result())

        self.history.append(record)
        self._attach(method, record)
        return response_future

    def intercept_unary_stream(
        self,
        continuation: Callable[..., Any],
        client_call_details: grpc.ClientCallDetails,
        request: Any,
    ) -> Any:
        method = str(client_call_details.method)
        req_meta = _format_metadata(client_call_details.metadata)
        record: dict[str, Any] = {
            "method": method,
            "metadata": req_meta,
            "request": _serialize_message(request),
            "streaming": True,
        }
        self.history.append(record)
        self._attach(method, record)
        return continuation(client_call_details, request)

    def _attach(self, method: str, record: dict[str, Any]) -> None:
        if not self.attach_to_allure:
            return
        allure.attach(
            json.dumps(record, indent=2, ensure_ascii=False),
            name=f"gRPC {method}",
            attachment_type=allure.attachment_type.JSON,
        )
