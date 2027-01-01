# public: only the NAT gateway. private: load balancer and servers. isolated: database and cache,
# with no way to the internet. The NAT gateway itself is in infra/runtime, because it costs money.

resource "aws_vpc" "main" {
  cidr_block           = "10.20.0.0/16"
  enable_dns_hostnames = true
  tags                 = { Name = "fraud" }
}

locals {
  # API Gateway's private link does not work in every zone. use1-az3 is one it lacks.
  zones = ["use1-az1", "use1-az2"]
  subnets = {
    for pair in setproduct(["public", "private", "isolated"], [0, 1]) :
    "${pair[0]}-${pair[1]}" => {
      zone = local.zones[pair[1]]
      cidr = cidrsubnet(aws_vpc.main.cidr_block, 8,
      index(["public", "private", "isolated"], pair[0]) * 10 + pair[1])
    }
  }
  subnet_ids = {
    for kind in ["public", "private", "isolated"] :
    kind => [for i in [0, 1] : aws_subnet.main["${kind}-${i}"].id]
  }
}

resource "aws_subnet" "main" {
  for_each             = local.subnets
  vpc_id               = aws_vpc.main.id
  availability_zone_id = each.value.zone
  cidr_block           = each.value.cidr
  tags                 = { Name = "fraud-${each.key}" }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
}

resource "aws_route_table" "main" {
  for_each = toset(["public", "private", "isolated"])
  vpc_id   = aws_vpc.main.id
  tags     = { Name = "fraud-${each.key}" }
}

resource "aws_route" "public" {
  route_table_id         = aws_route_table.main["public"].id
  destination_cidr_block = "0.0.0.0/0"
  gateway_id             = aws_internet_gateway.main.id
}

resource "aws_route_table_association" "main" {
  for_each       = aws_subnet.main
  subnet_id      = each.value.id
  route_table_id = aws_route_table.main[split("-", each.key)[0]].id
}

# Free, and keeps the large image downloads off the NAT gateway.
resource "aws_vpc_endpoint" "s3" {
  vpc_id          = aws_vpc.main.id
  service_name    = "com.amazonaws.${local.region}.s3"
  route_table_ids = [aws_route_table.main["private"].id]
}

# The default group would let its members talk to each other. Nothing uses it.
resource "aws_default_security_group" "none" {
  vpc_id = aws_vpc.main.id
}

resource "aws_security_group" "main" {
  for_each = {
    link   = "API Gateway private link"
    lb     = "Load balancer"
    api    = "API servers"
    worker = "Workers"
    setup  = "Setup task, runs once per wake or deploy"
    db     = "PostgreSQL"
    cache  = "Valkey"
  }
  name        = "fraud-${each.key}"
  description = each.value
  vpc_id      = aws_vpc.main.id
}

locals {
  # Who may talk to whom. Everything not listed is refused.
  allowed = {
    link-lb      = { from = "link", to = "lb", port = 443 }
    lb-api       = { from = "lb", to = "api", port = 8000 }
    api-db       = { from = "api", to = "db", port = 5432 }
    worker-db    = { from = "worker", to = "db", port = 5432 }
    setup-db     = { from = "setup", to = "db", port = 5432 }
    api-cache    = { from = "api", to = "cache", port = 6379 }
    worker-cache = { from = "worker", to = "cache", port = 6379 }
  }
}

resource "aws_vpc_security_group_egress_rule" "allowed" {
  for_each                     = local.allowed
  security_group_id            = aws_security_group.main[each.value.from].id
  referenced_security_group_id = aws_security_group.main[each.value.to].id
  ip_protocol                  = "tcp"
  from_port                    = each.value.port
  to_port                      = each.value.port
}

resource "aws_vpc_security_group_ingress_rule" "allowed" {
  for_each                     = local.allowed
  security_group_id            = aws_security_group.main[each.value.to].id
  referenced_security_group_id = aws_security_group.main[each.value.from].id
  ip_protocol                  = "tcp"
  from_port                    = each.value.port
  to_port                      = each.value.port
}

# Out to AWS services (Cognito, Bedrock, images, logs), through the NAT gateway.
resource "aws_vpc_security_group_egress_rule" "aws_services" {
  for_each          = toset(["api", "worker", "setup"])
  security_group_id = aws_security_group.main[each.key].id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_db_subnet_group" "main" {
  name       = "fraud"
  subnet_ids = local.subnet_ids["isolated"]
}

resource "aws_elasticache_subnet_group" "main" {
  name       = "fraud"
  subnet_ids = local.subnet_ids["isolated"]
}

resource "aws_apigatewayv2_api" "api" {
  name          = "fraud"
  protocol_type = "HTTP"
}

# The route to the servers is in infra/runtime. Without it, this address answers "not found",
# which the web page shows as "The demo is asleep".
resource "aws_apigatewayv2_stage" "api" {
  api_id      = aws_apigatewayv2_api.api.id
  name        = "$default"
  auto_deploy = true
  default_route_settings {
    throttling_rate_limit  = 50
    throttling_burst_limit = 100
  }
}

resource "aws_apigatewayv2_vpc_link" "api" {
  name               = "fraud"
  subnet_ids         = local.subnet_ids["private"]
  security_group_ids = [aws_security_group.main["link"].id]
}
