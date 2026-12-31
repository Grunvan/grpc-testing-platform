PYTHON ?= python
PYTEST ?= pytest
PROTO_DIR := proto
GEN_DIR := src/grpc_platform/generated

.PHONY: gen up down logs migrate lint typecheck test-unit test-contract test-int test-all allure load

gen:
	mkdir -p $(GEN_DIR)
	$(PYTHON) -m grpc_tools.protoc \
		-I$(PROTO_DIR) \
		--python_out=$(GEN_DIR) \
		--pyi_out=$(GEN_DIR) \
		--grpc_python_out=$(GEN_DIR) \
		$(PROTO_DIR)/platform/v1/*.proto
	$(PYTHON) -c "import pathlib; \
		[p.write_text('') for p in [pathlib.Path('$(GEN_DIR)/__init__.py'), pathlib.Path('$(GEN_DIR)/platform/__init__.py'), pathlib.Path('$(GEN_DIR)/platform/v1/__init__.py')] if not p.exists()]"
	$(PYTHON) -c "import pathlib, re; \
		[p.write_text(re.sub(r'^from platform\.v1 import ', 'from grpc_platform.generated.platform.v1 import ', p.read_text(), flags=re.M)) for p in pathlib.Path('$(GEN_DIR)/platform/v1').glob('*.py*')]"

up:
	docker compose up -d --build --wait

down:
	docker compose down -v

logs:
	docker compose logs -f

migrate:
	alembic upgrade head

lint:
	ruff check src platform_tests tests load
	ruff format --check src platform_tests tests load

typecheck:
	mypy src platform_tests

test-unit:
	$(PYTEST) tests/unit tests/contract -n auto --cov=src/grpc_platform --cov=platform_tests --cov-report=term-missing --cov-report=xml --cov-fail-under=60 --alluredir=allure-results

test-contract:
	$(PYTEST) tests/contract -v

test-int:
	$(PYTEST) tests/integration -v --alluredir=allure-results

test-all: test-unit test-int

allure:
	allure serve allure-results

load:
	locust -f load/locustfile.py --headless -u 5 -r 2 -t 15s --only-summary
