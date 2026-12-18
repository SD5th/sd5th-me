root := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
export ANSIBLE_CONFIG := $(root)/ansible.cfg

BRANCH ?= main

.PHONY: help init sync-env create-worker bootstrap deploy-up deploy-build deploy-down deploy-sh backup-restore

help:
	@echo "make init                  привязать каталог к проекту Infisical (один раз)"
	@echo "make sync-env              при необходимости войти в Infisical и обновить deploy/.env"
	@echo "make create-worker         создать доступ для ansible-worker через root"
	@echo "make bootstrap             применить настройку VPS через ansible-worker (повторяемая команда)"
	@echo "make deploy-up [BRANCH=dev]  обновить репозиторий, создать core/.env, собрать образы и поднять стек"
	@echo "make deploy-build [BRANCH=dev] собрать образы стека без запуска (make build в core, создаёт core/.env при отсутствии)"
	@echo "make deploy-down           остановить стек (make down)"
	@echo "make deploy-sh CMD=\"...\"   выполнить команду в core/ на VPS с переменными из deploy/.env"
	@echo "make backup-restore MODULE=... SNAPSHOT=... CONFIRM=YES восстановить модуль"

init:
	cd $(root) && infisical init

sync-env:
	cd $(root) && python3 sync-env.py

create-worker:
	cd $(root) && ./run.sh create-worker

bootstrap:
	cd $(root) && ./run.sh bootstrap

deploy-up:
	cd $(root) && ./run.sh deploy-up -e "deploy_branch=$(BRANCH)"

deploy-build:
	cd $(root) && ./run.sh deploy-build -e "deploy_branch=$(BRANCH)"

deploy-down:
	cd $(root) && ./run.sh deploy-down

# CMD передаётся в ansible как extra-var cmd; кавычки внутри CMD не поддерживаются
deploy-sh:
	cd $(root) && ./run.sh deploy-sh -e "cmd=$(CMD)"

backup-restore:
	cd $(root) && ./run.sh backup-restore -e "backup_module=$(MODULE)" -e "backup_snapshot=$(SNAPSHOT)" -e "confirm_restore=$(CONFIRM)"
