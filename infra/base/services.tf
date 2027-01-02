# Images, logs, alerts and the budget.

resource "aws_ecr_repository" "app" {
  name                 = "fraud-app"
  image_tag_mutability = "MUTABLE" # the "live" tag moves with each deploy
  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_lifecycle_policy" "app" {
  repository = aws_ecr_repository.app.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the last five"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 5 }
      action       = { type = "expire" }
    }]
  })
}

resource "aws_ecs_cluster" "main" {
  name = "fraud" # runs only the setup task
}

resource "aws_cloudwatch_log_group" "app" {
  for_each          = toset(["api", "worker", "setup"])
  name              = "/fraud/${each.key}"
  retention_in_days = 30
}

resource "aws_cloudwatch_log_metric_filter" "fallback" {
  name           = "fraud-agent-fallbacks"
  log_group_name = aws_cloudwatch_log_group.app["worker"].name
  pattern        = "\"fallback:\""
  metric_transformation {
    namespace = "Fraud"
    name      = "AgentFallbacks"
    value     = "1"
  }
}

resource "aws_sns_topic" "alerts" {
  name = "fraud-alerts"
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

# Covers the whole account, so it also catches a demo that never went to sleep.
resource "aws_budgets_budget" "month" {
  name         = "fraud-month"
  budget_type  = "COST"
  limit_amount = "25"
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  dynamic "notification" {
    for_each = [10, 25]
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "ABSOLUTE_VALUE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = [var.alert_email]
    }
  }
}
