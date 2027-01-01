resource "aws_cognito_user_pool" "main" {
  name                     = "fraud"
  auto_verified_attributes = ["email"]
  deletion_protection      = "ACTIVE"

  username_configuration {
    case_sensitive = false # cannot be changed later
  }

  # The same rule as the sign-up form.
  password_policy {
    minimum_length                   = 10
    require_lowercase                = false
    require_numbers                  = false
    require_symbols                  = false
    require_uppercase                = false
    temporary_password_validity_days = 1
  }

  account_recovery_setting {
    recovery_mechanism {
      name     = "verified_email"
      priority = 1
    }
  }

  verification_message_template {
    default_email_option = "CONFIRM_WITH_CODE"
    email_subject        = "Your code for the card fraud demo"
    email_message        = "Your code is {####}. This is a demonstration with made-up data."
  }

  lifecycle {
    prevent_destroy = true
  }
}

# Only our API can use this client: it needs both the secret and the API's IAM role.
resource "aws_cognito_user_pool_client" "api" {
  name                          = "api"
  user_pool_id                  = aws_cognito_user_pool.main.id
  generate_secret               = true
  explicit_auth_flows           = ["ALLOW_ADMIN_USER_PASSWORD_AUTH"]
  prevent_user_existence_errors = "ENABLED"
}
