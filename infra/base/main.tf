# Everything that stays while the demo sleeps. Nothing here charges by the hour.

terraform {
  required_version = ">= 1.15"
  required_providers {
    aws    = { source = "hashicorp/aws", version = "~> 6.75" }
    random = { source = "hashicorp/random", version = "~> 3.9" }
  }
  backend "s3" {
    # The bucket name holds the account ID, so it is given at "terraform init".
    key          = "base/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = "us-east-1" # CloudFront needs its certificate here
  default_tags {
    tags = { app = "fraud" }
  }
}

variable "domain" {
  description = "The address of the demo, such as example.com"
  type        = string
}

variable "alert_email" {
  description = "Gets budget warnings and alarms"
  type        = string
}

variable "github_repository" {
  description = "How GitHub names the repository when it signs in: OWNER@OWNER-ID/REPO@REPO-ID"
  type        = string
  validation {
    condition     = can(regex("^[^@/*]+@[0-9]+/[^@/*]+@[0-9]+$", var.github_repository))
    error_message = "Use OWNER@OWNER-ID/REPO@REPO-ID. docs/aws-setup.md shows how to get it."
  }
}

variable "agent_model" {
  description = "The Claude model on Bedrock. The workers may call only this one."
  type        = string
  default     = "us.anthropic.claude-sonnet-4-6"
  validation {
    condition     = startswith(var.agent_model, "us.anthropic.claude-")
    error_message = "Use one of the models in README.md."
  }
}

data "aws_caller_identity" "me" {}

locals {
  account = data.aws_caller_identity.me.account_id
  region  = "us-east-1"
}
