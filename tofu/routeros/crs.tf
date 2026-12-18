resource "routeros_system_identity" "crs" {
  provider = routeros.crs
  name     = var.crs.identity
}

resource "routeros_system_clock" "crs" {
  provider       = routeros.crs
  time_zone_name = var.crs.time_zone
}

resource "routeros_system_ntp_client" "crs" {
  provider = routeros.crs
  enabled  = var.crs.ntp_client.enabled
  servers  = var.crs.ntp_client.servers
}

resource "routeros_interface_bridge" "crs" {
  provider       = routeros.crs
  name           = var.crs.bridge.name
  admin_mac      = var.crs.bridge.admin_mac
  auto_mac       = var.crs.bridge.auto_mac
  vlan_filtering = var.crs.bridge.vlan_filtering
  comment        = var.crs.bridge.comment
}

resource "routeros_interface_ethernet" "crs" {
  provider         = routeros.crs
  for_each         = var.crs.ethernet
  factory_name     = each.value.factory_name
  name             = each.value.name
  comment          = each.value.comment
  auto_negotiation = each.value.auto_negotiation
  speed            = each.value.speed
  fec_mode         = each.value.fec_mode
  l2mtu            = each.value.l2mtu
  advertise        = each.value.advertise
  disabled         = each.value.disabled
}

resource "routeros_interface_bonding" "crs" {
  provider             = routeros.crs
  for_each             = var.crs.bonds
  name                 = each.value.name
  slaves               = each.value.slaves
  mode                 = each.value.mode
  lacp_mode            = each.value.lacp_mode
  lacp_rate            = each.value.lacp_rate
  min_links            = each.value.min_links
  mtu                  = each.value.mtu
  transmit_hash_policy = each.value.transmit_hash_policy
  comment              = each.value.comment
  disabled             = each.value.disabled
}

resource "routeros_interface_vlan" "crs" {
  provider  = routeros.crs
  for_each  = var.crs.vlans
  name      = each.value.name
  interface = each.value.interface
  vlan_id   = each.value.vlan_id
  comment   = each.value.comment
  disabled  = each.value.disabled

  depends_on = [routeros_interface_bridge.crs]
}

resource "routeros_interface_bridge_port" "crs" {
  provider          = routeros.crs
  for_each          = var.crs.bridge_ports
  bridge            = each.value.bridge
  interface         = each.value.interface
  frame_types       = each.value.frame_types
  ingress_filtering = each.value.ingress_filtering
  edge              = each.value.edge
  pvid              = each.value.pvid
  hw                = each.value.hw
  comment           = each.value.comment
  disabled          = each.value.disabled

  depends_on = [
    routeros_interface_bridge.crs,
    routeros_interface_bonding.crs,
  ]
}

resource "routeros_interface_bridge_vlan" "crs" {
  provider = routeros.crs
  for_each = var.crs.bridge_vlans
  bridge   = each.value.bridge
  vlan_ids = each.value.vlan_ids
  tagged   = each.value.tagged
  untagged = each.value.untagged
  comment  = each.value.comment
  disabled = each.value.disabled

  depends_on = [routeros_interface_bridge_port.crs]
}

resource "routeros_interface_list" "crs" {
  provider = routeros.crs
  for_each = var.crs.interface_lists
  name     = each.value.name
  comment  = each.value.comment
}

resource "routeros_interface_list_member" "crs" {
  provider  = routeros.crs
  for_each  = var.crs.interface_list_members
  list      = each.value.list
  interface = each.value.interface
  comment   = each.value.comment

  depends_on = [
    routeros_interface_list.crs,
    routeros_interface_vlan.crs,
  ]
}

resource "routeros_ip_address" "crs" {
  provider  = routeros.crs
  for_each  = var.crs.addresses
  address   = each.value.address
  interface = each.value.interface
  network   = each.value.network
  comment   = each.value.comment
  disabled  = each.value.disabled

  depends_on = [routeros_interface_vlan.crs]
}

resource "routeros_ip_route" "crs" {
  provider    = routeros.crs
  for_each    = var.crs.routes
  dst_address = each.value.dst_address
  gateway     = each.value.gateway
  distance    = each.value.distance
  comment     = each.value.comment
  disabled    = each.value.disabled

  depends_on = [routeros_ip_address.crs]
}

resource "routeros_ip_firewall_filter" "crs" {
  provider          = routeros.crs
  for_each          = { for r in var.crs.firewall_filter : r.rule_id => r }
  chain             = each.value.chain
  action            = each.value.action
  comment           = each.value.comment
  connection_state  = each.value.connection_state
  protocol          = each.value.protocol
  src_address       = each.value.src_address
  dst_address       = each.value.dst_address
  dst_port          = each.value.dst_port
  in_interface      = each.value.in_interface
  in_interface_list = each.value.in_interface_list
  jump_target       = each.value.jump_target
  disabled          = each.value.disabled
}

resource "routeros_move_items" "crs_firewall_filter" {
  provider      = routeros.crs
  count         = length(var.crs.firewall_filter) > 0 ? 1 : 0
  resource_path = "/ip/firewall/filter"
  sequence      = [for r in var.crs.firewall_filter : routeros_ip_firewall_filter.crs[r.rule_id].id]
}

resource "routeros_ip_service" "crs" {
  provider    = routeros.crs
  for_each    = var.crs.services
  numbers     = each.value.numbers
  port        = each.value.port
  address     = each.value.address
  certificate = each.value.certificate
  tls_version = each.value.tls_version
  disabled    = each.value.disabled
}

resource "routeros_ip_settings" "crs" {
  provider       = routeros.crs
  ip_forward     = var.crs.ip_settings.ip_forward
  send_redirects = var.crs.ip_settings.send_redirects
  rp_filter      = var.crs.ip_settings.rp_filter
  tcp_syncookies = var.crs.ip_settings.tcp_syncookies
}

resource "routeros_ip_neighbor_discovery_settings" "crs" {
  provider                = routeros.crs
  discover_interface_list = var.crs.neighbor_discovery_list

  depends_on = [routeros_interface_list.crs]
}

resource "routeros_tool_mac_server" "crs" {
  provider               = routeros.crs
  allowed_interface_list = var.crs.mac_server_list

  depends_on = [routeros_interface_list.crs]
}

resource "routeros_tool_mac_server_winbox" "crs" {
  provider               = routeros.crs
  allowed_interface_list = var.crs.mac_winbox_list

  depends_on = [routeros_interface_list.crs]
}

resource "routeros_tool_mac_server_ping" "crs" {
  provider = routeros.crs
  enabled  = var.crs.mac_ping_enabled
}
