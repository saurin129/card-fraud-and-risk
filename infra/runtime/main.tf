# Everything that charges by the hour. "Wake" creates it and "Sleep" deletes it, after saving the
# database as a snapshot.

terraform {
  required_version = ">= 1.15"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 6.75" }
  }
  backend "s3" {
    key          = "runtime/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = "us-east-1"
  default_tags {
    tags = { app = "fraud" }
  }
}

variable "snapshot" {
  description = "Database snapshot to start from. Empty starts a new database."
  type        = string
  default     = ""
}

variable "agents" {
  description = "bedrock uses Claude and costs money. stand-in is a free script without AI."
  type        = string
  default     = "stand-in"
  validation {
    condition     = contains(["off", "stand-in", "bedrock"], var.agents)
    error_message = "Use off, stand-in or bedrock."
  }
}

variable "demo_show_risk" {
  description = "Whether cardholders also see the bank's risk score, for the demo"
  type        = bool
  default     = true
}

data "aws_ssm_parameter" "inputs" {
  name = "/fraud/inputs"
}

locals {
  base   = jsondecode(nonsensitive(data.aws_ssm_parameter.inputs.value))
  groups = local.base.security_groups
}

resource "aws_eip" "nat" {
  domain = "vpc"
}

resource "aws_nat_gateway" "main" {
  allocation_id = aws_eip.nat.id
  subnet_id     = local.base.public_subnet
}

resource "aws_route" "out" {
  route_table_id         = local.base.private_routes
  destination_cidr_block = "0.0.0.0/0"
  nat_gateway_id         = aws_nat_gateway.main.id
}
