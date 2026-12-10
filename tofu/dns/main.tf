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

variable "domain" {
  description = "Primary Cloudflare DNS zone domain"
  type        = string
  default     = "example.invalid"
}

variable "mail_enabled" {
  description = "Publish the live mail endpoint; false publishes a Null MX while mail is paused"
  type        = bool
  default     = false
}

variable "mail_admin_via_iap" {
  description = "Use Google IAP for mail administration and retire the private AWS VPN panel records"
  type        = bool
  default     = false
}

variable "stage_mail_hosts" {
  description = "Publish the candidate hostnames for certificate and mailbox checks while retaining the Null MX"
  type        = bool
  default     = false
}

variable "mail_ipv4_address" {
  description = "Stable public IPv4 address of the active mail origin"
  type        = string
  default     = null

  validation {
    condition = var.mail_ipv4_address == null ? !(var.mail_enabled || var.stage_mail_hosts) : can(cidrhost("${var.mail_ipv4_address}/32", 0)) && !contains([
      "0.0.0.0",
      "192.0.2.255",
    ], var.mail_ipv4_address)
    error_message = "mail_ipv4_address must be the activated mail edge address, not a sentinel."
  }
}

variable "resend_records_json" {
  description = "Provider-issued public DNS verification records from the Resend domain reconciler"
  type        = string

  validation {
    condition     = try(length(jsondecode(var.resend_records_json)) > 0, false)
    error_message = "resend_records_json must be a non-empty JSON array from the Resend API reconciler."
  }
}

variable "services_gateway_address" {
  description = "Routed-LAN address published for private application endpoints"
  type        = string
  default     = "10.0.40.122"
}

variable "mail_direct_vpn_address" {
  description = "Private VPN address for the legacy mail administration endpoint"
  type        = string
  default     = "10.0.92.1"
}

variable "stalwart_dkim_records" {
  description = "Map of DKIM selector names to TXT record values for Stalwart mail"
  type        = map(string)
  default     = {}
}

data "cloudflare_zone" "primary" {
  filter = {
    name   = var.domain
    status = "active"
  }
}

locals {
  services_gateway_address = var.services_gateway_address
  private_services = toset([
    "audiomuse",
    "home",
    "mail-admin",
    "music",
    "netbird-api",
    "phbot",
    "sroster-publisher",
    "upload",
    "unifi",
  ])
  mail_hosts = toset([
    "autoconfig",
    "autodiscover",
    "mail",
    "mta-sts",
    "ua-auto-config",
  ])
  resend_records = {
    for index, record in jsondecode(var.resend_records_json) :
    "${lower(record.type)}-${index}" => record
    if contains(["CNAME", "MX", "TXT"], record.type)
  }
  stalwart_dkim_records = var.stalwart_dkim_records
}

resource "cloudflare_dns_record" "private_services" {
  for_each = var.mail_admin_via_iap ? setsubtract(local.private_services, ["mail-admin"]) : local.private_services

  zone_id = data.cloudflare_zone.primary.zone_id
  name    = "${each.key}.${var.domain}"
  type    = "A"
  content = local.services_gateway_address
  ttl     = 300
  proxied = false
  comment = "Git-managed routed-LAN endpoint; intentionally not Internet-routable"
}

resource "cloudflare_dns_record" "mail_hosts" {
  for_each = (var.mail_enabled || var.stage_mail_hosts) ? local.mail_hosts : toset([])

  zone_id = data.cloudflare_zone.primary.zone_id
  name    = "${each.key}.${var.domain}"
  type    = "A"
  content = var.mail_ipv4_address
  ttl     = 300
  proxied = false
  comment = "Git-managed Stalwart mail edge"
}

resource "cloudflare_dns_record" "mail_direct_vpn" {
  lifecycle {
    enabled = !var.mail_admin_via_iap
  }

  zone_id = data.cloudflare_zone.primary.zone_id
  name    = "mail-admin-aws.${var.domain}"
  type    = "A"
  content = var.mail_direct_vpn_address
  ttl     = 300
  proxied = false
  comment = "Private mail panels through the independent AWS WireGuard VPN"
}

