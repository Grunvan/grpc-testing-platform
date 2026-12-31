import grpc


class DomainError(Exception):
    grpc_code: grpc.StatusCode = grpc.StatusCode.INTERNAL

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ValidationError(DomainError):
    grpc_code = grpc.StatusCode.INVALID_ARGUMENT


class NotFoundError(DomainError):
    grpc_code = grpc.StatusCode.NOT_FOUND


class ConflictError(DomainError):
    grpc_code = grpc.StatusCode.ALREADY_EXISTS


class PreconditionFailedError(DomainError):
    grpc_code = grpc.StatusCode.FAILED_PRECONDITION
