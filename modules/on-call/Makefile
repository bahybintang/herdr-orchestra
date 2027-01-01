SHELL := /bin/bash
.DEFAULT_GOAL := help

# The first Python found is also the one launchd runs. macOS ties its permissions to that program, so keep it the same.
PY       ?= $(firstword $(wildcard /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3))
HOME_DIR := $(HOME)/.oncall-agent
APP      := $(HOME_DIR)/app
AGENTS   := $(HOME)/Library/LaunchAgents
JOBS     := $(HOME_DIR)/launchd
LABELS   := me.oncall-agent me.oncall-agent.watchdog
# Loaded in both modes, also while on-call is off. Not one of LABELS: the switch must never unload it.
MINUTE   := me.oncall-agent.minute
DOMAIN    = gui/$$(id -u)
# launchd answers by user, not by folder: a test in another home must never reach the real jobs.
FIRST    ?= test# what runs before the code is copied. install.sh leaves the tests out: they need tools that a user may not have, such as Chrome
OWN      := $(shell $(PY) -c 'import os,pwd; r=os.path.realpath; print(int(r(os.path.expanduser("~"))==r(pwd.getpwuid(os.getuid()).pw_dir)))')
MODE     ?= busy
PORT     ?= 8801

help:            ## Show this list
	@awk -F ':.*## ' '/^[a-z-]+:.*## / {printf "  make %-14s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

test:            ## Run the Python tests, all files at once
	@$(PY) -m tests

test-ui: node_modules ## Check the types of the dashboard (needs Node)
	cd ui && npm run --silent check

ui: node_modules ## Build the dashboard into oncall_agent/static (needs Node)
	cd ui && npm run build

node_modules:
	@[ -d ui/node_modules ] || (cd ui && npm ci)

demo:            ## Dashboard with invented alerts: make demo MODE=alarm PORT=8801
	$(PY) -m oncall_agent demo $(MODE) $(PORT)

docker-build:    ## Build the agent image and the demo image
	docker compose --profile agent --profile demo build

docker-test:     ## Run the Python tests in a Linux container
	docker build -f deploy/docker/Dockerfile --target test -t oncall-agent:test .
	docker run --rm --init --read-only --tmpfs /tmp:exec --cap-drop ALL oncall-agent:test

docker-demo:     ## Run the demo in a container on http://127.0.0.1:8801
	docker compose --profile demo up --build demo

copy:
	@[ "$$(uname)" = Darwin ] || { echo "This installs a launchd service, so it needs a Mac. Use Docker on Linux."; exit 1; }
	mkdir -p -m 700 $(HOME_DIR) $(HOME_DIR)/data
	mkdir -p $(APP) $(HOME)/.local/bin
	@if [ -d $(APP)/oncall_agent ]; then rsync -a --delete --exclude __pycache__ $(APP)/oncall_agent/ $(HOME_DIR)/previous/; fi
	rsync -a --delete --exclude __pycache__ oncall_agent/ $(APP)/oncall_agent/
	install -m 755 bin/oncall $(HOME)/.local/bin/oncall

define plists
	@mkdir -p $(1); for l in $(2); do \
	  new=$(HOME_DIR)/$$l.plist.new; \
	  sed -e 's|@PYTHON@|$(PY)|g' -e 's|@HOME_DIR@|$(HOME_DIR)|g' deploy/launchd/$$l.plist.in > $$new && plutil -lint -s $$new || exit 1; \
	  if [ -f $(AGENTS)/$$l.plist ] && ! cmp -s $(AGENTS)/$$l.plist $$new; then cp -p $(AGENTS)/$$l.plist $(HOME_DIR)/$$l.plist.before; fi; \
	  mv $$new $(1)/$$l.plist; \
	done
endef

install: $(FIRST) ## Mac: copy the code and run it always, as login items
	@$(MAKE) --no-print-directory copy
	rm -rf $(JOBS)
	$(call plists,$(AGENTS),$(LABELS) $(MINUTE))
	@$(MAKE) --no-print-directory reload RELOAD="$(LABELS) $(MINUTE)"

on-demand: $(FIRST) ## Mac: copy the code and run it only while it is turned on (oncall power on, or Herdr)
	@$(MAKE) --no-print-directory copy
	@if [ $(OWN) = 1 ] && [ ! -d $(JOBS) ]; then \
	  [ "$$(cd $(APP) && $(PY) -m oncall_agent power idle)" = idle ] || { echo "It is on duty or works on alerts. Run: oncall stop. Then try again."; exit 1; }; \
	  for l in $(LABELS); do launchctl bootout $(DOMAIN)/$$l 2>/dev/null; for i in $$(seq 70); do launchctl print $(DOMAIN)/$$l >/dev/null 2>&1 || break; sleep 1; done; done; \
	fi
	$(call plists,$(JOBS),$(LABELS))
	$(call plists,$(AGENTS),$(MINUTE))
	@for l in $(LABELS); do if [ -f $(AGENTS)/$$l.plist ]; then mv $(AGENTS)/$$l.plist $(HOME_DIR)/$$l.plist.login; fi; done
	@$(MAKE) --no-print-directory reload RELOAD=$(MINUTE)
	@echo "It is off now. Turn it on: oncall power on"

reload:
	@[ $(OWN) = 1 ] || { echo "Nothing was started: this is not your own home folder."; exit 0; }; \
	for l in $(RELOAD); do \
	  launchctl bootout $(DOMAIN)/$$l 2>/dev/null; \
	  for i in 1 2 3 4 5 6 7 8 9 10; do launchctl bootstrap $(DOMAIN) $(AGENTS)/$$l.plist 2>/dev/null && break; sleep 1; done; \
	  launchctl print $(DOMAIN)/$$l > /dev/null || { echo "$$l did not start"; exit 1; }; echo "started $$l"; \
	done

deploy: $(FIRST)  ## Mac: test, copy the code and restart the service if it runs
	@$(MAKE) --no-print-directory copy
	$(call plists,$(AGENTS),$(MINUTE))
	@$(MAKE) --no-print-directory reload RELOAD=$(MINUTE)
	@cd $(APP) && $(PY) -m oncall_agent power restart

rollback:        ## Mac: go back to the code of before the last deploy and restart
	@[ -d $(HOME_DIR)/previous ] || { echo "There is no earlier version in $(HOME_DIR)/previous"; exit 1; }
	rsync -a --delete $(HOME_DIR)/previous/ $(APP)/oncall_agent/
	@if [ $(OWN) = 1 ] && launchctl print $(DOMAIN)/me.oncall-agent >/dev/null 2>&1; then launchctl kickstart -k $(DOMAIN)/me.oncall-agent; fi

.PHONY: help test test-ui ui node_modules demo docker-build docker-test docker-demo copy install on-demand reload deploy rollback
