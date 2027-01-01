.PHONY: infra-check up down reset logs test calibrate agent-check

# Without the Compose plugin, Docker only says "unknown flag", which explains nothing.
ifneq ($(shell docker compose version >/dev/null 2>&1 && echo ok),ok)
$(error Docker Compose was not found. Install Docker Desktop, open it, and try again. See "If it does not start" in README.md)
endif

up: ## Start everything and wait until it is healthy
	docker compose run --rm --build setup
	docker compose up --build --detach --wait
	@echo "Open http://localhost:$${WEB_PORT:-5173}"

down: ## Stop everything, keep the database
	docker compose down

reset: ## Stop everything and delete the local database
	docker compose down --volumes

logs:
	docker compose logs --follow

test:
	docker compose run --rm --build api-test
	docker compose rm --stop --force test-db test-cache
	docker compose run --rm --no-deps --build web-test

calibrate: ## Show how much made-up fraud the rules catch
	docker compose run --rm --no-deps --build setup python -m fraud_app.calibration

agent-check: ## Try the agents on a few made-up charges. Costs money when AGENTS=bedrock
	docker compose run --rm --no-deps --build worker python -m fraud_app.agent.check

infra-check: ## Check the AWS files without an AWS account
	terraform fmt -check -recursive infra
	for part in base runtime; do \
		terraform -chdir=infra/$$part init -backend=false -input=false >/dev/null && \
		terraform -chdir=infra/$$part validate || exit 1; \
	done
	shellcheck --external-sources --source-path=infra infra/*.sh
