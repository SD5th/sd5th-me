root := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
export ANSIBLE_CONFIG := $(root)/ansible.cfg

.PHONY: help init check tasks prepare-infisical fill-infisical-keys sync-env bootstrap deploy-clone deploy-start deploy-build deploy-stop deploy-sh

help:
	@echo "make init                  привязать каталог к проекту Infisical (один раз)"
	@echo "make check                 проверить синтаксис плейбуков (без секретов)"
	@echo "make tasks                 показать задачи плейбуков"
	@echo "make prepare-infisical     создать отсутствующие переменные в Infisical (существующие не трогает)"
	@echo "make fill-infisical-keys   сгенерировать ключи ansible-worker и репозитория, перезаписать в Infisical"
	@echo "make sync-env              заполнить deploy/.env из шаблона и Infisical (перезаписывает файл)"
	@echo "make bootstrap             первичная настройка VPS (после prepare-infisical, fill-infisical-keys и sync-env)"
	@echo "make deploy-clone          клонировать или обновить репозиторий на VPS (ветка main)"
	@echo "make deploy-start          создать core/.env из .env.example с секретами и запустить стек (make up)"
	@echo "make deploy-build          собрать образы стека без запуска (make build в core, создаёт core/.env при отсутствии)"
	@echo "make deploy-stop           остановить стек (make down)"
	@echo "make deploy-sh CMD=\"...\"   выполнить команду в core/ на VPS с переменными из deploy/.env"

init:
	cd $(root) && infisical init

check:
	cd $(root) && ansible-playbook --syntax-check -i localhost, playbooks/bootstrap.yml
	cd $(root) && ansible-playbook --syntax-check -i localhost, playbooks/bootstrap-worker.yml
	cd $(root) && ansible-playbook --syntax-check -i localhost, playbooks/deploy-clone.yml
	cd $(root) && ansible-playbook --syntax-check -i localhost, playbooks/deploy-start.yml
	cd $(root) && ansible-playbook --syntax-check -i localhost, playbooks/deploy-build.yml
	cd $(root) && ansible-playbook --syntax-check -i localhost, playbooks/deploy-stop.yml
	cd $(root) && ansible-playbook --syntax-check -i localhost, playbooks/deploy-sh.yml
	cd $(root) && ansible-playbook --syntax-check -i localhost, playbooks/prepare-infisical.yml

tasks:
	cd $(root) && ansible-playbook -i localhost, --list-tasks playbooks/bootstrap.yml
	cd $(root) && ansible-playbook -i localhost, --list-tasks playbooks/bootstrap-worker.yml
	cd $(root) && ansible-playbook -i localhost, --list-tasks playbooks/deploy-clone.yml
	cd $(root) && ansible-playbook -i localhost, --list-tasks playbooks/deploy-start.yml
	cd $(root) && ansible-playbook -i localhost, --list-tasks playbooks/deploy-build.yml
	cd $(root) && ansible-playbook -i localhost, --list-tasks playbooks/deploy-stop.yml
	cd $(root) && ansible-playbook -i localhost, --list-tasks playbooks/deploy-sh.yml

prepare-infisical:
	cd $(root) && ansible-playbook -i localhost, playbooks/prepare-infisical.yml

fill-infisical-keys:
	cd $(root) && ansible-playbook -i localhost, playbooks/fill-infisical-keys.yml

sync-env:
	cd $(root) && python3 sync-env.py

bootstrap:
	cd $(root) && ./run.sh bootstrap

deploy-clone:
	cd $(root) && ./run.sh deploy-clone

deploy-start:
	cd $(root) && ./run.sh deploy-start

deploy-build:
	cd $(root) && ./run.sh deploy-build

deploy-stop:
	cd $(root) && ./run.sh deploy-stop

# CMD передаётся в ansible как extra-var cmd; кавычки внутри CMD не поддерживаются
deploy-sh:
	cd $(root) && ./run.sh deploy-sh -e "cmd=$(CMD)"