resource "cloudflare_dns_record" "mail_exchange" {
  zone_id  = data.cloudflare_zone.primary.zone_id
  name     = var.domain
  type     = "MX"
  content  = var.mail_enabled ? "mail.${var.domain}" : "."
  priority = var.mail_enabled ? 10 : 0
  ttl      = 300
  comment  = var.mail_enabled ? "Git-managed inbound mail route" : "Mail paused; Null MX explicitly declines inbound mail"
}

resource "cloudflare_dns_record" "dmarc" {
  zone_id = data.cloudflare_zone.primary.zone_id
  name    = "_dmarc.${var.domain}"
  type    = "TXT"
  content = "v=DMARC1; p=quarantine; rua=mailto:dmarc@${var.domain}; adkim=s; aspf=s; pct=100"
  ttl     = 300
  comment = "Git-managed DMARC policy"
}

resource "cloudflare_dns_record" "mta_sts" {
  lifecycle {
    enabled = var.mail_enabled
  }

  zone_id = data.cloudflare_zone.primary.zone_id
  name    = "_mta-sts.${var.domain}"
  type    = "TXT"
  content = "v=STSv1; id=20261002"
  ttl     = 300
  comment = "Bump the policy ID when the served MTA-STS policy changes"
}

resource "cloudflare_dns_record" "tls_reports" {
  lifecycle {
    enabled = var.mail_enabled
  }

  zone_id = data.cloudflare_zone.primary.zone_id
  name    = "_smtp._tls.${var.domain}"
  type    = "TXT"
  content = "v=TLSRPTv1; rua=mailto:tls-reports@${var.domain}"
  ttl     = 300
  comment = "Mail transport security reports delivered to the declared owner alias"
}

resource "cloudflare_dns_record" "stalwart_dkim" {
  for_each = local.stalwart_dkim_records

  zone_id = data.cloudflare_zone.primary.zone_id
  name    = "${each.key}._domainkey.${var.domain}"
  type    = "TXT"
  content = each.value
  ttl     = 300
  comment = "Git-managed Stalwart DKIM public key"
}

resource "cloudflare_dns_record" "mail_spf" {
  lifecycle {
    enabled = var.mail_enabled
  }

  zone_id = data.cloudflare_zone.primary.zone_id
  name    = "mail.${var.domain}"
  type    = "TXT"
  content = "v=spf1 a -all"
  ttl     = 300
  comment = "Git-managed Stalwart host SPF policy"
}

resource "cloudflare_dns_record" "apex_spf" {
  zone_id = data.cloudflare_zone.primary.zone_id
  name    = var.domain
  type    = "TXT"
  content = var.mail_enabled ? "v=spf1 mx -all" : "v=spf1 -all"
  ttl     = 300
  comment = "Git-managed Stalwart domain SPF policy"
}

resource "cloudflare_dns_record" "resend_verification" {
  for_each = local.resend_records

  zone_id = data.cloudflare_zone.primary.zone_id
  name = endswith(each.value.name, ".${var.domain}") ? (
    each.value.name
  ) : "${each.value.name}.${var.domain}"
  type = each.value.type
  content = each.value.type == "TXT" ? (
    trim(each.value.value, "\"")
  ) : trimsuffix(each.value.value, ".")
  priority = each.value.type == "MX" ? try(each.value.priority, 10) : null
  ttl      = 300
  proxied  = false
  comment  = "Git-managed Resend ${each.value.record} verification"
}

output "services_gateway_address" {
  description = "Routed-LAN address published for private application endpoints"
  value       = local.services_gateway_address
}

output "mail_ipv4_address" {
  description = "Public mail address published by this root"
  value       = var.mail_enabled ? var.mail_ipv4_address : null
}
