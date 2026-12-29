PY=.venv/bin/python
COMPOSE ?= docker compose
export PATH := $(CURDIR)/.local/bin:$(PATH)

.PHONY: setup build run test benchmark lab simulate full integration credentials deploy-kind
credentials:
	python3 deploy/credentials.py

setup:
	python3 -m venv .venv
	$(PY) -m pip install -r requirements.txt pytest
	npm --prefix web ci

build:
	npm --prefix web run build

run: build
	.venv/bin/alembic upgrade head
	$(PY) -m sentinel.model
	.venv/bin/uvicorn sentinel.api:app --port 8000

test: build
	$(PY) -m pytest -q -m "not integration"
	npm --prefix web test

benchmark:
	$(PY) -m sentinel.benchmark

lab:
	sh deploy/lab.sh

simulate:
	$(PY) -m sentinel.lab

full: credentials
	test -s state/internal.yaml
	$(COMPOSE) up -d --wait --build

deploy-kind:
	$(PY) deploy/kind.py

integration:
	SENTINEL_LAB=1 $(PY) -m pytest -q -m integration
	cd web && node live.mjs
	$(PY) -m sentinel.benchmark --full
