PYTHON ?= python

.PHONY: verify test smoke bootstrap hooks help

help:
	@echo "Available commands:"
	@echo "  make verify     - Run harness and template tests"
	@echo "  make test       - Alias to verify"
	@echo "  make bootstrap  - Interactive repository setup"
	@echo "  make hooks      - Install local git pre-push hook"
	@echo "  make smoke      - Offline end-to-end smoke test against a local simulator"

verify:
	$(PYTHON) scripts/harness.py
	$(PYTHON) -m unittest discover -s tests -v

test: verify

smoke:
	$(PYTHON) scripts/smoke_integration.py --report runs/smoke-report.json

bootstrap:
	$(PYTHON) scripts/bootstrap.py

hooks:
	$(PYTHON) scripts/install-hooks.py
