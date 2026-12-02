# Argos developer commands.
#
#   make install   install Python (uv) and console (npm) dependencies
#   make up        build and start the whole stack with compose
#   make down      stop the stack (volumes are kept)
#   make check     lint, typecheck and test everything CI checks
#   make test      pytest only
#   make dev       run the services locally without Docker (6 terminals) — see README

# Compose looks for .env beside the compose file, so point it at the repo root.
ENV_FILE := $(if $(wildcard .env),--env-file .env,)
COMPOSE ?= docker compose $(ENV_FILE) -f infra/compose/compose.yml
PROFILES ?= --profile core --profile app --profile governance --profile observability
CONSOLE_DIR := apps/console

ifeq ($(OS),Windows_NT)
PYTHON ?= .venv/Scripts/python
else
PYTHON ?= .venv/bin/python
endif

.PHONY: help install up down logs ps check test lint fmt typecheck compose-config console-install console-typecheck console-build clean

help:
	@grep -E '^[a-z-]+:.*' $(MAKEFILE_LIST) | sed 's/:.*//' | sort

install:
	uv sync
	$(MAKE) console-install

console-install:
	cd $(CONSOLE_DIR) && npm install --no-audit --no-fund

up:
	$(COMPOSE) $(PROFILES) up --build -d
	@echo "console:   http://127.0.0.1:3000"
	@echo "backend:   http://127.0.0.1:8001/docs"
	@echo "prometheus http://127.0.0.1:9090"

down:
	$(COMPOSE) $(PROFILES) down

logs:
	$(COMPOSE) $(PROFILES) logs -f --tail=100

ps:
	$(COMPOSE) $(PROFILES) ps

compose-config:
	$(COMPOSE) $(PROFILES) config --quiet

lint:
	$(PYTHON) -m ruff format --check .
	$(PYTHON) -m ruff check .

typecheck:
	$(PYTHON) -m mypy
	$(MAKE) console-typecheck

console-typecheck:
	cd $(CONSOLE_DIR) && npm run typecheck

console-build:
	cd $(CONSOLE_DIR) && npm run build

test:
	$(PYTHON) -m pytest

check: lint typecheck test
	@echo "all checks passed"

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache
	rm -rf $(CONSOLE_DIR)/.next
