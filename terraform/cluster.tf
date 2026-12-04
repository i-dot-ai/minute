module "ecs_cluster" {
  # checkov:skip=CKV_TF_1: We're using semantic versions instead of commit hash
  # source                       = "../../i-dot-ai-core-terraform-modules/modules/infrastructure/ecs-cluster"
  source = "git::https://github.com/i-dot-ai/i-dot-ai-core-terraform-modules.git//modules/infrastructure/ecs-cluster?ref=v1.2.0-ecs-cluster"
  name   = local.name
}

resource "aws_ecs_cluster_capacity_providers" "cluster" {
  cluster_name = module.ecs_cluster.ecs_cluster_name

  capacity_providers = ["FARGATE"]

  default_capacity_provider_strategy {
    capacity_provider = "FARGATE"
  }
}
