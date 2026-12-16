data "aws_ami" "gpu" {
  owners      = ["amazon"]
  most_recent = true
  filter {
    name   = "name"
    values = ["al2023-ami-ecs-gpu-hvm-*-x86_64-ebs"]
  }
  filter {
    name   = "state"
    values = ["available"]
  }
}

data "aws_subnet" "private" {
  for_each = toset(data.terraform_remote_state.vpc.outputs.private_subnets)
  id       = each.value
}

data "aws_ec2_instance_type_offerings" "gpu" {
  location_type = "availability-zone"
  filter {
    name   = "instance-type"
    values = [var.gpu_instance_type]
  }
}

locals {
  gpu_subnets = [for id, subnet in data.aws_subnet.private : id
    if contains(data.aws_ec2_instance_type_offerings.gpu.locations, subnet.availability_zone)
  ]
}
# The shared module has no stop-before-start setting. A dedicated cluster also
# keeps this service's capacity-provider association out of shared platform state.
resource "aws_ecs_cluster" "gpu" {
  name = local.cohere_name
}

resource "aws_security_group" "host" {
  name   = "${local.cohere_name}-host"
  vpc_id = data.terraform_remote_state.vpc.outputs.vpc_id
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_launch_template" "gpu" {
  name_prefix   = "${local.cohere_name}-"
  image_id      = data.aws_ami.gpu.id
  instance_type = var.gpu_instance_type
  iam_instance_profile {
    name = "ecsInstanceRole"
  }
  vpc_security_group_ids = [aws_security_group.host.id]
  user_data = base64encode(<<-EOF
    #!/bin/bash
    echo ECS_CLUSTER=${aws_ecs_cluster.gpu.name} >> /etc/ecs/ecs.config
    echo ECS_ENABLE_GPU_SUPPORT=true >> /etc/ecs/ecs.config
    echo ECS_AWSVPC_BLOCK_IMDS=true >> /etc/ecs/ecs.config
  EOF
  )
  metadata_options {
    http_tokens = "required"
  }
  block_device_mappings {
    device_name = "/dev/xvda"
    ebs {
      volume_type = "gp3"
      volume_size = 128
      encrypted   = true
    }
  }
  tag_specifications {
    resource_type = "instance"
    tags          = { Name = local.cohere_name }
  }
}

resource "aws_autoscaling_group" "gpu" {
  name                = local.cohere_name
  min_size            = 1
  max_size            = 1
  vpc_zone_identifier = local.gpu_subnets
  launch_template {
    id      = aws_launch_template.gpu.id
    version = aws_launch_template.gpu.latest_version
  }
  tag {
    key                 = "AmazonECSManaged"
    value               = "true"
    propagate_at_launch = true
  }
  lifecycle {
    ignore_changes = [desired_capacity]
    precondition {
      condition     = length(local.gpu_subnets) > 0
      error_message = "No private subnet is in an AZ offering the configured GPU instance type."
    }
  }
}

resource "aws_ecs_capacity_provider" "gpu" {
  name = local.cohere_name
  auto_scaling_group_provider {
    auto_scaling_group_arn = aws_autoscaling_group.gpu.arn
    managed_draining       = "ENABLED"
    managed_scaling {
      status                    = "ENABLED"
      target_capacity           = 100
      minimum_scaling_step_size = 1
      maximum_scaling_step_size = 1
    }
  }
}

resource "aws_ecs_cluster_capacity_providers" "gpu" {
  cluster_name       = aws_ecs_cluster.gpu.name
  capacity_providers = [aws_ecs_capacity_provider.gpu.name]
}

resource "aws_cloudwatch_log_group" "cohere" {
  name              = "${local.cohere_name}-logs"
  retention_in_days = 90
}

data "aws_iam_policy_document" "task_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "execution" {
  name                 = "${local.cohere_name}-execution"
  assume_role_policy   = data.aws_iam_policy_document.task_trust.json
  permissions_boundary = local.cohere_boundary
}

resource "aws_iam_role_policy_attachment" "execution" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

