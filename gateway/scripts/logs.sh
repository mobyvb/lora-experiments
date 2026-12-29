#!/bin/bash
# Follow the bridge, worker and board logs. Extra args go to journalctl,
# e.g. ./logs.sh -n 200 --no-pager. Add the dev server with: ./logs.sh -u temporal-dev
exec journalctl -f -u mesh-radio-bridge -u mesh-workflow-worker -u mesh-coordinator-board "$@"
