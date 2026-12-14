resource "cloudflare_dns_record" "netbird" {
  zone_id = data.cloudflare_zone.primary.zone_id
  name    = "netbird.${var.domain}"
  type    = "A"
  content = local.homelab_wan_ipv4
  ttl     = 300
  proxied = false
  comment = "Homelab NetBird coordination and relay; services remain private"
}

resource "cloudflare_dns_record" "netbird_stun" {
  zone_id = data.cloudflare_zone.primary.zone_id
  name    = "netbird-stun.${var.domain}"
  type    = "A"
  content = local.homelab_wan_ipv4
  ttl     = 300
  proxied = false
  comment = "Stateless homelab NetBird STUN workers"
}

moved {
  from = cloudflare_dns_record.netbird_api
  to   = cloudflare_dns_record.private_services["netbird-api"]
}
