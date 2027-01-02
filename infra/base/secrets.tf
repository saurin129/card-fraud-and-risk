# Made here, read by the servers when they start. Letters and digits only, so they fit in a URL.
# Parameter Store is free for these. Secrets Manager would charge for each one.

resource "random_password" "origin" {
  length  = 40
  special = false
}

resource "random_password" "db_owner" {
  length  = 40
  special = false
}

resource "random_password" "db_app" {
  length  = 40
  special = false
}

resource "random_password" "cache" {
  length  = 40
  special = false
}

resource "random_password" "demo" {
  for_each = toset(["maya.r", "devon.k", "priya.s", "luis.m", "hana.o", "analyst.demo"])
  length   = 14
  special  = false
}

locals {
  secrets = {
    # app: API and worker. api: API only. setup: the setup task only.
    "app/db-password"           = random_password.db_app.result
    "app/cache-token"           = random_password.cache.result
    "api/origin-secret"         = random_password.origin.result
    "api/cognito-client-secret" = aws_cognito_user_pool_client.api.client_secret
    "setup/db-owner-password"   = random_password.db_owner.result
    "setup/demo-passwords"      = jsonencode({ for name, p in random_password.demo : name => p.result })
  }
}

resource "aws_ssm_parameter" "secret" {
  for_each = toset([
    "app/db-password", "app/cache-token", "api/origin-secret", "api/cognito-client-secret",
    "setup/db-owner-password", "setup/demo-passwords",
  ])
  name  = "/fraud/${each.key}"
  type  = "SecureString"
  value = local.secrets[each.key]
}

# What infra/runtime and the GitHub workflows need to know. No secrets.
resource "aws_ssm_parameter" "inputs" {
  name = "/fraud/inputs"
  type = "String"
  value = jsonencode({
    domain            = var.domain
    agent_model       = var.agent_model
    certificate_arn   = aws_acm_certificate_validation.main.certificate_arn
    public_subnet     = local.subnet_ids["public"][0]
    private_subnets   = local.subnet_ids["private"]
    private_routes    = aws_route_table.main["private"].id
    vpc_id            = aws_vpc.main.id
    security_groups   = { for name, group in aws_security_group.main : name => group.id }
    api_id            = aws_apigatewayv2_api.api.id
    vpc_link_id       = aws_apigatewayv2_vpc_link.api.id
    image             = "${aws_ecr_repository.app.repository_url}:live"
    cognito_pool_id   = aws_cognito_user_pool.main.id
    cognito_client_id = aws_cognito_user_pool_client.api.id
    alerts_topic      = aws_sns_topic.alerts.arn
    pages_bucket      = aws_s3_bucket.pages.id
    distribution_id   = aws_cloudfront_distribution.site.id
    setup_role        = aws_iam_role.app["setup"].arn
    setup_start_role  = aws_iam_role.setup_start.arn
  })
}
