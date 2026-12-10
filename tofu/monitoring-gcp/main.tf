terraform {
  required_version = ">= 1.12.1, < 2.0.0"

  backend "s3" {
    region                      = "auto"
    use_lockfile                = true
    skip_credentials_validation = true
    skip_metadata_api_check     = true
    skip_region_validation      = true
    skip_requesting_account_id  = true
    skip_s3_checksum            = true
    use_path_style              = true
  }

  encryption {
    key_provider "pbkdf2" "state" {
      passphrase = var.state_encryption_passphrase
    }

    method "aes_gcm" "state" {
      keys = key_provider.pbkdf2.state
    }

    state {
      method   = method.aes_gcm.state
      enforced = true
    }

    plan {
      method   = method.aes_gcm.state
      enforced = true
    }
  }

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "= 8.12.0"
    }
  }
}

variable "state_encryption_passphrase" {
  description = "Passphrase (minimum 32 characters) for OpenTofu client-side state and plan encryption"
  type        = string
  sensitive   = true

  validation {
    condition     = length(var.state_encryption_passphrase) >= 32
    error_message = "State encryption passphrase must be at least 32 characters."
  }
}

variable "project_id" {
  description = "Dedicated GCP project ID for external homelab monitoring (isolated from mail)"
  type        = string
}

variable "domain" {
  description = "Primary homelab DNS domain"
  type        = string
  default     = "example.invalid"
}

variable "alert_email" {
  description = "External operator mailbox outside var.domain for independent alert delivery"
  type        = string
  validation {
    condition     = can(regex("^[^@ ]+@[^@ ]+\\.[^@ ]+$", var.alert_email)) && !endswith(lower(var.alert_email), "@${var.domain}")
    error_message = "Use an external notification mailbox outside var.domain."
  }
}

variable "watchdog_enabled" {
  description = "Enable the dead-man's-switch alert policy for missing homelab Watchdog heartbeats"
  type        = bool
  default     = true
}

variable "public_endpoints" {
  description = "Public HTTPS endpoints probed externally by Cloud Monitoring"
  type = map(object({
    host          = string
    path          = string
    content_match = optional(string, "")
  }))
  default = {}
}

provider "google" {
  billing_project       = var.project_id
  user_project_override = true
  project               = var.project_id
  region                = "europe-west1"
}

resource "google_project_service" "monitoring" {
  for_each = toset([
    "billingbudgets.googleapis.com",
    "cloudbilling.googleapis.com",
    "iam.googleapis.com",
    "iamcredentials.googleapis.com",
    "monitoring.googleapis.com",
    "sts.googleapis.com",
  ])
  service            = each.key
  disable_on_destroy = false
}

resource "google_service_account" "watchdog" {
  account_id   = "homelab-watchdog"
  display_name = "Homelab Watchdog metric writer"
  description  = "Write-only Cloud Monitoring metric publisher for the homelab Alertmanager Watchdog heartbeat"
  depends_on   = [google_project_service.monitoring]
}

resource "google_project_iam_member" "watchdog_metric_writer" {
  project = var.project_id
  role    = "roles/monitoring.metricWriter"
  member  = google_service_account.watchdog.member
}

output "project_id" {
  value = var.project_id
}

output "watchdog_service_account_email" {
  value = google_service_account.watchdog.email
}