# ECS resolves container secrets at task start using the execution role.
data "aws_iam_policy_document" "execution_secrets" {
  statement {
    actions   = ["ssm:GetParameter", "ssm:GetParameters"]
    resources = values(local.cohere_secrets)
  }
  statement {
    actions   = ["kms:Decrypt"]
    resources = [data.terraform_remote_state.platform.outputs.kms_key_arn]
  }
}

resource "aws_iam_role_policy" "execution_secrets" {
  role   = aws_iam_role.execution.id
  policy = data.aws_iam_policy_document.execution_secrets.json
}

resource "aws_iam_role" "task" {
  name                 = "${local.cohere_name}-task"
  assume_role_policy   = data.aws_iam_policy_document.task_trust.json
  permissions_boundary = local.cohere_boundary
}

variable "gpu_instance_type" {
  type    = string
  default = "g5.xlarge"
}

locals {
  cohere_name     = "${local.name}-cohere"
  cohere_boundary = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:policy/infra/i-dot-ai-${var.env}-minute-perms-boundary-app"
  # Provision this read-only model download credential before deploying. Keep its value out of state.
  cohere_secrets = merge({
    HF_TOKEN = "arn:aws:ssm:${var.region}:${data.aws_caller_identity.current.account_id}:parameter/${local.name}/env_secrets/HF_TOKEN"
    }, {
    for k, v in aws_ssm_parameter.env_secrets : k => v.arn
    if contains(["DATA_S3_BUCKET", "POSTGRES_PORT", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD"], k)
  })
}

resource "aws_iam_role_policy" "read_audio" {
  role = aws_iam_role.task.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = ["${module.app_bucket.arn}/app_data/*", "${module.app_bucket.arn}/restricted/*"]
      },
      {
        Effect   = "Allow"
        Action   = ["kms:Decrypt"]
        Resource = [data.terraform_remote_state.platform.outputs.kms_key_arn]
      }
    ]
  })
}

resource "aws_ecs_task_definition" "cohere" {
  family                   = local.cohere_name
  requires_compatibilities = ["EC2"]
  network_mode             = "awsvpc"
  cpu                      = "3072"
  memory                   = "12288"
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn
  container_definitions = jsonencode([{
    name                 = "cohere"
    image                = "${data.aws_caller_identity.current.account_id}.dkr.ecr.${var.region}.amazonaws.com/minute-worker:${var.image_tag}-cohere"
    essential            = true
    resourceRequirements = [{ type = "GPU", value = "1" }]
    stopTimeout          = 120
    environment = [for name, value in merge(local.shared_environment_variables, {
      AUTH_API_URL       = "unused"
      AWS_REGION         = var.region
      AWS_DEFAULT_REGION = var.region
    }) : { name = name, value = tostring(value) }]
    secrets = [for name, arn in local.cohere_secrets : { name = name, valueFrom = arn }]
    healthCheck = {
      command     = ["CMD-SHELL", "curl --fail http://localhost:8087/health || exit 1"]
      interval    = 60
      retries     = 10
      startPeriod = 300
      timeout     = 5
    }
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.cohere.name
        awslogs-region        = var.region
        awslogs-stream-prefix = "cohere"
      }
    }
  }])
}

resource "aws_ecs_service" "cohere" {
  name            = local.cohere_name
  cluster         = aws_ecs_cluster.gpu.id
  task_definition = aws_ecs_task_definition.cohere.arn
  desired_count   = 1
  # A single GPU cannot host two revisions during a rolling deployment.
  deployment_minimum_healthy_percent = 0
  deployment_maximum_percent         = 100
  wait_for_steady_state              = true
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  capacity_provider_strategy {
    capacity_provider = aws_ecs_capacity_provider.gpu.name
    weight            = 1
  }
  network_configuration {
    subnets         = local.gpu_subnets
    security_groups = [module.worker.ecs_sg_id]
  }
  timeouts {
    create = "60m"
    update = "60m"
  }
  depends_on = [
    aws_ecs_cluster_capacity_providers.gpu,
    aws_iam_role_policy.read_audio,
    aws_iam_role_policy_attachment.execution,
    aws_iam_role_policy.execution_secrets,
  ]
}
