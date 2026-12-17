mock_provider "harbor" {
  mock_resource "harbor_project" {
    defaults = {
      id         = "/projects/3"
      project_id = 3
    }
  }
  mock_resource "harbor_robot_account" {
    defaults = {
      id        = "/robots/10"
      full_name = "robot$sroster+sroster-pull"
      secret    = "mock-robot-secret-value"
    }
  }
}

variables {
  domain                  = "example.invalid"
  harbor_password         = "test"
  harbor_client_id        = "test-harbor"
  harbor_client_secret    = "test"
  harbor_client_secret_id = "mock-rotation-id"
}

run "private_projects_and_oidc" {
  command = plan

  assert {
    condition = (
      harbor_config_auth.oidc.auth_mode == "oidc_auth" &&
      harbor_config_auth.oidc.primary_auth_mode &&
      harbor_config_auth.oidc.oidc_verify_cert &&
      harbor_config_auth.oidc.oidc_endpoint == "https://id.${var.domain}" &&
      harbor_config_auth.oidc.oidc_admin_group == "infra-admin"
    )
    error_message = "Harbor must use the verified Pocket ID issuer with the restricted admin group."
  }

  assert {
    condition = (
      harbor_config_auth.oidc.oidc_client_secret == null &&
      harbor_config_auth.oidc.oidc_client_secret_wo_version == parseint(substr(sha256(var.harbor_client_secret_id), 0, 13), 16)
    )
    error_message = "Use a write-only secret and track rotation with the Pocket ID identifier."
  }

  assert {
    condition = alltrue([
      for name, project in { sroster = harbor_project.sroster, homelab = harbor_project.homelab } :
      project.name == name && !project.public && project.vulnerability_scanning
    ])
    error_message = "Application projects must stay private with vulnerability scanning enabled."
  }

  assert {
    condition = alltrue([
      for project, robots in {
        sroster = { pull = harbor_robot_account.sroster_pull, push = harbor_robot_account.sroster_push }
        homelab = { pull = harbor_robot_account.homelab_pull, push = harbor_robot_account.homelab_push }
        } : alltrue([
          for role, robot in robots :
          robot.level == "project" && one(robot.permissions).namespace == project &&
          toset([for grant in one(robot.permissions).access : "${grant.resource}:${grant.action}"]) ==
          (role == "pull" ? toset(["repository:pull"]) : toset(["repository:pull", "repository:push"]))
      ])
    ])
    error_message = "Robots may only pull their own repositories, with push reserved for CI."
  }

  assert {
    condition = alltrue([
      for policy in [harbor_retention_policy.sroster, harbor_retention_policy.homelab] :
      policy.schedule == "Daily" && one(policy.rule).most_recently_pushed == 15
    ])
    error_message = "Both projects must retain the latest 15 pushes under the daily policy."
  }
}

run "reject_empty_rotation_identifier" {
  command = plan
  variables {
    harbor_client_secret_id = " "
  }
  expect_failures = [var.harbor_client_secret_id]
}
