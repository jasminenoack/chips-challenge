# Makefile for chips-interface
# Usage:
#   make dev
#   make demo-browser PACK=~/lexys-labyrinth/levels/CCLP1.ccl
#   make demo-browser-headless PACK=~/lexys-labyrinth/levels/CCLP1.ccl
#   make demo-headless PACK=~/lexys-labyrinth/levels/CC1.dat

PY ?= python3
PIP := $(PY) -m pip
PKG := chips_interface

# ---- Paths / Ports ----
LEXYS_DIR ?= $(HOME)/lexys-labyrinth
LEXYS_PORT ?= 8000
BRIDGE_FILE := src/js/bridge.mjs
BRIDGE_LOG := /tmp/lexy-bridge.log
BRIDGE_PORT ?= 8080

.DEFAULT_GOAL := help

.PHONY: help
help:
	@echo "Targets:"
	@echo "  install-browser       Install package with Playwright extras"
	@echo "  install-headless      Install package with headless (requests) extras"
	@echo "  install-all           Install package with all + dev extras"
	@echo "  dev                   One-shot dev setup (includes Playwright browsers)"
	@echo "  playwright            Install Playwright browsers"
	@echo "  lint / format         Ruff + Black"
	@echo "  typecheck             Run mypy"
	@echo "  test                  Run pytest"
	@echo "  run-lexy              Serve Lexy's UI at http://localhost:$(LEXYS_PORT)"
	@echo "  demo-browser          Run browser demo (visible) — requires PACK=..."
	@echo "  demo-browser-headless Run browser demo (headless) — requires PACK=..."
	@echo "  run-bridge            Copy and run Node bridge (manual)"
	@echo "  demo-headless         Copy, start bridge, run Python demo, stop"
	@echo "  list-packs            Show packs under LEXYS_DIR (and PACKS_DIR if set)"
	@echo "  build / clean / distclean"

# ---- Installs ----

.PHONY: install-browser
install-browser:
	$(PIP) install -e .[browser]

.PHONY: install-headless
install-headless:
	$(PIP) install -e .[headless]

.PHONY: install-all
install-all:
	$(PIP) install -e .[all,dev]

.PHONY: dev
dev: install-all playwright

.PHONY: playwright
playwright:
	$(PY) -m playwright install

# ---- Quality ----

.PHONY: lint
lint:
	ruff check .
	black --check .

.PHONY: format
format:
	ruff check --fix .
	black .

.PHONY: typecheck
typecheck:
	mypy src/$(PKG)

# ---- Tests ----

.PHONY: test
test:
	pytest -q

# ---- Run helpers (Browser path) ----

# Serve Lexy locally
.PHONY: run-lexy
run-lexy:
	@echo "Serving Lexy's Labyrinth from $(LEXYS_DIR) at http://localhost:$(LEXYS_PORT)"
	cd $(LEXYS_DIR) && python3 -m http.server $(LEXYS_PORT)

# PACK must be a .ccl/.dat/.c2g/.c2m
PACK ?=

.PHONY: demo-browser
demo-browser:
	@if [ -z "$(PACK)" ]; then echo "Usage: make demo-browser PACK=/full/path/to/CCLP1.ccl"; exit 1; fi
	@echo "Running browser demo against http://localhost:$(LEXYS_PORT) with PACK=$(PACK)"
	chip-demo --backend browser --url "http://localhost:$(LEXYS_PORT)" --pack "$(PACK)"

.PHONY: demo-browser-headless
demo-browser-headless:
	@if [ -z "$(PACK)" ]; then echo "Usage: make demo-browser-headless PACK=/full/path/to/CCLP1.ccl"; exit 1; fi
	@echo "Running headless browser demo against http://localhost:$(LEXYS_PORT) with PACK=$(PACK)"
	chip-demo --backend browser --url "http://localhost:$(LEXYS_PORT)" --pack "$(PACK)" --headless

