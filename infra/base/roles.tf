# One role per component, each with only what it needs.

locals {
  parameters = "arn:aws:ssm:${local.region}:${local.account}:parameter/fraud"
  model      = trimprefix(var.agent_model, "us.")
  profile    = "arn:aws:bedrock:${local.region}:${local.account}:inference-profile/${var.agent_model}"

  pull_image = [
    { actions = ["ecr:GetAuthorizationToken"], resources = ["*"] },
    {
      actions = [
        "ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer",
      ]
      resources = [aws_ecr_repository.app.arn]
    },
  ]
  # Session Manager without AWS's own policy for it, which can read every parameter.
  session_manager = [{
    actions = [
      "ssm:UpdateInstanceInformation", "ssmmessages:CreateControlChannel",
      "ssmmessages:CreateDataChannel", "ssmmessages:OpenControlChannel",
      "ssmmessages:OpenDataChannel",
    ]
    resources = ["*"]
  }]
  write_logs = {
    for name, group in aws_cloudwatch_log_group.app : name => [{
      actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
      resources = ["${group.arn}:*"]
    }]
  }

  statements = {
    api = concat(local.pull_image, local.session_manager, local.write_logs["api"], [
      { actions = ["ssm:GetParameter"], resources = ["${local.parameters}/app/*", "${local.parameters}/api/*"] },
      {
        actions   = ["cognito-idp:AdminGetUser", "cognito-idp:AdminInitiateAuth"]
        resources = [aws_cognito_user_pool.main.arn]
      },
    ])
    worker = concat(local.pull_image, local.session_manager, local.write_logs["worker"], [
      { actions = ["ssm:GetParameter"], resources = ["${local.parameters}/app/*"] },
      { actions = ["bedrock:InvokeModel"], resources = [local.profile] },
      {
        # The US profile may answer from any of these regions, but only through the profile.
        actions = ["bedrock:InvokeModel"]
        resources = [
          for r in ["us-east-1", "us-east-2", "us-west-2"] :
          "arn:aws:bedrock:${r}::foundation-model/${local.model}"
        ]
        condition = { "bedrock:InferenceProfileArn" = local.profile }
      },
      {
        actions   = ["cloudwatch:PutMetricData"]
        resources = ["*"]
        condition = { "cloudwatch:namespace" = "Fraud" }
      },
    ])
    setup = [{
      actions = [
        "cognito-idp:AdminCreateUser", "cognito-idp:AdminGetUser", "cognito-idp:AdminSetUserPassword",
      ]
      resources = [aws_cognito_user_pool.main.arn]
    }]
  }
}

data "aws_iam_policy_document" "used_by" {
  for_each = { ec2 = "ec2.amazonaws.com", ecs = "ecs-tasks.amazonaws.com" }
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = [each.value]
    }
  }
}

data "aws_iam_policy_document" "app" {
  for_each = local.statements
  dynamic "statement" {
    for_each = each.value
    content {
      actions   = statement.value.actions
      resources = statement.value.resources
      dynamic "condition" {
        for_each = try(statement.value.condition, {})
        content {
          test     = "StringEquals"
          variable = condition.key
          values   = [condition.value]
        }
      }
    }
  }
}

resource "aws_iam_role" "app" {
  for_each           = local.statements
  name               = "fraud-${each.key}"
  assume_role_policy = data.aws_iam_policy_document.used_by[each.key == "setup" ? "ecs" : "ec2"].json
}

resource "aws_iam_role_policy" "app" {
  for_each = local.statements
  name     = "app"
  role     = aws_iam_role.app[each.key].id
  policy   = data.aws_iam_policy_document.app[each.key].json
}

resource "aws_iam_instance_profile" "app" {
  for_each = toset(["api", "worker"])
  name     = "fraud-${each.key}"
  role     = aws_iam_role.app[each.key].name
}

# Used by AWS to start the setup task: fetches the image and the secrets, and writes the log.
data "aws_iam_policy_document" "setup_start" {
  dynamic "statement" {
    for_each = concat(local.pull_image, local.write_logs["setup"], [{
      actions   = ["ssm:GetParameters"]
      resources = ["${local.parameters}/app/db-password", "${local.parameters}/setup/*"]
    }])
    content {
      actions   = statement.value.actions
      resources = statement.value.resources
    }
  }
}

resource "aws_iam_role" "setup_start" {
  name               = "fraud-setup-start"
  assume_role_policy = data.aws_iam_policy_document.used_by["ecs"].json
}

resource "aws_iam_role_policy" "setup_start" {
  name   = "start"
  role   = aws_iam_role.setup_start.id
  policy = data.aws_iam_policy_document.setup_start.json
}
