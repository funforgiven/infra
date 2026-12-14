variable "homelab_wan_ipv4_address" {
  description = "Static homelab public IPv4 for the public WAN Envoy gateway"
  type        = string
  default     = ""

  validation {
    condition     = var.homelab_wan_ipv4_address == "" || can(cidrhost("${var.homelab_wan_ipv4_address}/32", 0))
    error_message = "Homelab WAN address must be an IPv4 address."
  }
}

variable "matrix_wan_ipv4_address" {
  description = "Deprecated alias for homelab_wan_ipv4_address"
  type        = string
  default     = ""

  validation {
    condition     = var.matrix_wan_ipv4_address == "" || can(cidrhost("${var.matrix_wan_ipv4_address}/32", 0))
    error_message = "Homelab WAN address must be an IPv4 address."
  }
}

locals {
  homelab_wan_ipv4 = var.homelab_wan_ipv4_address != "" ? var.homelab_wan_ipv4_address : var.matrix_wan_ipv4_address
}

resource "cloudflare_dns_record" "public_identity" {
  for_each = local.homelab_wan_ipv4 == "" ? toset([]) : toset([
    "id.${var.domain}",
    "auth.cloud.${var.domain}",
  ])
  zone_id = data.cloudflare_zone.primary.zone_id
  name    = each.value
  type    = "A"
  content = local.homelab_wan_ipv4
  ttl     = 300
  proxied = false
  comment = "Git-managed public identity endpoint on homelab WAN gateway"
}
