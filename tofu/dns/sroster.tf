resource "cloudflare_dns_record" "sroster_public" {
  count   = var.matrix_wan_ipv4_address == "" ? 0 : 1
  zone_id = data.cloudflare_zone.homelab.zone_id
  name    = "sroster.example.invalid"
  type    = "A"
  content = var.matrix_wan_ipv4_address
  ttl     = 300
  proxied = false
  comment = "Git-managed public Sroster endpoint on the homelab WAN gateway"
}
