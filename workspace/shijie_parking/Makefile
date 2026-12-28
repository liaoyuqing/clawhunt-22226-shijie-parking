.PHONY: seed-reset api gateway web build test

PY ?= python

seed-reset:
	cd api && $(PY) -m app.seed

api:
	cd api && $(PY) -m uvicorn app.main:app --host :: --port 8000

gateway:
	cd mock_gateway && $(PY) -m uvicorn server:app --host :: --port 8010

web:
	cd web && npm run dev

build:
	cd web && npm ci && npm run build

test:
	cd api && $(PY) -m pytest ../tests -q
