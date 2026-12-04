locals {
  # Add secrets to this list as required to make them available within the container.
  # Values must not be hardcoded here - they must either be references or updated in SSM Parameter Store.
  env_secrets = [
    {
      name  = "DATA_S3_BUCKET"
      value = module.app_bucket.id
    },
    {
      name  = "AZURE_OPENAI_ENDPOINT"
      value = "placeholder" # Update value in SSM - Do not hardcode
    },
    {
      name  = "AZURE_OPENAI_API_KEY"
      value = "placeholder" # Update value in SSM - Do not hardcode
    },
    {
      name  = "AZURE_SPEECH_KEY"
      value = "placeholder" # Update value in SSM - Do not hardcode
    },
    {
      name  = "AZURE_SPEECH_REGION"
      value = "placeholder" # Update value in SSM - Do not hardcode
    },
    {
      name  = "SIBRWDX_URL"
      value = "placeholder" # Update value in SSM - Do not hardcode
    },
    {
      name  = "POSTGRES_PORT"
      value = 5432
    },
    {
      name  = "POSTGRES_DB"
      value = "minute_db"
    },
    {
      name  = "POSTGRES_USER"
      value = "postgres"
    },
    {
      name  = "POSTGRES_PASSWORD"
      value = module.rds.rds_instance_db_password
    },
    {
      name  = "SENTRY_DSN"
      value = "placeholder" # Update value in SSM - Do not hardcode
    },
    {
      name  = "AZURE_DEPLOYMENT"
      value = "placeholder" # Update value in SSM - Do not hardcode
    },
    {
      name  = "GOOGLE_APPLICATION_CREDENTIALS_BASE64"
      value = "placeholder" # Update value in SSM - Do not hardcode
    },
    {
      name  = "GOOGLE_CLOUD_PROJECT"
      value = "placeholder" # Update value in SSM - Do not hardcode
    },
    {
      name  = "GOOGLE_CLOUD_LOCATION"
      value = "placeholder" # Update value in SSM - Do not hardcode
    },
    {
      name  = "POSTHOG_API_KEY"
      value = "placeholder" # Update value in SSM - Do not hardcode
    },
    {
      name  = "LINEAR_API_KEY"
      value = "placeholder" # Update value in SSM - Do not hardcode
    }
  ]

  # Secrets that should only be created in prod (not present in dev/preprod).
  prod_only_env_secrets = terraform.workspace == "prod" ? [
    {
      name  = "AZURE_SPEECH_FALLBACK_1_KEY"
      value = "placeholder" # Update value in SSM - Do not hardcode
    },
    {
      name  = "AZURE_SPEECH_FALLBACK_1_REGION"
      value = "placeholder" # Update value in SSM - Do not hardcode
    },
    {
      name  = "AZURE_SPEECH_FALLBACK_2_KEY"
      value = "placeholder" # Update value in SSM - Do not hardcode
    },
    {
      name  = "AZURE_SPEECH_FALLBACK_2_REGION"
      value = "placeholder" # Update value in SSM - Do not hardcode
    },
  ] : []

  all_env_secrets = concat(local.env_secrets, local.prod_only_env_secrets)

  # Per-service secret allow-lists: which of the secrets above each service is injected with, and
  # (via terraform/iam.tf) granted SSM read on.
  backend_secret_names = toset([
    "DATA_S3_BUCKET",
    "POSTGRES_PORT",
    "POSTGRES_DB",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "SENTRY_DSN",
    "POSTHOG_API_KEY",
    "LINEAR_API_KEY",
  ])

  worker_secret_names = toset([
    "DATA_S3_BUCKET",
    "POSTGRES_PORT",
    "POSTGRES_DB",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "SENTRY_DSN",
    "POSTHOG_API_KEY",
    "AZURE_OPENAI_ENDPOINT",
    "AZURE_OPENAI_API_KEY",
    "AZURE_DEPLOYMENT",
    "AZURE_SPEECH_KEY",
    "AZURE_SPEECH_REGION",
    "AZURE_SPEECH_FALLBACK_1_KEY",
    "AZURE_SPEECH_FALLBACK_1_REGION",
    "AZURE_SPEECH_FALLBACK_2_KEY",
    "AZURE_SPEECH_FALLBACK_2_REGION",
    "GOOGLE_APPLICATION_CREDENTIALS_BASE64",
    "GOOGLE_CLOUD_PROJECT",
    "GOOGLE_CLOUD_LOCATION",
  ])
}

resource "aws_ssm_parameter" "env_secrets" {
  for_each = { for ev in local.all_env_secrets : ev.name => ev }

  type   = "SecureString"
  key_id = data.terraform_remote_state.platform.outputs.kms_key_arn

  name  = "/${local.name}/env_secrets/${each.value.name}"
  value = each.value.value

  lifecycle {
    ignore_changes = [
      value,
    ]
  }
}

locals {
  # These settings are used by the platform team to configure authentication into the application.
  oidc_secrets = [
    {
      name  = "client_id"
      value = "placeholder" # Update value in SSM - Do not hardcode
    },
    {
      name  = "client_secret"
      value = "placeholder" # Update value in SSM - Do not hardcode
    },
  ]
}

resource "aws_ssm_parameter" "oidc_secrets" {
  for_each = { for os in local.oidc_secrets : os.name => os }

  type   = "SecureString"
  key_id = data.terraform_remote_state.platform.outputs.kms_key_arn

  name  = "/${local.name}/oidc_secrets/${each.value.name}"
  value = each.value.value

  lifecycle {
    ignore_changes = [
      value,
    ]
  }
}
