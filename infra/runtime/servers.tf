resource "aws_lb" "api" {
  name                       = "fraud"
  internal                   = true
  load_balancer_type         = "application"
  subnets                    = local.base.private_subnets
  security_groups            = [local.groups.lb]
  drop_invalid_header_fields = true
}

resource "aws_lb_target_group" "api" {
  name                 = "fraud"
  port                 = 8000
  protocol             = "HTTPS" # each server makes its own certificate when it starts
  vpc_id               = local.base.vpc_id
  deregistration_delay = 30
  health_check {
    path              = "/healthz"
    protocol          = "HTTPS"
    interval          = 10
    healthy_threshold = 2
  }
}

resource "aws_lb_listener" "api" {
  load_balancer_arn = aws_lb.api.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = local.base.certificate_arn
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.api.arn
  }
}

resource "aws_apigatewayv2_integration" "api" {
  api_id             = local.base.api_id
  integration_type   = "HTTP_PROXY"
  integration_method = "ANY"
  integration_uri    = aws_lb_listener.api.arn
  connection_type    = "VPC_LINK"
  connection_id      = local.base.vpc_link_id
  tls_config {
    server_name_to_verify = local.base.domain
  }
}

resource "aws_apigatewayv2_route" "api" {
  api_id    = local.base.api_id
  route_key = "ANY /api/{path+}"
  target    = "integrations/${aws_apigatewayv2_integration.api.id}"
}

locals {
  # Inside the image. Checks that the database really is Amazon's.
  db_options = "sslmode=verify-full&sslrootcert=/app/fraud_app/db/rds-us-east-1.crt"
  db_address = "${aws_db_instance.main.endpoint}/fraud_app?${local.db_options}"
  cache_host = aws_elasticache_replication_group.main.primary_endpoint_address

  servers = {
    api = {
      min = 2
      max = 4
      command = join(" ", [
        "uvicorn fraud_app.api.main:app --host 0.0.0.0 --port 8000 --no-access-log",
        "--ssl-certfile /run/tls/cert.pem --ssl-keyfile /run/tls/key.pem",
      ])
      settings = {
        ALLOWED_ORIGINS   = "https://${local.base.domain}"
        SIGN_IN           = "cognito"
        COGNITO_POOL_ID   = local.base.cognito_pool_id
        COGNITO_CLIENT_ID = local.base.cognito_client_id
        DEMO_SHOW_RISK    = tostring(var.demo_show_risk)
        AGENTS            = var.agents
        AWS_REGION        = "us-east-1"
      }
      secrets = {
        ORIGIN_SECRET         = "/fraud/api/origin-secret"
        COGNITO_CLIENT_SECRET = "/fraud/api/cognito-client-secret"
      }
    }
    worker = {
      min     = 1
      max     = 2
      command = "python -m fraud_app.worker"
      settings = {
        AGENTS            = var.agents
        AGENT_MODEL       = local.base.agent_model
        METRICS_NAMESPACE = "Fraud"
        AWS_REGION        = "us-east-1"
      }
      secrets = {}
    }
  }
}

resource "aws_launch_template" "app" {
  for_each               = local.servers
  name                   = "fraud-${each.key}"
  image_id               = "resolve:ssm:/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64"
  instance_type          = "t4g.small"
  vpc_security_group_ids = [local.groups[each.key]]
  update_default_version = true
  user_data = base64encode(templatefile("${path.module}/start.sh", {
    name       = each.key
    image      = local.base.image
    command    = each.value.command
    settings   = each.value.settings
    secrets    = each.value.secrets
    db_address = local.db_address
    cache_host = local.cache_host
  }))

  iam_instance_profile {
    name = "fraud-${each.key}"
  }
  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 2 # one more hop for the container
  }
  credit_specification {
    cpu_credits = "standard" # never charges extra for bursts
  }
  block_device_mappings {
    device_name = "/dev/xvda"
    ebs {
      volume_size = 10
      volume_type = "gp3"
      encrypted   = true
    }
  }
  tag_specifications {
    resource_type = "instance"
    tags          = { Name = "fraud-${each.key}", app = "fraud" }
  }
}

resource "aws_autoscaling_group" "app" {
  for_each                  = local.servers
  name                      = "fraud-${each.key}"
  min_size                  = each.value.min
  max_size                  = each.value.max
  vpc_zone_identifier       = local.base.private_subnets
  target_group_arns         = each.key == "api" ? [aws_lb_target_group.api.arn] : []
  health_check_type         = each.key == "api" ? "ELB" : "EC2"
  health_check_grace_period = 300
  wait_for_capacity_timeout = "15m"

  launch_template {
    id      = aws_launch_template.app[each.key].id
    version = aws_launch_template.app[each.key].latest_version
  }

  # A changed template replaces the servers one by one, starting the new one first.
  instance_refresh {
    strategy = "Rolling"
    preferences {
      min_healthy_percentage = 100
      max_healthy_percentage = 200
    }
  }

  depends_on = [aws_route.out, aws_lb_listener.api]
}

resource "aws_autoscaling_policy" "api" {
  name                   = "cpu"
  autoscaling_group_name = aws_autoscaling_group.app["api"].name
  policy_type            = "TargetTrackingScaling"
  target_tracking_configuration {
    target_value = 50
    predefined_metric_specification {
      predefined_metric_type = "ASGAverageCPUUtilization"
    }
  }
}

resource "aws_autoscaling_policy" "worker" {
  name                   = "waiting-reviews"
  autoscaling_group_name = aws_autoscaling_group.app["worker"].name
  policy_type            = "TargetTrackingScaling"
  target_tracking_configuration {
    target_value = 10
    customized_metric_specification {
      namespace   = "Fraud"
      metric_name = "WaitingReviews"
      statistic   = "Average"
    }
  }
}

# Creates the tables, the mock people and their sign-ins. The only thing that gets the database
# owner's password. Wake and deploy run it once, with infra/setup.sh.
resource "aws_ecs_task_definition" "setup" {
  family                   = "fraud-setup"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 512
  memory                   = 1024
  task_role_arn            = local.base.setup_role
  execution_role_arn       = local.base.setup_start_role
  runtime_platform {
    cpu_architecture        = "ARM64"
    operating_system_family = "LINUX"
  }
  container_definitions = jsonencode([{
    name      = "setup"
    image     = local.base.image
    essential = true
    command = ["sh", "-c", join("\n", [
      "export OWNER_DATABASE_URL=\"postgresql://fraud_owner:$OWNER_PASSWORD@$DB_ADDRESS\"",
      "export DATABASE_URL=\"postgresql://fraud_app:$APP_PASSWORD@$DB_ADDRESS\"",
      "python -m fraud_app.db.migrate && python -m fraud_app.seed",
    ])]
    environment = [
      { name = "AWS_REGION", value = "us-east-1" },
      { name = "COGNITO_POOL_ID", value = local.base.cognito_pool_id },
      { name = "DB_ADDRESS", value = local.db_address },
    ]
    secrets = [
      { name = "APP_PASSWORD", valueFrom = "/fraud/app/db-password" },
      { name = "DEMO_PASSWORDS", valueFrom = "/fraud/setup/demo-passwords" },
      { name = "OWNER_PASSWORD", valueFrom = "/fraud/setup/db-owner-password" },
    ]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = "/fraud/setup"
        awslogs-region        = "us-east-1"
        awslogs-stream-prefix = "setup"
      }
    }
  }])
}
