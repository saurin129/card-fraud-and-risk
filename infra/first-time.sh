#!/bin/bash
# Run once, on your own computer: makes the private bucket that keeps Terraform's notes.
# The notes include the generated passwords, so nothing else may read it.
set -euo pipefail
export AWS_DEFAULT_REGION=us-east-1 AWS_PAGER=""

bucket="fraud-state-$(aws sts get-caller-identity --query Account --output text)"
if ! aws s3api head-bucket --bucket "$bucket" 2>/dev/null; then
  aws s3api create-bucket --bucket "$bucket" >/dev/null
fi
aws s3api put-public-access-block --bucket "$bucket" --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-versioning --bucket "$bucket" --versioning-configuration Status=Enabled
cd "$(dirname "$0")/base"
terraform init -input=false -backend-config="bucket=$bucket"
