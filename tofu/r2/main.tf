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
    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "= 5.23.0"
    }
  }
}

provider "cloudflare" {}

variable "state_encryption_passphrase" {
  description = "Passphrase (minimum 32 characters) for OpenTofu client-side state and plan encryption"
  type        = string
  sensitive   = true

  validation {
    condition     = length(var.state_encryption_passphrase) >= 32
    error_message = "State encryption passphrase must be at least 32 characters."
  }
}

variable "account_id" {
  description = "Cloudflare account ID hosting R2 buckets and scoped account tokens"
  type        = string

  validation {
    condition     = can(regex("^[0-9a-f]{32}$", var.account_id))
    error_message = "Cloudflare account_id must be a 32-character lowercase hexadecimal string."
  }
}

variable "bucket_prefix" {
  description = "Owner-specific lowercase DNS-label prefix for R2 bucket names"
  type        = string
  default     = "homelab-example"

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]{1,28}[a-z0-9]$", var.bucket_prefix))
    error_message = "bucket_prefix must be 3-30 lowercase alphanumeric/hyphen characters."
  }
}

variable "location" {
  description = "Preferred R2 bucket location hint (apac, eeur, enam, weur, wnam, oc)"
  type        = string
  default     = "weur"

  validation {
    condition     = contains(["apac", "eeur", "enam", "weur", "wnam", "oc"], var.location)
    error_message = "location must be one of apac, eeur, enam, weur, wnam, oc."
  }
}

variable "lock_rules" {
  description = "Optional per-bucket R2 object lock rules keyed by logical bucket key (disabled until restore drills complete)"
  type = map(list(object({
    id       = string
    prefix   = string
    max_days = number
  })))
  default = {}
}

variable "token_generations" {
  description = "Increment a token's generation integer to rotate its R2 API credential in place"
  type        = map(number)
  default     = {}
}

locals {
  buckets = {
    "tofu-state"        = "${var.bucket_prefix}-tofu-state"
    "homelab-velero"    = "${var.bucket_prefix}-homelab-velero"
    "homelab-zitadel"   = "${var.bucket_prefix}-homelab-zitadel"
    "homelab-netbird"   = "${var.bucket_prefix}-homelab-netbird"
    "homelab-streaming" = "${var.bucket_prefix}-homelab-streaming"
    "homelab-etcd"      = "${var.bucket_prefix}-homelab-etcd"
    "homelab-unifi"     = "${var.bucket_prefix}-homelab-unifi"
    "mail-backups"      = "${var.bucket_prefix}-mail-backups"
  }

  tokens = {
    "tofu-state" = {
      bucket = "tofu-state"
      access = "read-write"
      tier   = "tfstate"
    }
    "homelab-velero" = {
      bucket = "homelab-velero"
      access = "read-write"
      tier   = "homelab"
    }
    "homelab-zitadel-writer" = {
      bucket = "homelab-zitadel"
      access = "read-write"
      tier   = "homelab"
    }
    "homelab-zitadel-reader" = {
      bucket = "homelab-zitadel"
      access = "read-only"
      tier   = "homelab"
    }
    "homelab-netbird" = {
      bucket = "homelab-netbird"
      access = "read-write"
      tier   = "homelab"
    }
    "homelab-netbird-reader" = {
      bucket = "homelab-netbird"
      access = "read-only"
      tier   = "homelab"
    }
    "homelab-streaming-writer" = {
      bucket = "homelab-streaming"
      access = "read-write"
      tier   = "homelab"
    }
    "homelab-streaming-reader" = {
      bucket = "homelab-streaming"
      access = "read-only"
      tier   = "homelab"
    }
    "homelab-etcd" = {
      bucket = "homelab-etcd"
      access = "read-write"
      tier   = "homelab"
    }
    "homelab-unifi" = {
      bucket = "homelab-unifi"
      access = "read-write"
      tier   = "homelab"
    }
    "mail-backups" = {
      bucket = "mail-backups"
      access = "read-write"
      tier   = "mail"
    }
  }

  r2_item_read_group_id = one([
    for pg in data.cloudflare_account_api_token_permission_groups_list.r2.result :
    pg.id if pg.name == "Workers R2 Storage Bucket Item Read"
  ])
  r2_item_write_group_id = one([
    for pg in data.cloudflare_account_api_token_permission_groups_list.r2.result :
    pg.id if pg.name == "Workers R2 Storage Bucket Item Write"
  ])

  s3_endpoint = "https://${var.account_id}.r2.cloudflarestorage.com"
}

data "cloudflare_account_api_token_permission_groups_list" "r2" {
  account_id = var.account_id
  scope      = "com.cloudflare.edge.r2.bucket"
}

