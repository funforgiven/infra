terraform {
  required_version = ">= 1.12.1, < 2.0.0"
  required_providers {
    netbird = {
      source  = "netbirdio/netbird"
      version = "= 0.0.10"
    }
  }
}

variable "netbird_token" {
  type      = string
  sensitive = true
}

variable "default_policy_id" {
  type = string
}

variable "netbird_client_id" {
  type      = string
  sensitive = true
}

variable "netbird_client_secret" {
  type      = string
  sensitive = true
}

variable "domain" {
  description = "Primary DNS domain for NetBird management"
  type        = string
  default     = "example.invalid"
}

variable "brand" {
  description = "Display name for the identity provider"
  type        = string
  default     = "Homelab"
}

variable "client_cidr" {
  description = "CGNAT CIDR allocated to NetBird peers"
  type        = string
  default     = "100.64.0.0/16"
}

variable "management_service_ip" {
  description = "ClusterIP of the NetBird private gateway service"
  type        = string
  default     = "10.96.0.80"
}

variable "management_url" {
  description = "Optional override for the NetBird management API URL (e.g., cluster-internal service URL)"
  type        = string
  default     = ""
}

provider "netbird" {
  management_url = var.management_url != "" ? var.management_url : "https://netbird-api.${var.domain}"
  token          = var.netbird_token
}

data "netbird_group" "all" {
  name = "All"
}

# Enrollment disables this before any client/connector can join. Importing it
# gives GitOps continuing ownership: a dashboard edit cannot enable full mesh.
import {
  to = netbird_policy.default
  id = var.default_policy_id
}

resource "netbird_policy" "default" {
  name        = "Default"
  description = "Disabled: service access is explicitly one-way"
  enabled     = false
  rule {
    name          = "Default"
    action        = "accept"
    enabled       = false
    bidirectional = true
    protocol      = "all"
    sources       = [data.netbird_group.all.id]
    destinations  = [data.netbird_group.all.id]
  }
}

resource "netbird_account_settings" "homelab" {
  network_range                      = var.client_cidr
  dns_domain                         = "peers.vpn.${var.domain}"
  peer_login_expiration_enabled      = false
  peer_login_expiration              = 2592000
  peer_inactivity_expiration_enabled = false
  peer_inactivity_expiration         = 604800
  regular_users_view_blocked         = true
  groups_propagation_enabled         = true
  peer_expose_enabled                = false
  auto_update_version                = "disabled"
}

moved {
  from = netbird_identity_provider.zitadel
  to   = netbird_identity_provider.pocket_id
}

resource "netbird_identity_provider" "pocket_id" {
  name          = var.brand
  type          = "pocketid"
  issuer        = "https://id.${var.domain}"
  client_id     = var.netbird_client_id
  client_secret = var.netbird_client_secret
  depends_on    = [netbird_policy.default, netbird_account_settings.homelab]
}

resource "netbird_group" "services" {
  name = "private-services"
  # Kubernetes owns resource membership. ToFu owns this group's identity only.
  lifecycle {
    ignore_changes = [resources]
  }
}

resource "netbird_policy" "services" {
  name        = "Private HTTPS services"
  description = "Enrolled service users may initiate HTTPS to the private gateway"
  enabled     = true
  rule {
    name          = "HTTPS"
    action        = "accept"
    enabled       = true
    bidirectional = false
    protocol      = "tcp"
    ports         = ["443"]
    sources       = [data.netbird_group.all.id]
    destinations  = [netbird_group.services.id]
  }
  depends_on = [netbird_policy.default]
}

resource "netbird_dns_zone" "operator" {
  # Operator 0.8.0 uses the name both for lookup and as the DNS suffix.
  name                 = "vpn.${var.domain}"
  domain               = "vpn.${var.domain}"
  enabled              = true
  enable_search_domain = false
  distribution_groups  = [data.netbird_group.all.id]
}

locals {
  service_hosts = toset([
    "audiomuse", "home", "music", "upload",
  ])
}

# Zones cover only service hosts; other ${var.domain} names stay on public/LAN DNS.
# With NetBird disconnected, LAN DNS resolves these names to the LAN gateway.
resource "netbird_dns_zone" "service" {
  for_each             = local.service_hosts
  name                 = "Private service ${each.key}"
  domain               = "${each.key}.${var.domain}"
  enabled              = true
  enable_search_domain = false
  distribution_groups  = [data.netbird_group.all.id]
}

resource "netbird_dns_record" "service" {
  for_each = local.service_hosts
  zone_id  = netbird_dns_zone.service[each.key].id
  name     = "${each.key}.${var.domain}"
  type     = "A"
  content  = var.management_service_ip
  ttl      = 60
}
