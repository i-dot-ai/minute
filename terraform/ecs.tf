locals {
  backend_port  = 8080
  frontend_port = 8081

  LLM_MAX_CONCURRENCY = terraform.workspace == "prod" ? 8 : 4
  STT_MAX_CONCURRENCY = terraform.workspace == "prod" ? 4 : 2

  # Claude Sonnet 5.5 through the EU cross-region inference profile. iam.tf grants invoke on this profile
  # and on the foundation model in each EU region it routes to.
  bedrock_foundation_model_id  = "anthropic.claude-sonnet-5-5"
  bedrock_inference_profile_id = "eu.${local.bedrock_foundation_model_id}"

  shared_environment_variables = {
    "ENVIRONMENT" : terraform.workspace,
    "REPO" : "minute",
    "APP_URL" : aws_route53_record.type_a_record.fqdn,
    "AWS_ACCOUNT_ID" : data.aws_caller_identity.current.account_id,
    "POSTGRES_HOST" : module.rds.db_instance_address,
    "TRANSCRIPTION_SERVICES" : "[\"azure_stt_synchronous\"]"
    "LLM_MAX_CONCURRENCY" : local.LLM_MAX_CONCURRENCY
    "STT_MAX_CONCURRENCY" : local.STT_MAX_CONCURRENCY
    "TEMPORAL_ADDRESS" : "temporal.${local.name}-internal:7233"
    "TEMPORAL_NAMESPACE" : "default"
    # Switching to "gemini" sends meeting content to Google instead of AWS: check with IG first.
    "LLM_PROVIDER"              = "bedrock"
    "BEDROCK_PRIMARY_MODEL"     = local.bedrock_inference_profile_id
    "BEDROCK_LIGHTWEIGHT_MODEL" = local.bedrock_inference_profile_id
    "LINEAR_TEAM_ID"            = "9d22ea41-d2da-4fa9-be1e-f45ca9f6a170"
    "LINEAR_PROJECT_ID"         = "7310478b-768a-40ae-865d-325fb5444638"

    "LINEAR_LABEL_ID_ACCESS"         = "00dc78ba-3fad-4b0b-aa9f-0bf861c6a21e"
    "LINEAR_LABEL_ID_ISSUE"          = "d8caf6e7-64e5-47bd-ae8a-200193d4841a"
    "LINEAR_LABEL_ID_RECOMMENDATION" = "766656f5-5eec-43af-aba1-303b43ff5c6a"
    "LINEAR_LABEL_ID_GENERAL"        = "aedb6092-0a26-45af-b14b-fa356f52e14e"
  }

}

module "backend" {
  name = "${local.name}-backend"

  # checkov:skip=CKV_SECRET_4:Skip secret check as these have to be used within the Github Action
  # checkov:skip=CKV_TF_1: We're using semantic versions instead of commit hash
  #source                      = "../../i-dot-ai-core-terraform-modules//modules/ecs" # For testing local changes
  source                       = "git::https://github.com/i-dot-ai/i-dot-ai-core-terraform-modules.git//modules/infrastructure/ecs?ref=v11.0.0-ecs"
  image_tag                    = var.image_tag
  ecr_repository_uri           = "${data.aws_caller_identity.current.account_id}.dkr.ecr.${var.region}.amazonaws.com/minute-backend"
  vpc_id                       = data.terraform_remote_state.vpc.outputs.vpc_id
  private_subnets              = data.terraform_remote_state.vpc.outputs.private_subnets
  host                         = local.host_backend
  load_balancer_security_group = module.load_balancer.load_balancer_security_group_id
  aws_lb_arn                   = module.load_balancer.alb_arn
  ecs_cluster_id               = data.terraform_remote_state.platform.outputs.ecs_cluster_id
  ecs_cluster_name             = data.terraform_remote_state.platform.outputs.ecs_cluster_name
  task_additional_iam_policies = { "0" = aws_iam_policy.backend_policy.arn }
  certificate_arn              = data.terraform_remote_state.universal.outputs.certificate_arn
  target_group_name_override   = "minute-backend-${var.env}-tg"
  permissions_boundary_name    = "infra/i-dot-ai-${var.env}-minute-perms-boundary-app"

  https_listener_arn            = module.frontend.https_listener_arn
  service_discovery_service_arn = aws_service_discovery_service.service_discovery_service.arn
  create_networking             = false
  create_listener               = false

  additional_security_group_ingress = [
    {
      purpose          = "Frontend to backend container port"
      port             = local.backend_port
      additional_sg_id = module.frontend.ecs_sg_id
    }
  ]

  environment_variables = merge(local.shared_environment_variables, {
    "AUTH_API_URL" : data.aws_ssm_parameter.auth_api_invoke_url.value,
  })

  secrets = [
    for k, v in aws_ssm_parameter.env_secrets : {
      name      = regex("([^/]+$)", v.arn)[0], # Extract right-most string (param name) after the final slash
      valueFrom = v.arn
    } if contains(local.backend_secret_names, k)
  ]

