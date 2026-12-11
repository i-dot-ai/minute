module "load_balancer" {
  # checkov:skip=CKV_TF_1: We're using semantic versions instead of commit hash
  #source           = "../../i-dot-ai-core-terraform-modules//modules/infrastructure/load_balancer" # For testing local changes
  source          = "git::https://github.com/i-dot-ai/i-dot-ai-core-terraform-modules.git//modules/infrastructure/load_balancer?ref=v2.0.1-load_balancer"
  name            = local.name
  account_id      = data.aws_caller_identity.current.account_id
  vpc_id          = data.terraform_remote_state.vpc.outputs.vpc_id
  public_subnets  = data.terraform_remote_state.vpc.outputs.public_subnets
  certificate_arn = data.terraform_remote_state.universal.outputs.certificate_arn
  web_acl_arn     = module.waf.web_acl_arn
  env             = var.env
}

# Minute validates bearer tokens on this prefix; all other paths retain ALB SSO.
resource "aws_lb_listener_rule" "external_api" {
  listener_arn = module.frontend.https_listener_arn
  priority     = 10

  # Do not expose the route until both token enforcement and the relay have rolled out.
  depends_on = [module.backend, module.frontend]

  condition {
    host_header {
      values = var.edge_networking_enabled ? [local.host, local.public_host] : [local.host]
    }
  }

  condition {
    path_pattern {
      values = ["/api/external", "/api/external/*"]
    }
  }

  action {
    type             = "forward"
    target_group_arn = module.frontend.aws_lb_target_group_arn
  }
}

module "waf" {
  # checkov:skip=CKV_TF_1: We're using semantic versions instead of commit hash
  #source                      = "../../i-dot-ai-core-terraform-modules//modules/infrastructure/waf" # For testing local changes
  source      = "git::https://github.com/i-dot-ai/i-dot-ai-core-terraform-modules.git//modules/infrastructure/waf?ref=v8.0.0-waf"
  name        = local.name
  host        = local.host
  env         = var.env
  public_host = var.edge_networking_enabled ? local.public_host : null

  edge_router_bypass_configuration = var.edge_networking_enabled ? {
    header_name  = "x-custom-edge-router"
    secret_value = data.aws_ssm_parameter.edge_secret[0].value
  } : null

  custom_block_page_path = "${path.module}/waf_block_page/index.html"
}

resource "aws_route53_record" "type_a_record" {
  zone_id = data.terraform_remote_state.account.outputs.hosted_zone_id
  name    = local.host
  type    = "A"

  alias {
    name                   = module.load_balancer.load_balancer_dns_name
    zone_id                = module.load_balancer.load_balancer_zone_id
    evaluate_target_health = true
  }
}


resource "aws_route53_record" "type_a_record_backend" {
  zone_id = data.terraform_remote_state.account.outputs.hosted_zone_id
  name    = local.host_backend
  type    = "A"

  alias {
    name                   = module.load_balancer.load_balancer_dns_name
    zone_id                = module.load_balancer.load_balancer_zone_id
    evaluate_target_health = true
  }
}

