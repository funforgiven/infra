resource "routeros_ip_firewall_connection_tracking" "ccr" {
  provider    = routeros.ccr
  udp_timeout = var.ccr.connection_tracking.udp_timeout
}

resource "routeros_ip_firewall_addr_list" "ccr" {
  provider = routeros.ccr
  for_each = var.ccr.address_lists
  list     = each.value.list
  address  = each.value.address
  comment  = each.value.comment
  disabled = each.value.disabled
}

resource "routeros_ip_firewall_filter" "ccr" {
  provider             = routeros.ccr
  for_each             = { for r in var.ccr.firewall_filter : r.rule_id => r }
  chain                = each.value.chain
  action               = each.value.action
  comment              = each.value.comment
  connection_state     = each.value.connection_state
  connection_nat_state = each.value.connection_nat_state
  protocol             = each.value.protocol
  src_address          = each.value.src_address
  src_address_list     = each.value.src_address_list
  dst_address          = each.value.dst_address
  dst_address_list     = each.value.dst_address_list
  src_port             = each.value.src_port
  dst_port             = each.value.dst_port
  in_interface         = each.value.in_interface
  in_interface_list    = each.value.in_interface_list
  out_interface        = each.value.out_interface
  out_interface_list   = each.value.out_interface_list
  jump_target          = each.value.jump_target
  hw_offload           = each.value.hw_offload
  disabled             = each.value.disabled

  depends_on = [
    routeros_interface_list.ccr,
    routeros_interface_vlan.ccr,
    routeros_interface_wireguard.ccr,
    routeros_ip_firewall_addr_list.ccr,
  ]
}

resource "routeros_move_items" "ccr_firewall_filter" {
  provider      = routeros.ccr
  count         = length(var.ccr.firewall_filter) > 0 ? 1 : 0
  resource_path = "/ip/firewall/filter"
  sequence      = [for r in var.ccr.firewall_filter : routeros_ip_firewall_filter.ccr[r.rule_id].id]
}

resource "routeros_ip_firewall_nat" "ccr" {
  provider           = routeros.ccr
  for_each           = { for r in var.ccr.firewall_nat : r.rule_id => r }
  chain              = each.value.chain
  action             = each.value.action
  comment            = each.value.comment
  protocol           = each.value.protocol
  src_address        = each.value.src_address
  src_address_list   = each.value.src_address_list
  dst_address        = each.value.dst_address
  dst_address_list   = each.value.dst_address_list
  dst_address_type   = each.value.dst_address_type
  dst_port           = each.value.dst_port
  in_interface       = each.value.in_interface
  in_interface_list  = each.value.in_interface_list
  out_interface      = each.value.out_interface
  out_interface_list = each.value.out_interface_list
  to_addresses       = each.value.to_addresses
  to_ports           = each.value.to_ports
  disabled           = each.value.disabled

  depends_on = [
    routeros_interface_list.ccr,
    routeros_interface_pppoe_client.ccr,
    routeros_ip_firewall_addr_list.ccr,
  ]
}

resource "routeros_move_items" "ccr_firewall_nat" {
  provider      = routeros.ccr
  count         = length(var.ccr.firewall_nat) > 0 ? 1 : 0
  resource_path = "/ip/firewall/nat"
  sequence      = [for r in var.ccr.firewall_nat : routeros_ip_firewall_nat.ccr[r.rule_id].id]
}

resource "routeros_ip_firewall_mangle" "ccr" {
  provider            = routeros.ccr
  for_each            = { for r in var.ccr.firewall_mangle : r.rule_id => r }
  chain               = each.value.chain
  action              = each.value.action
  comment             = each.value.comment
  connection_state    = each.value.connection_state
  connection_mark     = each.value.connection_mark
  new_connection_mark = each.value.new_connection_mark
  new_packet_mark     = each.value.new_packet_mark
  passthrough         = each.value.passthrough
  protocol            = each.value.protocol
  in_interface        = each.value.in_interface
  in_interface_list   = each.value.in_interface_list
  out_interface       = each.value.out_interface
  out_interface_list  = each.value.out_interface_list
  disabled            = each.value.disabled

  depends_on = [
    routeros_interface_list.ccr,
    routeros_interface_pppoe_client.ccr,
  ]
}

resource "routeros_move_items" "ccr_firewall_mangle" {
  provider      = routeros.ccr
  count         = length(var.ccr.firewall_mangle) > 0 ? 1 : 0
  resource_path = "/ip/firewall/mangle"
  sequence      = [for r in var.ccr.firewall_mangle : routeros_ip_firewall_mangle.ccr[r.rule_id].id]
}

