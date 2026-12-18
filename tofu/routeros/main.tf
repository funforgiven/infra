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
    routeros = {
      source  = "terraform-routeros/routeros"
      version = "= 1.99.1"
    }
  }
}

provider "routeros" {
  alias          = "ccr"
  hosturl        = var.ccr_endpoint
  username       = var.ccr_username
  password       = var.ccr_password
  ca_certificate = var.ca_certificate
  insecure       = false
  rest_timeout   = 30
}

provider "routeros" {
  alias          = "crs"
  hosturl        = var.crs_endpoint
  username       = var.crs_username
  password       = var.crs_password
  ca_certificate = var.ca_certificate
  insecure       = false
  rest_timeout   = 30
}
