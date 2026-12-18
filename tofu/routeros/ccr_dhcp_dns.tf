resource "routeros_ip_pool" "ccr" {
  provider = routeros.ccr
  for_each = var.ccr.ip_pools
  name     = each.value.name
  ranges   = each.value.ranges
  comment  = each.value.comment
}

resource "routeros_ip_dhcp_server_option" "ccr" {
  provider = routeros.ccr
  for_each = var.ccr.dhcp_options
  name     = each.value.name
  code     = each.value.code
  value    = each.value.value
  force    = each.value.force
  comment  = each.value.comment
}

resource "routeros_ip_dhcp_server" "ccr" {
  provider     = routeros.ccr
  for_each     = var.ccr.dhcp_servers
  name         = each.value.name
  interface    = each.value.interface
  address_pool = each.value.address_pool
  lease_time   = each.value.lease_time
  comment      = each.value.comment
  disabled     = each.value.disabled

  depends_on = [
    routeros_interface_vlan.ccr,
    routeros_ip_pool.ccr,
  ]

  lifecycle {
    ignore_changes = [dynamic_lease_identifiers]
  }
}

resource "routeros_ip_dhcp_server_network" "ccr" {
  provider   = routeros.ccr
  for_each   = var.ccr.dhcp_networks
  address    = each.value.address
  gateway    = each.value.gateway
  dns_server = each.value.dns_server
  domain     = each.value.domain
  comment    = each.value.comment
}

resource "routeros_ip_dhcp_server_lease" "ccr" {
  provider    = routeros.ccr
  for_each    = var.ccr.dhcp_leases
  address     = each.value.address
  mac_address = each.value.mac_address
  server      = each.value.server
  client_id   = each.value.client_id
  dhcp_option = each.value.dhcp_option
  comment     = each.value.comment
  disabled    = each.value.disabled

  depends_on = [
    routeros_ip_dhcp_server.ccr,
    routeros_ip_dhcp_server_option.ccr,
  ]
}

resource "routeros_ip_dns" "ccr" {
  provider              = routeros.ccr
  allow_remote_requests = var.ccr.dns.allow_remote_requests
  servers               = var.ccr.dns.servers
  use_doh_server        = var.ccr.dns.use_doh_server
  verify_doh_cert       = var.ccr.dns.verify_doh_cert
  cache_size            = var.ccr.dns.cache_size

  depends_on = [routeros_ip_dns_record.ccr]
}

resource "routeros_ip_dns_record" "ccr" {
  provider        = routeros.ccr
  for_each        = var.ccr.dns_records
  name            = each.value.name
  type            = each.value.type
  address         = each.value.address
  forward_to      = each.value.forward_to
  match_subdomain = each.value.match_subdomain
  ttl             = each.value.ttl
  comment         = each.value.comment
  disabled        = each.value.disabled
}