resource "routeros_ipv6_settings" "ccr" {
  provider                     = routeros.ccr
  disable_ipv6                 = var.ccr.ipv6_settings.disable_ipv6
  forward                      = var.ccr.ipv6_settings.forward
  accept_router_advertisements = var.ccr.ipv6_settings.accept_router_advertisements
}

resource "routeros_ipv6_dhcp_client" "ccr" {
  provider           = routeros.ccr
  for_each           = var.ccr.ipv6_dhcp_clients
  interface          = each.value.interface
  request            = each.value.request
  pool_name          = each.value.pool_name
  pool_prefix_length = each.value.pool_prefix_length
  prefix_hint        = each.value.prefix_hint
  add_default_route  = each.value.add_default_route
  use_peer_dns       = each.value.use_peer_dns
  rapid_commit       = each.value.rapid_commit
  comment            = each.value.comment
  disabled           = each.value.disabled

  depends_on = [routeros_interface_pppoe_client.ccr]
}

resource "routeros_ipv6_address" "ccr" {
  provider  = routeros.ccr
  for_each  = var.ccr.ipv6_addresses
  interface = each.value.interface
  from_pool = each.value.from_pool
  address   = each.value.address
  advertise = each.value.advertise
  eui_64    = each.value.eui_64
  comment   = each.value.comment
  disabled  = each.value.disabled

  depends_on = [
    routeros_interface_vlan.ccr,
    routeros_ipv6_dhcp_client.ccr,
  ]

  lifecycle {
    ignore_changes = [address]
  }
}

resource "routeros_ipv6_neighbor_discovery" "ccr" {
  provider                      = routeros.ccr
  for_each                      = var.ccr.ipv6_nd
  interface                     = each.value.interface
  advertise_dns                 = each.value.advertise_dns
  managed_address_configuration = each.value.managed_address_configuration
  other_configuration           = each.value.other_configuration
  ra_interval                   = each.value.ra_interval
  ra_lifetime                   = each.value.ra_lifetime
  mtu                           = each.value.mtu
  comment                       = each.value.comment
  disabled                      = each.value.disabled

  depends_on = [routeros_interface_vlan.ccr]
}

resource "routeros_ipv6_firewall_filter" "ccr" {
  provider           = routeros.ccr
  for_each           = { for r in var.ccr.ipv6_firewall_filter : r.rule_id => r }
  chain              = each.value.chain
  action             = each.value.action
  comment            = each.value.comment
  connection_state   = each.value.connection_state
  protocol           = each.value.protocol
  src_address        = each.value.src_address
  dst_address        = each.value.dst_address
  src_port           = each.value.src_port
  dst_port           = each.value.dst_port
  in_interface       = each.value.in_interface
  in_interface_list  = each.value.in_interface_list
  out_interface      = each.value.out_interface
  out_interface_list = each.value.out_interface_list
  jump_target        = each.value.jump_target
  disabled           = each.value.disabled

  depends_on = [
    routeros_interface_list.ccr,
    routeros_interface_vlan.ccr,
  ]
}

resource "routeros_move_items" "ccr_ipv6_firewall_filter" {
  provider      = routeros.ccr
  count         = length(var.ccr.ipv6_firewall_filter) > 0 ? 1 : 0
  resource_path = "/ipv6/firewall/filter"
  sequence      = [for r in var.ccr.ipv6_firewall_filter : routeros_ipv6_firewall_filter.ccr[r.rule_id].id]
}

resource "routeros_ipv6_firewall_mangle" "ccr" {
  provider            = routeros.ccr
  for_each            = { for r in var.ccr.ipv6_firewall_mangle : r.rule_id => r }
  chain               = each.value.chain
  action              = each.value.action
  comment             = each.value.comment
  connection_state    = each.value.connection_state
  connection_mark     = each.value.connection_mark
  new_connection_mark = each.value.new_connection_mark
  new_packet_mark     = each.value.new_packet_mark
  passthrough         = each.value.passthrough
  protocol            = each.value.protocol
  in_interface        = each.value.in_interface
  in_interface_list   = each.value.in_interface_list
  out_interface       = each.value.out_interface
  out_interface_list  = each.value.out_interface_list
  disabled            = each.value.disabled

  depends_on = [
    routeros_interface_list.ccr,
    routeros_interface_pppoe_client.ccr,
  ]
}

resource "routeros_move_items" "ccr_ipv6_firewall_mangle" {
  provider      = routeros.ccr
  count         = length(var.ccr.ipv6_firewall_mangle) > 0 ? 1 : 0
  resource_path = "/ipv6/firewall/mangle"
  sequence      = [for r in var.ccr.ipv6_firewall_mangle : routeros_ipv6_firewall_mangle.ccr[r.rule_id].id]
}
