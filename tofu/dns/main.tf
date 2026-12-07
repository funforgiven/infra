terraform {
  required_version = ">= 1.12.1, < 2.0.0"

  required_providers {
    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "= 5.23.0"
    }
  }
}

provider "cloudflare" {}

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

data "cloudflare_zone" "homelab" {
  filter = {
    name   = "example.invalid"
    status = "active"
  }
}

locals {
  services_gateway_address = "10.0.40.122"
  private_services = toset([
    "audiomuse",
    "home",
    "mail-admin",
    "matrix-alerts",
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
  stalwart_dkim_records = {
    "v1-ed25519-20260823" = "v=DKIM1; k=ed25519; h=sha256; p=ExampleDkimEd25519PublicKeyAAAAAAAAAAAAAAAA="
    "v1-rsa-20260823"     = "v=DKIM1; k=rsa; h=sha256; p=ExampleDkimRsaPublicKeyPlaceholder"
  }
}

resource "cloudflare_dns_record" "private_services" {
  for_each = var.mail_admin_via_iap ? setsubtract(local.private_services, ["mail-admin"]) : local.private_services

  zone_id = data.cloudflare_zone.homelab.zone_id
  name    = "${each.key}.example.invalid"
  type    = "A"
  content = local.services_gateway_address
  ttl     = 300
  proxied = false
  comment = "Git-managed routed-LAN endpoint; intentionally not Internet-routable"
}

resource "cloudflare_dns_record" "mail_hosts" {
  for_each = (var.mail_enabled || var.stage_mail_hosts) ? local.mail_hosts : toset([])

  zone_id = data.cloudflare_zone.homelab.zone_id
  name    = "${each.key}.example.invalid"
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

  zone_id = data.cloudflare_zone.homelab.zone_id
  name    = "mail-admin-aws.example.invalid"
  type    = "A"
  content = "10.0.92.1"
  ttl     = 300
  proxied = false
  comment = "Private mail panels through the independent AWS WireGuard VPN"
}

resource "cloudflare_dns_record" "mail_exchange" {
  zone_id  = data.cloudflare_zone.homelab.zone_id
  name     = "example.invalid"
  type     = "MX"
  content  = var.mail_enabled ? "mail.example.invalid" : "."
  priority = var.mail_enabled ? 10 : 0
  ttl      = 300
  comment  = var.mail_enabled ? "Git-managed inbound mail route" : "Mail paused; Null MX explicitly declines inbound mail"
}

resource "cloudflare_dns_record" "dmarc" {
  zone_id = data.cloudflare_zone.homelab.zone_id
  name    = "_dmarc.example.invalid"
  type    = "TXT"
  content = "v=DMARC1; p=quarantine; rua=mailto:dmarc@example.invalid; adkim=s; aspf=s; pct=100"
  ttl     = 300
  comment = "Git-managed DMARC policy"
}

resource "cloudflare_dns_record" "mta_sts" {
  lifecycle {
    enabled = var.mail_enabled
  }

  zone_id = data.cloudflare_zone.homelab.zone_id
  name    = "_mta-sts.example.invalid"
  type    = "TXT"
  content = "v=STSv1; id=20261002"
  ttl     = 300
  comment = "Bump the policy ID when the served MTA-STS policy changes"
}

resource "cloudflare_dns_record" "tls_reports" {
  lifecycle {
    enabled = var.mail_enabled
  }

  zone_id = data.cloudflare_zone.homelab.zone_id
  name    = "_smtp._tls.example.invalid"
  type    = "TXT"
  content = "v=TLSRPTv1; rua=mailto:tls-reports@example.invalid"
  ttl     = 300
  comment = "Mail transport security reports delivered to the declared owner alias"
}

resource "cloudflare_dns_record" "stalwart_dkim" {
  for_each = local.stalwart_dkim_records

  zone_id = data.cloudflare_zone.homelab.zone_id
  name    = "${each.key}._domainkey.example.invalid"
  type    = "TXT"
  content = each.value
  ttl     = 300
  comment = "Git-managed Stalwart DKIM public key"
}

resource "cloudflare_dns_record" "mail_spf" {
  lifecycle {
    enabled = var.mail_enabled
  }

  zone_id = data.cloudflare_zone.homelab.zone_id
  name    = "mail.example.invalid"
  type    = "TXT"
  content = "v=spf1 a -all"
  ttl     = 300
  comment = "Git-managed Stalwart host SPF policy"
}

resource "cloudflare_dns_record" "apex_spf" {
  zone_id = data.cloudflare_zone.homelab.zone_id
  name    = "example.invalid"
  type    = "TXT"
  content = var.mail_enabled ? "v=spf1 mx -all" : "v=spf1 -all"
  ttl     = 300
  comment = "Git-managed Stalwart domain SPF policy"
}

resource "cloudflare_dns_record" "resend_verification" {
  for_each = local.resend_records

  zone_id = data.cloudflare_zone.homelab.zone_id
  name = endswith(each.value.name, ".example.invalid") ? (
    each.value.name
  ) : "${each.value.name}.example.invalid"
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
