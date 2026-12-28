.PHONY: help seed-reset api gateway web test package-check verifier

help:
	@echo "targets: seed-reset | api | gateway | web | test | package-check | verifier"

seed-reset:
	cd workspace/shijie_parking && $(MAKE) seed-reset

api:
	cd workspace/shijie_parking && $(MAKE) api

gateway:
	cd workspace/shijie_parking && $(MAKE) gateway

web:
	cd workspace/shijie_parking && $(MAKE) web

test:
	cd workspace/shijie_parking && $(MAKE) test

package-check:
	python scripts/check_package.py

verifier:
	python verifier/run_all.py
