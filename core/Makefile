root := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
compose := docker compose --project-directory $(root)

.PHONY: up start down ps logs config build

up:
	$(MAKE) -C $(root) build
	$(MAKE) -C $(root) start

start:
	$(compose) up -d --no-build

build:
	@for svc in $(if $(s),$(s),$$($(compose) config --services)); do $(compose) build "$$svc" || exit 1; done

down:
	$(compose) down

ps:
	$(compose) ps

logs:
	$(compose) logs -f $(s)

config:
	$(compose) config
