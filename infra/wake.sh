#!/bin/bash
# Creates the servers, database and cache, then checks that the demo answers.
# Usage: infra/wake.sh HOURS. While it is awake, this only changes when it will sleep.
hours=${1:-4}
if [[ ! "$hours" =~ ^([1-9]|1[0-2])$ ]]; then
  echo "Choose 1 to 12 hours."
  exit 1
fi
source "$(dirname "$0")/common.sh"

# Written first, so that a wake that fails halfway is also put back to sleep.
aws ssm put-parameter --name /fraud/sleep-at --type String --overwrite \
  --value "$(($(date +%s) + hours * 3600))" >/dev/null

snapshot=$(snapshots | tail -n 1)
if [[ "$(database)" == none ]]; then
  echo "Starting from ${snapshot:-an empty database}. This takes about 20 minutes."
fi
terraform_runtime apply -var "snapshot=$snapshot" -var "agents=${AGENTS:-stand-in}"
./setup.sh

for _ in {1..30}; do
  if curl --silent --fail --max-time 10 --output /dev/null "https://$domain/api/status"; then
    echo "The demo is awake. Hours until it sleeps by itself: $hours."
    exit 0
  fi
  sleep 10
done
echo "The servers were created, but the demo does not answer. Look at the alarms and logs, then run Sleep."
exit 1
