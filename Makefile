VENV := .venv
PY := $(VENV)/bin/python
NIX_PY := nix-shell -p python3 --run

.DEFAULT_GOAL := help
.PHONY: help install run test docker-build docker-up docker-down docker-logs clean

$(VENV)/bin/python:
	$(NIX_PY) 'python -m venv $(VENV)'

help:
	@echo "Цели:"
	@echo "  install      — venv + зависимости"
	@echo "  run          — запуск бота (нужен .env)"
	@echo "  test         — pytest"
	@echo "  docker-build — собрать образ"
	@echo "  docker-up    — docker compose up -d --build"
	@echo "  docker-down  — остановить (БД сохраняется в томе)"
	@echo "  docker-logs  — логи контейнера"
	@echo "  clean        — убрать кеши"

install: $(VENV)/bin/python
	$(PY) -m pip install -q -r requirements.txt

run: install
	$(NIX_PY) '$(PY) -m rozugrush'

test: install
	$(NIX_PY) '$(PY) -m pytest -q'

docker-build:
	docker compose build

docker-up:
	docker compose up -d --build

docker-down:
	docker compose down

docker-logs:
	docker compose logs -f

clean:
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	rm -rf .pytest_cache
