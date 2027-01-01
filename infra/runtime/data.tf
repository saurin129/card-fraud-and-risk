data "aws_ssm_parameter" "db_password" {
  name = "/fraud/setup/db-owner-password"
}

data "aws_ssm_parameter" "cache_token" {
  name = "/fraud/app/cache-token"
}

resource "aws_db_instance" "main" {
  identifier             = "fraud"
  engine                 = "postgres"
  engine_version         = "18"
  instance_class         = "db.t4g.micro"
  allocated_storage      = 20
  storage_type           = "gp3"
  storage_encrypted      = true
  db_name                = var.snapshot == "" ? "fraud_app" : null
  username               = "fraud_owner"
  password               = data.aws_ssm_parameter.db_password.value
  db_subnet_group_name   = "fraud"
  vpc_security_group_ids = [local.groups.db]
  snapshot_identifier    = var.snapshot == "" ? null : var.snapshot
  apply_immediately      = true
  # infra/sleep.sh takes and checks the snapshot before it deletes anything.
  backup_retention_period = 0
  skip_final_snapshot     = true

  lifecycle {
    # Running Wake again while awake must not replace the database with an older one.
    ignore_changes = [snapshot_identifier, db_name]
  }
}

resource "aws_elasticache_replication_group" "main" {
  replication_group_id       = "fraud"
  description                = "Sessions and rate limits. Nothing here needs saving."
  engine                     = "valkey"
  engine_version             = "8.1"
  node_type                  = "cache.t4g.micro"
  num_cache_clusters         = 1
  subnet_group_name          = "fraud"
  security_group_ids         = [local.groups.cache]
  at_rest_encryption_enabled = true
  transit_encryption_enabled = true
  auth_token                 = data.aws_ssm_parameter.cache_token.value
  apply_immediately          = true
}
