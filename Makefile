# Makefile — cloud-native-order-platform
# Local developer entry points. CI (.github/workflows/ci.yml) runs the same
# validations; `make validate` mirrors the terraform/k8s/ansible/promtool jobs.

PYTHON ?= python3
BASE_URL ?= http://localhost:8000
COMPOSE ?= docker compose
# promtool from PATH, or the pinned copy downloaded under ~/workspace/.tools
PROMTOOL ?= $(shell command -v promtool 2>/dev/null || ls $(HOME)/workspace/.tools/prometheus-*/promtool 2>/dev/null | head -n1)

.PHONY: help test lint up down smoke validate validate-terraform validate-k8s validate-ansible validate-prometheus

help: ## Show available targets
	@grep -E '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-22s %s\n", $$1, $$2}'

test: ## Run the Python test suite
	$(PYTHON) -m pytest -q

lint: ## Ruff (python) + shellcheck (scripts, when installed)
	ruff check app $(if $(wildcard tests),tests)
	@if command -v shellcheck >/dev/null 2>&1; then \
		shellcheck scripts/*.sh; \
	else \
		echo "shellcheck not installed — falling back to bash -n"; \
		for f in scripts/*.sh; do bash -n "$$f"; done; \
	fi

up: ## Build and start the local stack, wait for health
	BASE_URL=$(BASE_URL) ./scripts/deploy-local.sh

down: ## Stop the local stack (keeps volumes)
	$(COMPOSE) down

smoke: ## Create a test order through the API and read it back
	BASE_URL=$(BASE_URL) ./scripts/smoke.sh

validate: validate-terraform validate-k8s validate-ansible validate-prometheus ## All static validations (same as CI)

validate-terraform: ## terraform fmt -check + init -backend=false + validate
	cd terraform && terraform fmt -check -recursive -diff
	cd terraform && terraform init -backend=false -input=false >/dev/null && terraform validate

validate-k8s: ## kustomize build dev/prod + kubeconform (when installed)
	@set -e; for env in dev prod; do \
		dir=""; \
		for candidate in k8s/overlays/$$env k8s/$$env kubernetes/overlays/$$env; do \
			if [ -f "$$candidate/kustomization.yaml" ] || [ -f "$$candidate/kustomization.yml" ]; then dir="$$candidate"; break; fi; \
		done; \
		if [ -z "$$dir" ]; then echo "no kustomize overlay found for $$env" >&2; exit 1; fi; \
		echo "== $$env: kustomize build $$dir"; \
		if command -v kustomize >/dev/null 2>&1; then \
			kustomize build "$$dir" > /tmp/manifests-$$env.yaml; \
		elif command -v kubectl >/dev/null 2>&1; then \
			kubectl kustomize "$$dir" > /tmp/manifests-$$env.yaml; \
		else \
			echo "kustomize/kubectl not installed — skipping render for $$env"; continue; \
		fi; \
		if command -v kubeconform >/dev/null 2>&1; then \
			kubeconform -strict -summary -ignore-missing-schemas /tmp/manifests-$$env.yaml; \
		else \
			echo "kubeconform not installed — rendered /tmp/manifests-$$env.yaml only"; \
		fi; \
	done

validate-ansible: ## ansible-lint (when installed)
	@if command -v ansible-lint >/dev/null 2>&1; then \
		ansible-lint ansible/; \
	else \
		echo "ansible-lint not installed — skipping (CI still runs it)"; \
	fi

validate-prometheus: ## promtool check config + rules
	@if [ -z "$(PROMTOOL)" ]; then \
		echo "promtool not found (PATH or ~/workspace/.tools) — see observability/prometheus/prometheus.yml" >&2; exit 1; \
	fi
	$(PROMTOOL) check config observability/prometheus/prometheus.yml
	$(PROMTOOL) check rules observability/prometheus/rules/alerts.yml
