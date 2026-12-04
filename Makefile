# Shortcuts. On Windows without make, run the commands after each colon line by hand.
.PHONY: up down seed advance status reset test psql-erp

up:
	docker compose up -d --wait

down:
	docker compose down

seed:
	python -m generator init
	python -m generator run --as-of 2026-11-30

advance:
	python -m generator advance --days 1

status:
	python -m generator status

reset:
	python -m generator reset --yes

test:
	pytest -q

psql-erp:
	docker exec -it keystone-postgres psql -U keystone -d erp
