# Shared by the scripts beside it. Their output is public, so it never shows AWS answers in full.
# shellcheck shell=bash
set -euo pipefail
export AWS_REGION=us-east-1 AWS_DEFAULT_REGION=us-east-1 AWS_PAGER=""
cd "$(dirname "${BASH_SOURCE[0]}")"

account=$(aws sts get-caller-identity --query Account --output text)
# Keeps the account ID and the domain out of the public log.
hide() { if [[ -n "${GITHUB_ACTIONS:-}" ]]; then echo "::add-mask::$1"; fi; }
hide "$account"

inputs=$(aws ssm get-parameter --name /fraud/inputs --query Parameter.Value --output text)
input() { jq -er "$1" <<<"$inputs"; }
domain=$(input .domain)
hide "$domain"

# When the demo should sleep, in seconds since 1970. Empty while it sleeps.
sleep_at() {
  aws ssm get-parameters --names /fraud/sleep-at --query 'Parameters[0].Value' --output text |
    sed 's/^None$//'
}

# Database states: available, creating and so on, or "none".
database() {
  aws rds describe-db-instances \
    --query "DBInstances[?DBInstanceIdentifier=='fraud'].DBInstanceStatus | [0]" --output text |
    sed 's/^None$/none/'
}

# Our finished snapshots, oldest first.
snapshots() {
  aws rds describe-db-snapshots --db-instance-identifier fraud --snapshot-type manual --query \
    "sort_by(DBSnapshots[?Status=='available' && starts_with(DBSnapshotIdentifier, 'fraud-')], &SnapshotCreateTime)[].DBSnapshotIdentifier" \
    --output text | tr '\t' '\n' | sed '/^None$/d; /^$/d'
}

# Only errors are shown, because plans and outputs would be public.
terraform_runtime() {
  local log
  log=$(mktemp)
  terraform -chdir=runtime init -input=false -no-color \
    -backend-config="bucket=fraud-state-$account" >"$log" 2>&1 &&
    terraform -chdir=runtime "$@" -input=false -no-color -auto-approve >"$log" 2>&1 && return
  echo "Terraform failed:"
  grep -A 6 "Error:" "$log" || true
  return 1
}
