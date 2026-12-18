.PHONY: setup run test demo reset check health docker-up docker-down

PYTHON ?= python

setup:
	$(PYTHON) -m venv .venv
	.venv/bin/pip install --upgrade pip || .venv\Scripts\pip install --upgrade pip
	.venv/bin/pip install -r backend/requirements.txt || .venv\Scripts\pip install -r backend/requirements.txt
	cd frontend && npm ci

run:
	@echo "Start backend and frontend in separate terminals (or use 'make docker-up'):"
	@echo "  Backend : $(PYTHON) -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8009"
	@echo "  Frontend: cd frontend && npm run dev"

test:
	$(PYTHON) -m pytest -v
	cd frontend && npm run typecheck && npm run build

demo:
	$(PYTHON) scripts/run_demo.py

reset:
	$(PYTHON) scripts/reset_hero.py

health:
	$(PYTHON) scripts/health_check.py

check:
	$(PYTHON) scripts/check_hardcoding.py
	$(PYTHON) scripts/check_readme.py

docker-up:
	docker compose up --build

docker-down:
	docker compose down
