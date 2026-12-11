mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012" }
  }
  mock_data "aws_region" {
    defaults = { name = "eu-west-2", region = "eu-west-2" }
  }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::123456789012:role/minute" }
  }
  mock_resource "aws_iam_policy" {
    defaults = { arn = "arn:aws:iam::123456789012:policy/minute" }
  }
  mock_resource "aws_lb_target_group" {
    defaults = { arn = "arn:aws:elasticloadbalancing:eu-west-2:123456789012:targetgroup/minute/0123456789abcdef" }
  }
  mock_resource "aws_lb_listener" {
    defaults = { arn = "arn:aws:elasticloadbalancing:eu-west-2:123456789012:listener/app/minute/0123456789abcdef/0123456789abcdef" }
  }
}

variables {
  region                  = "eu-west-2"
  state_bucket            = "unused-test-state"
  domain_name             = "ai.cabinetoffice.gov.uk"
  env                     = "dev"
  project_name            = "minute"
  team_name               = "i-dot-ai"
  repository_name         = "minute"
  universal_tags          = {}
  edge_networking_enabled = true
}

# Never read AWS state or secrets in these credential-free routing tests.
override_data {
  target = data.terraform_remote_state.vpc
  values = {
    outputs = {
      vpc_id          = "vpc-test"
      public_subnets  = ["subnet-public"]
      private_subnets = ["subnet-private"]
    }
  }
}

override_data {
  target = data.terraform_remote_state.platform
  values = {
    outputs = {
      ecs_cluster_id   = "arn:aws:ecs:eu-west-2:123456789012:cluster/minute"
      ecs_cluster_name = "minute"
      kms_key_arn      = "arn:aws:kms:eu-west-2:123456789012:key/00000000-0000-0000-0000-000000000000"
      log_bucket       = "unused-test-logs"
    }
  }
}

override_data {
  target = data.terraform_remote_state.universal
  values = { outputs = { certificate_arn = "arn:aws:acm:eu-west-2:123456789012:certificate/00000000-0000-0000-0000-000000000000" } }
}

override_data {
  target = data.terraform_remote_state.account
  values = { outputs = { hosted_zone_id = "ZTEST" } }
}

override_data {
  target = data.terraform_remote_state.keycloak
  values = { outputs = {} }
}

run "external_api_precedes_sso" {
  command = plan

  plan_options {
    target = [aws_lb_listener_rule.external_api]
  }

  assert {
    condition     = aws_lb_listener_rule.external_api.priority < local.sso_listener_rule_priority
    error_message = "The API route must be evaluated before the hostname-wide SSO rule."
  }

  assert {
    condition = toset(flatten([
      for condition in aws_lb_listener_rule.external_api.condition :
      [for path in condition.path_pattern : path.values]
    ])) == toset(["/api/external", "/api/external/*"])
    error_message = "Only the external API prefix may bypass ALB SSO."
  }

  assert {
    condition = toset(flatten([
      for condition in aws_lb_listener_rule.external_api.condition :
      [for host in condition.host_header : host.values]
    ])) == toset([local.host, local.public_host])
    error_message = "The exception must be restricted to Minute's origin and public hostnames."
  }

  assert {
    condition = (
      length(aws_lb_listener_rule.external_api.action) == 1 &&
      one(aws_lb_listener_rule.external_api.action).type == "forward"
    )
    error_message = "API requests must be forwarded, not redirected through interactive SSO."
  }
}

run "without_public_edge" {
  command = plan

  variables {
    edge_networking_enabled = false
  }

  plan_options {
    target = [aws_lb_listener_rule.external_api]
  }

  assert {
    condition = toset(flatten([
      for condition in aws_lb_listener_rule.external_api.condition :
      [for host in condition.host_header : host.values]
    ])) == toset([local.host])
    error_message = "Without the public edge, the exception must match only Minute's origin hostname."
  }
}
