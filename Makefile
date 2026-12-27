PY ?= .venv/bin/python
PIP ?= $(PY) -m pip

.PHONY: install fmt lint typecheck test build check run record audio evaluate gateway check-ai check-phones \
	check-claims reproduce reproduce-quick

install:
	$(PIP) install -e ".[dev]"

fmt:
	$(PY) -m ruff format .
	$(PY) -m ruff check --fix .

lint:
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .

typecheck:
	$(PY) -m mypy

test:
	$(PY) -m pytest

build:
	$(PY) -m build --wheel --outdir dist .

check: lint typecheck test

run:
	$(PY) -m streamlit run main.py

record:
	$(PY) scripts/record.py

audio:
	$(PY) scripts/synthesize_audio.py

evaluate:
	$(PY) -m lifeline.evaluation

gateway:
	$(PY) -m lifeline.gateway $(ARGS)

check-ai:
	$(PY) scripts/check_ai.py

check-phones:
	$(PY) scripts/check_phones.py

# The papers: see REPRODUCING.md
check-claims:
	$(PY) paper/experiments/check_claims.py

reproduce-quick:
	$(PY) paper/experiments/reproduce.py quick

reproduce:
	$(PY) paper/experiments/reproduce.py exact