resource "cloudflare_r2_bucket" "storage" {
  for_each = local.buckets

  account_id    = var.account_id
  name          = each.value
  location      = var.location
  jurisdiction  = "default"
  storage_class = "Standard"

  lifecycle {
    prevent_destroy = true
  }
}

resource "cloudflare_r2_bucket_lifecycle" "abort_multipart" {
  for_each = cloudflare_r2_bucket.storage

  account_id   = var.account_id
  bucket_name  = each.value.name
  jurisdiction = each.value.jurisdiction

  rules = [
    {
      id      = "abort-incomplete-multipart-7d"
      enabled = true
      conditions = {
        prefix = ""
      }
      abort_multipart_uploads_transition = {
        condition = {
          type    = "Age"
          max_age = 604800
        }
      }
    }
  ]
}

resource "cloudflare_r2_bucket_lock" "retention" {
  for_each = {
    for k, rules in var.lock_rules : k => rules
    if length(rules) > 0 && k != "tofu-state"
  }

  account_id   = var.account_id
  bucket_name  = cloudflare_r2_bucket.storage[each.key].name
  jurisdiction = cloudflare_r2_bucket.storage[each.key].jurisdiction

  rules = [
    for r in each.value : {
      id      = r.id
      enabled = true
      prefix  = r.prefix
      condition = {
        type            = "Age"
        max_age_seconds = r.max_days * 86400
      }
    }
  ]
}

resource "terraform_data" "token_rotation" {
  for_each = local.tokens
  input    = lookup(var.token_generations, each.key, 1)
}

resource "cloudflare_account_token" "bucket" {
  for_each = local.tokens

  account_id = var.account_id
  name       = "${var.bucket_prefix}-r2-${each.key}"

  policies = [
    {
      effect = "allow"
      permission_groups = each.value.access == "read-only" ? [
        { id = local.r2_item_read_group_id },
        ] : [
        { id = local.r2_item_read_group_id },
        { id = local.r2_item_write_group_id },
      ]
      resources = jsonencode({
        "com.cloudflare.edge.r2.bucket.${var.account_id}_${cloudflare_r2_bucket.storage[each.value.bucket].jurisdiction}_${cloudflare_r2_bucket.storage[each.value.bucket].name}" = "*"
      })
    }
  ]

  lifecycle {
    replace_triggered_by = [terraform_data.token_rotation[each.key]]
  }
}

output "s3_endpoint" {
  description = "Cloudflare R2 S3-compatible API endpoint"
  value       = local.s3_endpoint
}

output "buckets" {
  description = "Map of logical bucket keys to Cloudflare R2 bucket names"
  value       = { for k, b in cloudflare_r2_bucket.storage : k => b.name }
}

output "homelab_token_ids" {
  description = "Non-sensitive Cloudflare token IDs for homelab backup tiers (used to detect rotations without decrypting SOPS)"
  value = {
    for k, spec in local.tokens : k => cloudflare_account_token.bucket[k].id
    if spec.tier == "homelab"
  }
}

output "tfstate_credentials" {
  description = "Bucket-scoped R2 S3 credentials for external OpenTofu encrypted state"
  sensitive   = true
  value = {
    bucket            = cloudflare_r2_bucket.storage["tofu-state"].name
    endpoint          = local.s3_endpoint
    access_key_id     = cloudflare_account_token.bucket["tofu-state"].id
    secret_access_key = sha256(cloudflare_account_token.bucket["tofu-state"].value)
  }
}

output "homelab_credentials" {
  description = "Bucket-scoped R2 S3 credentials for homelab backup tiers (never includes tfstate or mail-backups)"
  sensitive   = true
  value = {
    for k, spec in local.tokens : k => {
      bucket            = cloudflare_r2_bucket.storage[spec.bucket].name
      endpoint          = local.s3_endpoint
      access            = spec.access
      access_key_id     = cloudflare_account_token.bucket[k].id
      secret_access_key = sha256(cloudflare_account_token.bucket[k].value)
    } if spec.tier == "homelab"
  }
}

output "mail_backup_credentials" {
  description = "Isolated R2 S3 credentials for mail-gcp backups (written exclusively to mail-gcp Secret Manager)"
  sensitive   = true
  value = {
    bucket            = cloudflare_r2_bucket.storage["mail-backups"].name
    endpoint          = local.s3_endpoint
    access_key_id     = cloudflare_account_token.bucket["mail-backups"].id
    secret_access_key = sha256(cloudflare_account_token.bucket["mail-backups"].value)
  }
}
