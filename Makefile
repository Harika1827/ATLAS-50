.PHONY: install run run-backend run-frontend test lint benchmark docker-up

PYTHON ?= $(shell if [ -x .venv/bin/python ]; then echo .venv/bin/python; else echo /opt/homebrew/bin/python3.12; fi)
PIP ?= .venv/bin/pip

install:
	/opt/homebrew/bin/python3.12 -m venv .venv
	$(PIP) install --upgrade pip
	$(PIP) install -r backend/requirements.txt
	cd frontend && npm install

run-backend:
	PYTHONPATH=backend $(PYTHON) -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

run-frontend:
	cd frontend && npm run dev -- --host 0.0.0.0 --port 5173

run:
	PYTHONPATH=backend $(PYTHON) -m uvicorn app.main:app --host 0.0.0.0 --port 8000 & \
	(cd frontend && npm run dev -- --host 0.0.0.0 --port 5173)

test:
	PYTHONPATH=backend $(PYTHON) -m pytest tests -v

lint:
	$(PYTHON) -m ruff check backend tests
	cd frontend && npm run build

benchmark:
	PYTHONPATH=backend $(PYTHON) -m uvicorn app.main:app --host 127.0.0.1 --port 8000 & \
	SERVER_PID=$$!; \
	sleep 4; \
	$(PYTHON) -m locust -f load_tests/locustfile.py --headless -u 15 -r 5 -t 20s --host http://127.0.0.1:8000 --csv=load_tests/results; \
	kill $$SERVER_PID || true

docker-up:
	docker compose up --build