  container_port = local.backend_port
  memory         = terraform.workspace == "prod" ? 8192 : 4096
  cpu            = terraform.workspace == "prod" ? 4096 : 2048

  http_healthcheck = false
  container_healthcheck = {
    command     = ["CMD-SHELL", "curl --fail http://localhost:8080/healthcheck"]
    interval    = 60
    retries     = 3
    startPeriod = 30
    timeout     = 5
  }
}

module "frontend" {
  # checkov:skip=CKV_SECRET_4:Skip secret check as these have to be used within the Github Action
  name = "${local.name}-frontend"
  # source = "../../i-dot-ai-core-terraform-modules//modules/infrastructure/ecs" # For testing local changes
  source                       = "git::https://github.com/i-dot-ai/i-dot-ai-core-terraform-modules.git//modules/infrastructure/ecs?ref=v11.0.0-ecs"
  image_tag                    = var.image_tag
  ecr_repository_uri           = "${data.aws_caller_identity.current.account_id}.dkr.ecr.${var.region}.amazonaws.com/minute-frontend"
  vpc_id                       = data.terraform_remote_state.vpc.outputs.vpc_id
  private_subnets              = data.terraform_remote_state.vpc.outputs.private_subnets
  host                         = local.host
  public_host                  = var.edge_networking_enabled ? local.public_host : null
  load_balancer_security_group = module.load_balancer.load_balancer_security_group_id
  aws_lb_arn                   = module.load_balancer.alb_arn
  ecs_cluster_id               = data.terraform_remote_state.platform.outputs.ecs_cluster_id
  ecs_cluster_name             = data.terraform_remote_state.platform.outputs.ecs_cluster_name
  create_listener              = true
  certificate_arn              = data.terraform_remote_state.universal.outputs.certificate_arn
  target_group_name_override   = "minute-frontend-${var.env}-tg"
  task_additional_iam_policies = {}
  permissions_boundary_name    = "infra/i-dot-ai-${var.env}-minute-perms-boundary-app"

  environment_variables = {
    "ENVIRONMENT" : terraform.workspace,
    "PORT" : local.frontend_port,
    "REPO" : "minute",
    "BACKEND_HOST" : "http://${aws_service_discovery_service.service_discovery_service.name}.${aws_service_discovery_private_dns_namespace.private_dns_namespace.name}:${local.backend_port}"
    "AUTH_API_URL" : data.aws_ssm_parameter.auth_api_invoke_url.value,
    "OIDC_CLIENT_ID" : aws_ssm_parameter.oidc_secrets["client_id"].value,
  }


  container_port = local.frontend_port
  memory         = terraform.workspace == "prod" ? 2048 : 1024
  cpu            = terraform.workspace == "prod" ? 1024 : 512

  health_check = {
    accepted_response   = 200
    path                = "/health"
    interval            = 60
    timeout             = 30
    healthy_threshold   = 2
    unhealthy_threshold = 5
    port                = local.frontend_port
  }

  authenticate_gds_internal_access = {
    enabled : true,
    client_id : aws_ssm_parameter.oidc_secrets["client_id"].value,
    client_secret : aws_ssm_parameter.oidc_secrets["client_secret"].value,
    api_version : "v2", # migrate to OIDC-standard /oauth2/* endpoints
  }

  user_session_timeout = 604800 # 7 days in seconds
}

module "worker" {
  name = "${local.name}-worker"

  # checkov:skip=CKV_SECRET_4:Skip secret check as these have to be used within the Github Action
  # checkov:skip=CKV_TF_1: We're using semantic versions instead of commit hash
  source                       = "git::https://github.com/i-dot-ai/i-dot-ai-core-terraform-modules.git//modules/infrastructure/ecs?ref=v11.0.0-ecs"
  desired_app_count            = terraform.workspace == "prod" ? 2 : 1
  autoscaling_minimum_target   = terraform.workspace == "prod" ? 2 : 1
  autoscaling_maximum_target   = terraform.workspace == "prod" ? 4 : 2
  image_tag                    = var.image_tag
  ecr_repository_uri           = "${data.aws_caller_identity.current.account_id}.dkr.ecr.${var.region}.amazonaws.com/minute-worker"
  vpc_id                       = data.terraform_remote_state.vpc.outputs.vpc_id
  private_subnets              = data.terraform_remote_state.vpc.outputs.private_subnets
  load_balancer_security_group = module.load_balancer.load_balancer_security_group_id
  aws_lb_arn                   = module.load_balancer.alb_arn
  ecs_cluster_id               = data.terraform_remote_state.platform.outputs.ecs_cluster_id
  ecs_cluster_name             = data.terraform_remote_state.platform.outputs.ecs_cluster_name
  task_additional_iam_policies = { "0" = aws_iam_policy.worker_policy.arn }
  certificate_arn              = data.terraform_remote_state.universal.outputs.certificate_arn
  target_group_name_override   = "minute-worker-${var.env}-tg"
  permissions_boundary_name    = "infra/i-dot-ai-${var.env}-minute-perms-boundary-app"

