PYTHON ?= python

ifeq ($(OS),Windows_NT)
VENV_PYTHON := .venv/Scripts/python.exe
else
VENV_PYTHON := .venv/bin/python
endif

.PHONY: install lint test run app

install:
	$(PYTHON) -m venv .venv
	$(VENV_PYTHON) -m pip install --upgrade pip
	$(VENV_PYTHON) -m pip install -r requirements.txt -r requirements-dev.txt

lint:
	$(PYTHON) -m ruff check .
	$(PYTHON) -m ruff format --check .

test:
	$(PYTHON) -m pytest -q

run:
	@echo "Ordre du pipeline : collecte -> nettoyage -> accessibilite -> score -> clustering -> carte/dashboard"
	$(PYTHON) -m src.collecte
	$(PYTHON) -m src.nettoyage
	$(PYTHON) -m src.accessibilite
	$(PYTHON) -m src.score

app:
	$(PYTHON) -m streamlit run app/app.py
