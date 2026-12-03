.PHONY: start status stop restart logs test

start:
	@./scripts/server.sh start

status:
	@./scripts/server.sh status

stop:
	@./scripts/server.sh stop

restart:
	@./scripts/server.sh restart

logs:
	@./scripts/server.sh logs

test:
	@uv run --no-sync pytest -v
