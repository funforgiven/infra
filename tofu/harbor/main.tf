terraform {
  required_version = ">= 1.12.1, < 2.0.0"

  required_providers {
    harbor = {
      source  = "goharbor/harbor"
      version = "= 3.12.5"
    }
  }
}

variable "domain" {
  description = "Primary DNS domain hosting harbor.cloud.<domain>"
  type        = string
  default     = "example.invalid"
}

variable "harbor_username" {
  description = "Harbor administrator username"
  type        = string
  default     = "admin"
}

variable "harbor_password" {
  description = "Harbor administrator password"
  type        = string
  sensitive   = true
}

provider "harbor" {
  url      = "https://harbor.cloud.${var.domain}"
  username = var.harbor_username
  password = var.harbor_password
  insecure = false
}

resource "harbor_project" "sroster" {
  name                   = "sroster"
  public                 = false
  vulnerability_scanning = true
}

resource "harbor_robot_account" "sroster_pull" {
  name        = "sroster-pull"
  description = "Pull-only robot for sroster cluster workloads"
  level       = "project"
  duration    = -1

  permissions {
    kind      = "project"
    namespace = harbor_project.sroster.name

    access {
      action   = "pull"
      resource = "repository"
    }
  }
}

resource "harbor_robot_account" "sroster_push" {
  name        = "sroster-push"
  description = "Push and pull robot for sroster CI image builds"
  level       = "project"
  duration    = -1

  permissions {
    kind      = "project"
    namespace = harbor_project.sroster.name

    access {
      action   = "pull"
      resource = "repository"
    }

    access {
      action   = "push"
      resource = "repository"
    }
  }
}

resource "harbor_retention_policy" "sroster" {
  scope    = harbor_project.sroster.id
  schedule = "Daily"

  rule {
    most_recently_pushed = 15
    repo_matching        = "**"
    tag_matching         = "**"
    untagged_artifacts   = false
  }
}

output "sroster_project_id" {
  value = harbor_project.sroster.project_id
}

output "sroster_pull_name" {
  value = harbor_robot_account.sroster_pull.full_name
}

output "sroster_pull_secret" {
  value     = harbor_robot_account.sroster_pull.secret
  sensitive = true
}

output "sroster_push_name" {
  value = harbor_robot_account.sroster_push.full_name
}

output "sroster_push_secret" {
  value     = harbor_robot_account.sroster_push.secret
  sensitive = true
}

output "sroster_pull_dockerconfigjson" {
  value = jsonencode({
    auths = {
      "harbor.cloud.${var.domain}" = {
        username = harbor_robot_account.sroster_pull.full_name
        password = harbor_robot_account.sroster_pull.secret
        auth     = base64encode("${harbor_robot_account.sroster_pull.full_name}:${harbor_robot_account.sroster_pull.secret}")
      }
    }
  })
  sensitive = true
}

resource "harbor_project" "homelab" {
  name                   = "homelab"
  public                 = false
  vulnerability_scanning = true
}

resource "harbor_robot_account" "homelab_pull" {
  name        = "homelab-pull"
  description = "Pull-only robot for homelab cluster workloads"
  level       = "project"
  duration    = -1

  permissions {
    kind      = "project"
    namespace = harbor_project.homelab.name

    access {
      action   = "pull"
      resource = "repository"
    }
  }
}

resource "harbor_robot_account" "homelab_push" {
  name        = "homelab-push"
  description = "Push and pull robot for homelab CI image builds"
  level       = "project"
  duration    = -1

  permissions {
    kind      = "project"
    namespace = harbor_project.homelab.name

    access {
      action   = "pull"
      resource = "repository"
    }

    access {
      action   = "push"
      resource = "repository"
    }
  }
}

resource "harbor_retention_policy" "homelab" {
  scope    = harbor_project.homelab.id
  schedule = "Daily"

  rule {
    most_recently_pushed = 15
    repo_matching        = "**"
    tag_matching         = "**"
    untagged_artifacts   = false
  }
}

output "homelab_project_id" {
  value = harbor_project.homelab.project_id
}

output "homelab_pull_name" {
  value = harbor_robot_account.homelab_pull.full_name
}

output "homelab_pull_secret" {
  value     = harbor_robot_account.homelab_pull.secret
  sensitive = true
}

output "homelab_push_name" {
  value = harbor_robot_account.homelab_push.full_name
}

output "homelab_push_secret" {
  value     = harbor_robot_account.homelab_push.secret
  sensitive = true
}

output "homelab_pull_dockerconfigjson" {
  value = jsonencode({
    auths = {
      "harbor.cloud.${var.domain}" = {
        username = harbor_robot_account.homelab_pull.full_name
        password = harbor_robot_account.homelab_pull.secret
        auth     = base64encode("${harbor_robot_account.homelab_pull.full_name}:${harbor_robot_account.homelab_pull.secret}")
      }
    }
  })
  sensitive = true
}
