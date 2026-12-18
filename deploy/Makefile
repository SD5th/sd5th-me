root := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
export ANSIBLE_CONFIG := $(root)/ansible.cfg

.PHONY: help init check tasks sync-env bootstrap deploy-clone deploy-up deploy-build deploy-down deploy-sh

help:
	@echo "make init                  привязать каталог к проекту Infisical (один раз)"
	@echo "make check                 проверить синтаксис плейбуков (без секретов)"
	@echo "make tasks                 показать задачи плейбуков"
	@echo "make sync-env              заполнить deploy/.env; создать отсутствующие ключи и остановиться"
	@echo "make bootstrap             первичная настройка VPS (после успешного make sync-env)"
	@echo "make deploy-clone          клонировать или обновить репозиторий на VPS (ветка main)"
	@echo "make deploy-up             создать core/.env, последовательно собрать образы и поднять стек"
	@echo "make deploy-build          собрать образы стека без запуска (make build в core, создаёт core/.env при отсутствии)"
	@echo "make deploy-down           остановить стек (make down)"
	@echo "make deploy-sh CMD=\"...\"   выполнить команду в core/ на VPS с переменными из deploy/.env"

init:
	cd $(root) && infisical init

check:
	cd $(root) && ansible-playbook --syntax-check -i localhost, playbooks/bootstrap.yml
	cd $(root) && ansible-playbook --syntax-check -i localhost, playbooks/bootstrap-worker.yml
	cd $(root) && ansible-playbook --syntax-check -i localhost, playbooks/deploy-clone.yml
	cd $(root) && ansible-playbook --syntax-check -i localhost, playbooks/deploy-up.yml
	cd $(root) && ansible-playbook --syntax-check -i localhost, playbooks/deploy-build.yml
	cd $(root) && ansible-playbook --syntax-check -i localhost, playbooks/deploy-down.yml
	cd $(root) && ansible-playbook --syntax-check -i localhost, playbooks/deploy-sh.yml

tasks:
	cd $(root) && ansible-playbook -i localhost, --list-tasks playbooks/bootstrap.yml
	cd $(root) && ansible-playbook -i localhost, --list-tasks playbooks/bootstrap-worker.yml
	cd $(root) && ansible-playbook -i localhost, --list-tasks playbooks/deploy-clone.yml
	cd $(root) && ansible-playbook -i localhost, --list-tasks playbooks/deploy-up.yml
	cd $(root) && ansible-playbook -i localhost, --list-tasks playbooks/deploy-build.yml
	cd $(root) && ansible-playbook -i localhost, --list-tasks playbooks/deploy-down.yml
	cd $(root) && ansible-playbook -i localhost, --list-tasks playbooks/deploy-sh.yml

sync-env:
	cd $(root) && python3 sync-env.py

bootstrap:
	cd $(root) && ./run.sh bootstrap

deploy-clone:
	cd $(root) && ./run.sh deploy-clone

deploy-up:
	cd $(root) && ./run.sh deploy-up

deploy-build:
	cd $(root) && ./run.sh deploy-build

deploy-down:
	cd $(root) && ./run.sh deploy-down

# CMD передаётся в ansible как extra-var cmd; кавычки внутри CMD не поддерживаются
deploy-sh:
	cd $(root) && ./run.sh deploy-sh -e "cmd=$(CMD)"
