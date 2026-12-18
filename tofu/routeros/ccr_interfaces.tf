resource "routeros_interface_bridge" "ccr" {
  provider       = routeros.ccr
  name           = var.ccr.bridge.name
  admin_mac      = var.ccr.bridge.admin_mac
  auto_mac       = var.ccr.bridge.auto_mac
  vlan_filtering = var.ccr.bridge.vlan_filtering
  comment        = var.ccr.bridge.comment
}

resource "routeros_interface_ethernet" "ccr" {
  provider     = routeros.ccr
  for_each     = var.ccr.ethernet
  factory_name = each.value.factory_name
  name         = each.value.name
  comment      = each.value.comment
  disabled     = each.value.disabled
}

resource "routeros_interface_vlan" "ccr" {
  provider  = routeros.ccr
  for_each  = var.ccr.vlans
  name      = each.value.name
  interface = each.value.interface
  vlan_id   = each.value.vlan_id
  comment   = each.value.comment
  disabled  = each.value.disabled

  depends_on = [routeros_interface_bridge.ccr]
}

resource "routeros_interface_bridge_port" "ccr" {
  provider          = routeros.ccr
  for_each          = var.ccr.bridge_ports
  bridge            = each.value.bridge
  interface         = each.value.interface
  frame_types       = each.value.frame_types
  ingress_filtering = each.value.ingress_filtering
  edge              = each.value.edge
  pvid              = each.value.pvid
  hw                = each.value.hw
  comment           = each.value.comment
  disabled          = each.value.disabled

  depends_on = [routeros_interface_bridge.ccr]
}

resource "routeros_interface_bridge_vlan" "ccr" {
  provider = routeros.ccr
  for_each = var.ccr.bridge_vlans
  bridge   = each.value.bridge
  vlan_ids = each.value.vlan_ids
  tagged   = each.value.tagged
  untagged = each.value.untagged
  comment  = each.value.comment
  disabled = each.value.disabled

  depends_on = [routeros_interface_bridge_port.ccr]
}

resource "routeros_interface_list" "ccr" {
  provider = routeros.ccr
  for_each = var.ccr.interface_lists
  name     = each.value.name
  comment  = each.value.comment
}

resource "routeros_interface_wireguard" "ccr" {
  provider    = routeros.ccr
  for_each    = var.ccr.wireguard_interfaces
  name        = each.value.name
  listen_port = each.value.listen_port
  mtu         = each.value.mtu
  comment     = each.value.comment
  disabled    = each.value.disabled

  lifecycle {
    ignore_changes = [private_key]
  }
}

resource "routeros_interface_wireguard_peer" "ccr" {
  provider             = routeros.ccr
  for_each             = var.ccr.wireguard_peers
  name                 = each.value.name
  interface            = each.value.interface
  public_key           = each.value.public_key
  allowed_address      = each.value.allowed_address
  persistent_keepalive = each.value.persistent_keepalive
  comment              = each.value.comment
  disabled             = each.value.disabled

  depends_on = [routeros_interface_wireguard.ccr]

  lifecycle {
    ignore_changes = [preshared_key]
  }
}

resource "routeros_ppp_profile" "ccr" {
  provider       = routeros.ccr
  for_each       = var.ccr.ppp_profiles
  name           = each.value.name
  change_tcp_mss = each.value.change_tcp_mss
  use_ipv6       = each.value.use_ipv6
  comment        = each.value.comment
}

resource "routeros_interface_pppoe_client" "ccr" {
  provider          = routeros.ccr
  for_each          = var.ccr.pppoe_clients
  name              = each.value.name
  interface         = each.value.interface
  profile           = each.value.profile
  max_mtu           = each.value.max_mtu
  max_mru           = each.value.max_mru
  keepalive_timeout = each.value.keepalive_timeout
  add_default_route = each.value.add_default_route
  use_peer_dns      = each.value.use_peer_dns
  comment           = each.value.comment
  disabled          = each.value.disabled

  depends_on = [
    routeros_interface_vlan.ccr,
    routeros_ppp_profile.ccr,
  ]

  lifecycle {
    ignore_changes = [password, user]
  }
}

resource "routeros_interface_list_member" "ccr" {
  provider  = routeros.ccr
  for_each  = var.ccr.interface_list_members
  list      = each.value.list
  interface = each.value.interface
  comment   = each.value.comment

  depends_on = [
    routeros_interface_list.ccr,
    routeros_interface_vlan.ccr,
    routeros_interface_pppoe_client.ccr,
    routeros_interface_wireguard.ccr,
  ]
}

resource "routeros_ip_address" "ccr" {
  provider  = routeros.ccr
  for_each  = var.ccr.addresses
  address   = each.value.address
  interface = each.value.interface
  network   = each.value.network
  comment   = each.value.comment
  disabled  = each.value.disabled

  depends_on = [
    routeros_interface_vlan.ccr,
    routeros_interface_wireguard.ccr,
  ]
}
