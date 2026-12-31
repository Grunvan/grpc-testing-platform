import argparse
import sys

from grpc_platform.config import get_settings
from grpc_platform.logging import configure_logging
from grpc_platform.services.accounts.server import serve_accounts
from grpc_platform.services.notifications.server import serve_notifications
from grpc_platform.services.payments.server import serve_payments


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a gRPC platform microservice")
    parser.add_argument(
        "service",
        choices=["accounts", "payments", "notifications"],
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    configure_logging(settings.log_level)

    if args.service == "accounts":
        serve_accounts(settings)
    elif args.service == "payments":
        serve_payments(settings)
    elif args.service == "notifications":
        serve_notifications(settings)
    return 0


if __name__ == "__main__":
    sys.exit(main())
