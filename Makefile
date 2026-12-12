SHELL := /bin/bash
COMPOSE := docker compose
PYTHON := python3
VENV := .venv
PIP := $(VENV)/bin/pip
PYTEST := $(VENV)/bin/pytest

.PHONY: up down test loadtest verify install-dev lint

up:
	$(COMPOSE) up -d --build

down:
	$(COMPOSE) down -v --remove-orphans

install-dev:
	@test -d $(VENV) || $(PYTHON) -m venv $(VENV)
	$(PIP) install --upgrade pip >/dev/null
	$(PIP) install -r app/requirements.txt -r requirements-dev.txt

test: install-dev
	PYTHONPATH=. $(PYTEST) -q

loadtest:
	@command -v k6 >/dev/null 2>&1 || { echo "k6 is required for load tests (https://k6.io/docs/get-started/installation/)"; exit 1; }
	k6 run tests/load/k6.js

verify: test
	$(COMPOSE) config >/dev/null
	@echo "verify: OK"
