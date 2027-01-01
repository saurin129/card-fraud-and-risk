#!/bin/bash
# Saves the database, then deletes everything that charges by the hour.
# Usage: infra/sleep.sh now, or infra/sleep.sh if-due to do it only when the time is up.
source "$(dirname "$0")/common.sh"

due=$(sleep_at)
if [[ -z "$due" ]]; then
  echo "The demo is already asleep."
  exit 0
fi
if [[ "${1:-}" != now && "$(date +%s)" -lt "$due" ]]; then
  echo "Not yet. It sleeps in $(((due - $(date +%s)) / 60)) minutes."
  exit 0
fi

if [[ "$(database)" != none ]]; then
  # Stop the servers first, so nothing changes after the snapshot. Reviews that are waiting are
  # in the database and go on after the next wake.
  groups=$(aws autoscaling describe-auto-scaling-groups \
    --query "AutoScalingGroups[?starts_with(AutoScalingGroupName, 'fraud-')].AutoScalingGroupName" \
    --output text)
  for group in $groups; do
    aws autoscaling update-auto-scaling-group --auto-scaling-group-name "$group" \
      --min-size 0 --desired-capacity 0
  done
  for _ in {1..60}; do
    left=$(aws autoscaling describe-auto-scaling-groups --query \
      "length(AutoScalingGroups[?starts_with(AutoScalingGroupName, 'fraud-')].Instances[])" \
      --output text)
    [[ "$left" == 0 ]] && break
    sleep 10
  done
  if [[ "$left" != 0 ]]; then
    echo "The servers did not stop. Nothing was deleted."
    exit 1
  fi

  aws rds wait db-instance-available --db-instance-identifier fraud
  snapshot="fraud-$(date -u +%Y%m%d-%H%M%S)"
  aws rds create-db-snapshot --db-instance-identifier fraud \
    --db-snapshot-identifier "$snapshot" >/dev/null
  aws rds wait db-snapshot-available --db-snapshot-identifier "$snapshot"
  # Nothing is deleted unless the new snapshot is there and complete.
  if [[ "$(snapshots | tail -n 1)" != "$snapshot" ]]; then
    echo "The snapshot is not ready. Nothing was deleted."
    exit 1
  fi
  echo "Saved $snapshot."
fi

terraform_runtime destroy
snapshots | head -n -2 | while read -r old; do
  aws rds delete-db-snapshot --db-snapshot-identifier "$old" >/dev/null
done
aws ssm delete-parameter --name /fraud/sleep-at
echo "The demo is asleep."
