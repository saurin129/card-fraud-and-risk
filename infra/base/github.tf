# GitHub Actions signs in with a short-lived token. There are no stored AWS keys.
# Both roles work only for workflows that run on this repository's main branch.

resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_policy_document" "github" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["repo:${var.github_repository}:ref:refs/heads/main"]
    }
  }
}

locals {
  arn = "arn:aws:%s:${local.region}:${local.account}:%s"
}

data "aws_iam_policy_document" "run_setup" {
  statement {
    actions   = ["ecs:RunTask"]
    resources = [format(local.arn, "ecs", "task-definition/fraud-setup:*")]
  }
  statement {
    actions   = ["ecs:DescribeTasks"]
    resources = [format(local.arn, "ecs", "task/fraud/*")]
  }
  statement {
    actions   = ["iam:PassRole"]
    resources = [aws_iam_role.app["setup"].arn, aws_iam_role.setup_start.arn]
  }
  statement {
    actions   = ["ssm:GetParameter", "ssm:GetParameters"]
    resources = ["${local.parameters}/inputs", "${local.parameters}/sleep-at"]
  }
}

data "aws_iam_policy_document" "deploy" {
  source_policy_documents = [data.aws_iam_policy_document.run_setup.json]
  statement {
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }
  statement {
    actions = [
      "ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:CompleteLayerUpload",
      "ecr:GetDownloadUrlForLayer", "ecr:InitiateLayerUpload", "ecr:PutImage",
      "ecr:UploadLayerPart",
    ]
    resources = [aws_ecr_repository.app.arn]
  }
  statement {
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.pages.arn]
  }
  statement {
    actions   = ["s3:PutObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.pages.arn}/*"]
  }
  statement {
    actions   = ["cloudfront:CreateInvalidation"]
    resources = [aws_cloudfront_distribution.site.arn]
  }
  statement {
    actions   = ["autoscaling:StartInstanceRefresh"]
    resources = [format(local.arn, "autoscaling", "autoScalingGroup:*:autoScalingGroupName/fraud-*")]
  }
}

data "aws_iam_policy_document" "wake_sleep" {
  source_policy_documents = [data.aws_iam_policy_document.run_setup.json]
  statement {
    actions   = ["s3:ListBucket"]
    resources = ["arn:aws:s3:::fraud-state-${local.account}"]
  }
  statement {
    # Its own state only. The base state holds every secret.
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = ["arn:aws:s3:::fraud-state-${local.account}/runtime/*"]
  }
  statement {
    actions = ["ssm:GetParameter", "ssm:GetParameters"]
    resources = [
      "${local.parameters}/app/cache-token", "${local.parameters}/setup/db-owner-password",
      "arn:aws:ssm:${local.region}::parameter/aws/service/ami-amazon-linux-latest/*",
    ]
  }
  statement {
    actions   = ["ssm:PutParameter", "ssm:DeleteParameter"]
    resources = ["${local.parameters}/sleep-at"]
  }
  statement {
    # Nothing here can delete the network, the groups or the gateway in the base part.
    actions = [
      "ec2:AllocateAddress", "ec2:CreateLaunchTemplate", "ec2:CreateLaunchTemplateVersion",
      "ec2:CreateNatGateway", "ec2:CreateRoute", "ec2:CreateTags", "ec2:DeleteLaunchTemplate",
      "ec2:DeleteLaunchTemplateVersions", "ec2:DeleteNatGateway", "ec2:DeleteRoute",
      "ec2:DeleteTags", "ec2:Describe*", "ec2:DisassociateAddress", "ec2:ModifyLaunchTemplate",
      "ec2:ReleaseAddress", "ec2:ReplaceRoute", "ec2:RunInstances",
      "autoscaling:*", "elasticloadbalancing:*",
      "cloudwatch:DeleteAlarms", "cloudwatch:DescribeAlarms", "cloudwatch:ListTagsForResource",
      "cloudwatch:PutMetricAlarm", "cloudwatch:TagResource", "cloudwatch:UntagResource",
      "ecs:DeregisterTaskDefinition", "ecs:DescribeTaskDefinition", "ecs:ListTagsForResource",
      "ecs:RegisterTaskDefinition", "ecs:TagResource",
      "elasticache:Describe*", "elasticache:ListTagsForResource",
      "rds:Describe*", "rds:ListTagsForResource",
    ]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "aws:RequestedRegion"
      values   = [local.region]
    }
  }
  statement {
    actions = ["rds:*"]
    resources = [
      for name in ["db:fraud", "snapshot:fraud-*", "subgrp:fraud", "pg:default*", "og:default*"] :
      format(local.arn, "rds", name)
    ]
  }
  statement {
    actions = [
      "elasticache:AddTagsToResource", "elasticache:CreateReplicationGroup",
      "elasticache:DeleteReplicationGroup", "elasticache:ModifyReplicationGroup",
    ]
    resources = [
      for name in ["replicationgroup:fraud", "cluster:fraud*", "subnetgroup:fraud", "parametergroup:default*"] :
      format(local.arn, "elasticache", name)
    ]
  }
  statement {
    actions = ["apigateway:GET", "apigateway:POST", "apigateway:PATCH", "apigateway:DELETE"]
    resources = flatten([
      for part in ["integrations", "routes"] : [
        for end in ["", "/*"] :
        "arn:aws:apigateway:${local.region}::/apis/${aws_apigatewayv2_api.api.id}/${part}${end}"
      ]
    ])
  }
  statement {
    actions   = ["iam:PassRole"]
    resources = [aws_iam_role.app["api"].arn, aws_iam_role.app["worker"].arn]
  }
  statement {
    actions   = ["iam:GetInstanceProfile"]
    resources = [for p in aws_iam_instance_profile.app : p.arn]
  }
  statement {
    # AWS makes these roles for itself the first time each service is used.
    actions   = ["iam:CreateServiceLinkedRole"]
    resources = ["arn:aws:iam::${local.account}:role/aws-service-role/*"]
    condition {
      test     = "StringEquals"
      variable = "iam:AWSServiceName"
      values = [
        for s in ["autoscaling", "elasticloadbalancing", "rds", "elasticache", "ecs"] :
        "${s}.amazonaws.com"
      ]
    }
  }
}

resource "aws_iam_role" "github" {
  for_each             = toset(["deploy", "wake-sleep"])
  name                 = "fraud-${each.key}"
  assume_role_policy   = data.aws_iam_policy_document.github.json
  max_session_duration = 7200
}

resource "aws_iam_role_policy" "deploy" {
  name   = "deploy"
  role   = aws_iam_role.github["deploy"].id
  policy = data.aws_iam_policy_document.deploy.json
}

resource "aws_iam_role_policy" "wake_sleep" {
  name   = "wake-sleep"
  role   = aws_iam_role.github["wake-sleep"].id
  policy = data.aws_iam_policy_document.wake_sleep.json
}