  create_networking = false
  create_listener   = false

  environment_variables = merge(local.shared_environment_variables, {
    "AUTH_API_URL" : "unused", # Worker settings need refactoring so we can remove this
  })

  secrets = [
    for k, v in aws_ssm_parameter.env_secrets : {
      name      = regex("([^/]+$)", v.arn)[0], # Extract right-most string (param name) after the final slash
      valueFrom = v.arn
    } if contains(local.worker_secret_names, k)
  ]

  memory            = terraform.workspace == "prod" ? 8192 : 4096
  cpu               = terraform.workspace == "prod" ? 4096 : 2048
  ephemeral_storage = 40

  http_healthcheck = false
  # Readiness/liveness probe for the parent Temporal worker (comprised of sub-workers). Temporal's
  # worker loss mechanism manages retries/workload sharing on worker loss, but doesn't manage ECS
  # worker instance restarts for unhealthy tasks. Healthcheck reports ready when all sub-workers
  # are ready.
  container_healthcheck = {
    command     = ["CMD-SHELL", "curl --fail http://localhost:8087/health || exit 1"]
    interval    = 15
    retries     = 3
    startPeriod = 300
    timeout     = 5
  }
}

resource "aws_service_discovery_private_dns_namespace" "private_dns_namespace" {
  name        = "${local.name}-internal"
  description = "${local.name} private dns namespace"
  vpc         = data.terraform_remote_state.vpc.outputs.vpc_id
}

resource "aws_service_discovery_service" "service_discovery_service" {
  name = "${local.name}-backend"

  dns_config {
    namespace_id = aws_service_discovery_private_dns_namespace.private_dns_namespace.id

    dns_records {
      ttl  = 10
      type = "A"
    }

    routing_policy = "MULTIVALUE"
  }

  health_check_custom_config {
    failure_threshold = 1
  }
}

module "sns_topic" {
  # checkov:skip=CKV_TF_1: We're using semantic versions instead of commit hash
  source        = "git::https://github.com/i-dot-ai/i-dot-ai-core-terraform-modules.git//modules/observability/cloudwatch-slack-integration?ref=v2.2.1-cloudwatch-slack-integration"
  name          = local.name
  slack_webhook = data.aws_secretsmanager_secret_version.platform_slack_webhook.secret_string

  permissions_boundary_name = "infra/i-dot-ai-${var.env}-minute-perms-boundary-app"
}
module "backend-ecs-alarm" {
  # checkov:skip=CKV_TF_1: We're using semantic versions instead of commit hash
  source           = "git::https://github.com/i-dot-ai/i-dot-ai-core-terraform-modules.git//modules/observability/ecs-alarms?ref=v1.0.1-ecs-alarms"
  name             = "${local.name}-backend"
  ecs_service_name = module.backend.ecs_service_name
  ecs_cluster_name = data.terraform_remote_state.platform.outputs.ecs_cluster_name
  sns_topic_arn    = [module.sns_topic.sns_topic_arn]
}

module "frontend-ecs-alarm" {
  # checkov:skip=CKV_TF_1: We're using semantic versions instead of commit hash
  source           = "git::https://github.com/i-dot-ai/i-dot-ai-core-terraform-modules.git//modules/observability/ecs-alarms?ref=v1.0.1-ecs-alarms"
  name             = "${local.name}-frontend"
  ecs_service_name = module.frontend.ecs_service_name
  ecs_cluster_name = data.terraform_remote_state.platform.outputs.ecs_cluster_name
  sns_topic_arn    = [module.sns_topic.sns_topic_arn]
}

module "backend-alb-alarm" {
  # checkov:skip=CKV_TF_1: We're using semantic versions instead of commit hash
  source        = "git::https://github.com/i-dot-ai/i-dot-ai-core-terraform-modules.git//modules/observability/alb-alarms?ref=v1.1.0-alb-alarms"
  name          = "${local.name}-backend"
  alb_arn       = module.load_balancer.alb_arn
  target_group  = module.backend.aws_lb_target_group_name
  sns_topic_arn = [module.sns_topic.sns_topic_arn]
}

module "frontend-alb-alarm" {
  # checkov:skip=CKV_TF_1: We're using semantic versions instead of commit hash
  source        = "git::https://github.com/i-dot-ai/i-dot-ai-core-terraform-modules.git//modules/observability/alb-alarms?ref=v1.1.0-alb-alarms"
  name          = "${local.name}-frontend"
  alb_arn       = module.load_balancer.alb_arn
  target_group  = module.frontend.aws_lb_target_group_name
  sns_topic_arn = [module.sns_topic.sns_topic_arn]
}
