# Registry of models: item version#<artefact_sha256> or alias#<name> per model_id. The files in S3 stay the record.
resource "aws_dynamodb_table" "registry" {
  name         = "rl-ds-registry"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "model_id"
  # The interfaces name the values of the sort key, not the attribute.
  range_key = "item_id"

  attribute {
    name = "model_id"
    type = "S"
  }
  attribute {
    name = "item_id"
    type = "S"
  }
}

# Leases, for example bedrock-queue. No TTL: the clock of TTL runs late, so the code compares expires_at itself.
resource "aws_dynamodb_table" "locks" {
  name         = "rl-ds-locks"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "lock_id"

  attribute {
    name = "lock_id"
    type = "S"
  }
}

# Calls to the model, counted per brief before they are sent.
resource "aws_dynamodb_table" "budget" {
  name         = "rl-ds-budget"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "budget_id"

  attribute {
    name = "budget_id"
    type = "S"
  }
}

resource "aws_ssm_parameter" "rpm_cap" {
  name        = "/rl/ds/bedrock/rpm_cap"
  description = "Calls per minute that the queue may send to the model"
  type        = "String"
  value       = "8"
}
