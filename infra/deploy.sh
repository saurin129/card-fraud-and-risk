#!/bin/bash
# Publishes the image (already built as fraud-app) and the pages (already built in frontend/dist).
source "$(dirname "$0")/common.sh"

image=$(input .image)
aws ecr get-login-password |
  docker login --username AWS --password-stdin "${image%%/*}" >/dev/null
for tag in "${GITHUB_SHA:-manual}" live; do
  docker tag fraud-app "${image%:*}:$tag"
  docker push --quiet "${image%:*}:$tag" >/dev/null
done
echo "The image is published."

if [[ -n "$(sleep_at)" ]]; then
  ./setup.sh
  for group in fraud-api fraud-worker; do
    aws autoscaling start-instance-refresh --auto-scaling-group-name "$group" \
      --preferences MinHealthyPercentage=100,MaxHealthyPercentage=200 >/dev/null
  done
  echo "The servers are being replaced one by one."
fi

# Files in assets/ have a new name whenever they change, so browsers may keep them.
bucket="s3://$(input .pages_bucket)"
aws s3 sync ../frontend/dist/assets "$bucket/assets" --only-show-errors \
  --cache-control "public, max-age=31536000, immutable"
aws s3 sync ../frontend/dist "$bucket" --exclude "assets/*" --only-show-errors \
  --cache-control "no-cache"
aws cloudfront create-invalidation --distribution-id "$(input .distribution_id)" \
  --paths "/*" >/dev/null
echo "The pages are published."
