#!/bin/bash
# Creates the tables, the mock people and their sign-ins, or brings them up to date.
source "$(dirname "$0")/common.sh"

network=$(input '{awsvpcConfiguration: {subnets: .private_subnets,
  securityGroups: [.security_groups.setup], assignPublicIp: "DISABLED"}}')
task=$(aws ecs run-task --cluster fraud --task-definition fraud-setup --launch-type FARGATE \
  --network-configuration "$network" --query 'tasks[0].taskArn' --output text)
aws ecs wait tasks-stopped --cluster fraud --tasks "$task"
code=$(aws ecs describe-tasks --cluster fraud --tasks "$task" \
  --query 'tasks[0].containers[0].exitCode' --output text)
if [[ "$code" != 0 ]]; then
  echo "The setup task failed. Its log is in CloudWatch, under /fraud/setup."
  exit 1
fi
echo "The database is ready."
