resource "cloudflare_dns_record" "sroster_public" {
  count   = local.homelab_wan_ipv4 == "" ? 0 : 1
  zone_id = data.cloudflare_zone.primary.zone_id
  name    = "sroster.${var.domain}"
  type    = "A"
  content = local.homelab_wan_ipv4
  ttl     = 300
  proxied = false
  comment = "Git-managed public Sroster endpoint on the homelab WAN gateway"
}
