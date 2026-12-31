.PHONY: up down reset logs test

up: ## Start everything and wait until it is healthy
	docker compose up --build --detach --wait
	@echo "Open http://localhost:$${WEB_PORT:-5173}"

down: ## Stop everything, keep the database
	docker compose down

reset: ## Stop everything and delete the local database
	docker compose down --volumes

logs:
	docker compose logs --follow

test:
	docker compose run --rm --no-deps --build api-test
	docker compose run --rm --no-deps --build web-test
