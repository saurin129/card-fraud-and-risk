locals {
  alarms = {
    api-errors = {
      about      = "The API answered with server errors"
      namespace  = "AWS/ApplicationELB"
      metric     = "HTTPCode_Target_5XX_Count"
      above      = 5
      dimensions = { LoadBalancer = aws_lb.api.arn_suffix }
    }
    unhealthy-servers = {
      about     = "An API server fails its health check"
      namespace = "AWS/ApplicationELB"
      metric    = "UnHealthyHostCount"
      above     = 0
      dimensions = {
        LoadBalancer = aws_lb.api.arn_suffix
        TargetGroup  = aws_lb_target_group.api.arn_suffix
      }
    }
    agent-fallbacks = {
      about      = "Agent reviews failed and kept the rules' result"
      namespace  = "Fraud"
      metric     = "AgentFallbacks"
      above      = 5
      dimensions = {}
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "app" {
  for_each            = local.alarms
  alarm_name          = "fraud-${each.key}"
  alarm_description   = each.value.about
  namespace           = each.value.namespace
  metric_name         = each.value.metric
  dimensions          = each.value.dimensions
  statistic           = each.key == "unhealthy-servers" ? "Maximum" : "Sum"
  comparison_operator = "GreaterThanThreshold"
  threshold           = each.value.above
  period              = 300
  evaluation_periods  = 2
  treat_missing_data  = "notBreaching"
  alarm_actions       = [local.base.alerts_topic]
}
