resource "routeros_routing_filter_rule" "ccr" {
  provider = routeros.ccr
  for_each = { for r in var.ccr.bgp.filter_rules : r.rule_id => r }
  chain    = each.value.chain
  rule     = each.value.rule
  comment  = each.value.comment
  disabled = each.value.disabled
}

resource "routeros_move_items" "ccr_routing_filter_rule" {
  provider      = routeros.ccr
  count         = length(var.ccr.bgp.filter_rules) > 0 ? 1 : 0
  resource_path = "/routing/filter/rule"
  sequence      = [for r in var.ccr.bgp.filter_rules : routeros_routing_filter_rule.ccr[r.rule_id].id]
}

resource "routeros_routing_bgp_instance" "ccr" {
  provider      = routeros.ccr
  name          = var.ccr.bgp.instance.name
  as            = var.ccr.bgp.instance.as
  router_id     = var.ccr.bgp.instance.router_id
  routing_table = var.ccr.bgp.instance.routing_table
  comment       = var.ccr.bgp.instance.comment
  disabled      = var.ccr.bgp.instance.disabled
}

resource "routeros_routing_bgp_template" "ccr" {
  provider         = routeros.ccr
  count            = var.ccr.bgp.template != null ? 1 : 0
  name             = var.ccr.bgp.template.name
  as               = var.ccr.bgp.template.as
  address_families = var.ccr.bgp.template.address_families
  hold_time        = var.ccr.bgp.template.hold_time
  keepalive_time   = var.ccr.bgp.template.keepalive_time
  multihop         = var.ccr.bgp.template.multihop
  routing_table    = var.ccr.bgp.template.routing_table
  comment          = var.ccr.bgp.template.comment
  disabled         = var.ccr.bgp.template.disabled

  dynamic "input" {
    for_each = var.ccr.bgp.template.input_filter != null || var.ccr.bgp.template.input_limit_routes_ipv4 != null ? [1] : []
    content {
      filter                    = var.ccr.bgp.template.input_filter
      limit_process_routes_ipv4 = var.ccr.bgp.template.input_limit_routes_ipv4
    }
  }

  dynamic "output" {
    for_each = var.ccr.bgp.template.output_filter_chain != null ? [1] : []
    content {
      filter_chain = var.ccr.bgp.template.output_filter_chain
    }
  }

  depends_on = [routeros_routing_filter_rule.ccr]

  lifecycle {
    ignore_changes = [as, address_families, add_path_out, nexthop_choice]
  }
}

resource "routeros_routing_bgp_connection" "ccr" {
  provider         = routeros.ccr
  for_each         = var.ccr.bgp.connections
  name             = each.value.name
  as               = each.value.as
  instance         = each.value.instance
  templates        = each.value.templates
  address_families = each.value.address_families
  connect          = each.value.connect
  listen           = each.value.listen
  hold_time        = each.value.hold_time
  keepalive_time   = each.value.keepalive_time
  multihop         = each.value.multihop
  routing_table    = each.value.routing_table
  comment          = each.value.comment
  disabled         = each.value.disabled

  local {
    address = each.value.local_address
    port    = each.value.local_port
    role    = each.value.local_role
  }

  remote {
    address = each.value.remote_address
    as      = each.value.remote_as
  }

  dynamic "input" {
    for_each = each.value.input_filter != null || each.value.input_limit_routes_ipv4 != null ? [1] : []
    content {
      filter                    = each.value.input_filter
      limit_process_routes_ipv4 = each.value.input_limit_routes_ipv4
    }
  }

  dynamic "output" {
    for_each = each.value.output_filter_chain != null ? [1] : []
    content {
      filter_chain = each.value.output_filter_chain
    }
  }

  depends_on = [
    routeros_routing_bgp_instance.ccr,
    routeros_routing_bgp_template.ccr,
  ]

  lifecycle {
    ignore_changes = [address_families, add_path_out, nexthop_choice]
  }
}
