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
  domain          = "example.invalid"
  harbor_password = "test"
}

run "sroster_project_robots_and_retention" {
  command = plan

  assert {
    condition     = harbor_project.sroster.name == "sroster" && harbor_project.sroster.public == false && harbor_project.sroster.vulnerability_scanning == true
    error_message = "Harbor sroster project must stay private with vulnerability scanning enabled."
  }

  assert {
    condition = (
      harbor_robot_account.sroster_pull.level == "project" &&
      length(one(harbor_robot_account.sroster_pull.permissions).access) == 1 &&
      one(one(harbor_robot_account.sroster_pull.permissions).access).action == "pull" &&
      one(one(harbor_robot_account.sroster_pull.permissions).access).resource == "repository"
    )
    error_message = "Pull robot must be strictly read-only (repository pull only)."
  }

  assert {
    condition = (
      harbor_robot_account.sroster_push.level == "project" &&
      toset([for a in one(harbor_robot_account.sroster_push.permissions).access : a.action]) == toset(["pull", "push"])
    )
    error_message = "Push robot must grant only pull and push on sroster repositories."
  }

  assert {
    condition     = harbor_retention_policy.sroster.schedule == "Daily" && harbor_retention_policy.sroster.rule[0].most_recently_pushed == 15
    error_message = "Harbor sroster project must keep a daily retention policy."
  }
}
