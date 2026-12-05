root := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
compose := docker compose --project-directory $(root)

.PHONY: up down ps logs config

up:
	$(compose) up -d --build

down:
	$(compose) down

ps:
	$(compose) ps

logs:
	$(compose) logs -f $(s)

config:
	$(compose) config