# Keep run-demo for muscle memory (browser visible by default)
.PHONY: run-demo
run-demo: demo-browser

# ---- Bridge (Headless engine) ----

.PHONY: run-bridge
run-bridge:
	@echo "Copying bridge.mjs to $(LEXYS_DIR)"
	cp $(BRIDGE_FILE) $(LEXYS_DIR)/bridge.mjs
	cd $(LEXYS_DIR) && node bridge.mjs

# Optional PACKS_DIR to help .ccl resolve to real packs elsewhere
PACKS_DIR ?=

# Auto-detect PACK if not supplied (last resort)
ifeq ($(PACK),)
  PACK := $(shell \
    for f in "$(LEXYS_DIR)/levels/cc1.dat" \
             "$(LEXYS_DIR)/levels/CC1.dat" \
             "$(LEXYS_DIR)/levels/CCLP1.ccl"; do \
      [ -f "$$f" ] && { echo "$$f"; exit 0; }; \
    done; \
    exit 0)
endif

.PHONY: demo-headless
demo-headless:
	@if [ -z "$(PACK)" ]; then \
	  echo "ERROR: No pack found. Pass PACK=/full/path/to/CC1.dat or CCLP1.ccl"; \
	  exit 1; \
	fi
	@echo "Using pack: $(PACK)"
	@echo "Copying bridge.mjs → $(LEXYS_DIR)"
	cp $(BRIDGE_FILE) $(LEXYS_DIR)/bridge.mjs
	@echo "Starting bridge on :$(BRIDGE_PORT) (logs → $(BRIDGE_LOG))"
	@cd $(LEXYS_DIR) && (PACKS_DIR="$(PACKS_DIR)" node bridge.mjs >"$(BRIDGE_LOG)" 2>&1 &) ; echo $$! > /tmp/lexy-bridge.pid
	@echo "Waiting for bridge to be ready..."
	@i=0; \
	while ! curl -fsS "http://127.0.0.1:$(BRIDGE_PORT)/state" >/dev/null 2>&1; do \
	  i=$$((i+1)); [ $$i -gt 100 ] && { echo "Bridge failed to start. Last 60 log lines:"; tail -n 60 "$(BRIDGE_LOG)"; \
	    kill `cat /tmp/lexy-bridge.pid` >/dev/null 2>&1 || true; exit 1; }; \
	  sleep 0.1; \
	done
	@echo "Bridge is up. Running Python demo…"
	@set -e; \
	chip-demo --backend headless --url "http://127.0.0.1:$(BRIDGE_PORT)" --pack "$(PACK)" --level 1 || { \
	  echo "Python demo failed. Bridge logs:"; tail -n 80 "$(BRIDGE_LOG)"; \
	  kill `cat /tmp/lexy-bridge.pid` >/dev/null 2>&1 || true; exit 1; }
	@kill `cat /tmp/lexy-bridge.pid` >/dev/null 2>&1 || true
	@echo "Done."

# See what packs you actually have
.PHONY: list-packs
list-packs:
	@echo "Scanning for packs in $(LEXYS_DIR)/levels $(if $(PACKS_DIR),and $(PACKS_DIR))"
	@find "$(LEXYS_DIR)/levels" $(if $(PACKS_DIR), "$(PACKS_DIR)") -maxdepth 1 -type f \( -iname "*.dat" -o -iname "*.c2g" -o -iname "*.c2m" -o -iname "*.ccl" \) -print || true

# ---- Build & Clean ----

.PHONY: build
build:
	$(PIP) install build
	$(PY) -m build

.PHONY: clean
clean:
	rm -rf build dist *.egg-info
	find . -name ".mypy_cache" -prune -exec rm -rf {} +
	find . -name ".ruff_cache" -prune -exec rm -rf {} +

.PHONY: distclean
distclean: clean
	find . -name "__pycache__" -prune -exec rm -rf {} +
