resource "routeros_queue_type" "ccr" {
  provider             = routeros.ccr
  for_each             = var.ccr.queue_types
  name                 = each.value.name
  kind                 = each.value.kind
  cake_ack_filter      = each.value.cake_ack_filter
  cake_atm             = each.value.cake_atm
  cake_bandwidth       = each.value.cake_bandwidth
  cake_diffserv        = each.value.cake_diffserv
  cake_flowmode        = each.value.cake_flowmode
  cake_memlimit        = each.value.cake_memlimit
  cake_mpu             = each.value.cake_mpu
  cake_nat             = each.value.cake_nat
  cake_overhead        = each.value.cake_overhead
  cake_overhead_scheme = each.value.cake_overhead_scheme
  cake_rtt             = each.value.cake_rtt
  cake_rtt_scheme      = each.value.cake_rtt_scheme
  cake_wash            = each.value.cake_wash
  fq_codel_ecn         = each.value.fq_codel_ecn
  fq_codel_flows       = each.value.fq_codel_flows
  fq_codel_interval    = each.value.fq_codel_interval
  fq_codel_limit       = each.value.fq_codel_limit
  fq_codel_memlimit    = each.value.fq_codel_memlimit
  fq_codel_quantum     = each.value.fq_codel_quantum
  fq_codel_target      = each.value.fq_codel_target

  lifecycle {
    create_before_destroy = true
  }
}

resource "routeros_queue_tree" "ccr" {
  provider    = routeros.ccr
  for_each    = var.ccr.queue_trees
  name        = each.value.name
  parent      = each.value.parent
  queue       = each.value.queue
  max_limit   = each.value.max_limit
  limit_at    = each.value.limit_at
  packet_mark = each.value.packet_mark
  priority    = each.value.priority
  bucket_size = each.value.bucket_size
  comment     = each.value.comment
  disabled    = each.value.disabled

  depends_on = [
    routeros_queue_type.ccr,
    routeros_ip_firewall_mangle.ccr,
    routeros_ipv6_firewall_mangle.ccr,
  ]
}
