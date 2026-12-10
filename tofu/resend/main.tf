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
    resend = {
      source  = "y0n0zawa/resend"
      version = "= 1.0.1"
    }
    google = {
      source  = "hashicorp/google"
      version = "= 8.12.0"
    }
  }
}

provider "resend" {}

provider "google" {
  project               = var.mail_gcp_project_id != "" ? var.mail_gcp_project_id : null
  billing_project       = var.mail_gcp_project_id != "" ? var.mail_gcp_project_id : null
  user_project_override = var.mail_gcp_project_id != ""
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

variable "domain" {
  description = "Primary verified Resend sending domain"
  type        = string
  default     = "example.invalid"
}

variable "region" {
  description = "Resend sending region (us-east-1, eu-west-1, sa-east-1, ap-northeast-1)"
  type        = string
  default     = "eu-west-1"
}

variable "key_prefix" {
  description = "Owner prefix for domain-scoped Resend sending API key names"
  type        = string
  default     = "homelab"
}

variable "mail_gcp_project_id" {
  description = "GCP project ID for mail-gcp Secret Manager (when set, writes mail-resend directly)"
  type        = string
  default     = ""
}

variable "stalwart_key_generation" {
  description = "Increment to rotate the Stalwart SMTP sending key"
  type        = number
  default     = 1
}

variable "alertmanager_key_generation" {
  description = "Increment to rotate the Alertmanager SMTP sending key"
  type        = number
  default     = 1
}

resource "resend_domain" "primary" {
  name   = var.domain
  region = var.region

  lifecycle {
    prevent_destroy = true
  }
}

resource "terraform_data" "stalwart_key_rotation" {
  input = var.stalwart_key_generation
}

resource "terraform_data" "alertmanager_key_rotation" {
  input = var.alertmanager_key_generation
}

resource "resend_api_key" "stalwart" {
  name       = "${var.key_prefix}-stalwart-smtp"
  permission = "sending_access"
  domain_id  = resend_domain.primary.id

  lifecycle {
    create_before_destroy = true
    replace_triggered_by  = [terraform_data.stalwart_key_rotation]
  }
}

resource "resend_api_key" "alertmanager" {
  name       = "${var.key_prefix}-alertmanager-smtp"
  permission = "sending_access"
  domain_id  = resend_domain.primary.id

  lifecycle {
    create_before_destroy = true
    replace_triggered_by  = [terraform_data.alertmanager_key_rotation]
  }
}

resource "google_secret_manager_secret_version" "mail_resend" {
  count       = var.mail_gcp_project_id != "" ? 1 : 0
  secret      = "projects/${var.mail_gcp_project_id}/secrets/mail-resend"
  secret_data = resend_api_key.stalwart.token
}

output "domain_id" {
  value = resend_domain.primary.id
}

output "domain_status" {
  value = resend_domain.primary.status
}

output "dns_records" {
  description = "Resend DNS verification records"
  value       = resend_domain.primary.records
}

output "alertmanager_key_id" {
  description = "Non-sensitive Resend API key ID for Alertmanager (used to detect rotations without decrypting SOPS)"
  value       = resend_api_key.alertmanager.id
}

output "alertmanager_smtp_key" {
  description = "Domain-scoped Resend sending key for in-cluster Alertmanager (encrypt via public age keys into alertmanager-email.sops.yaml)"
  value       = resend_api_key.alertmanager.token
  sensitive   = true
}
