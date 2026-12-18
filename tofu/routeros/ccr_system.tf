resource "routeros_system_identity" "ccr" {
  provider = routeros.ccr
  name     = var.ccr.identity
}

resource "routeros_system_clock" "ccr" {
  provider       = routeros.ccr
  time_zone_name = var.ccr.time_zone
}

resource "routeros_system_ntp_client" "ccr" {
  provider = routeros.ccr
  enabled  = var.ccr.ntp_client.enabled
  servers  = var.ccr.ntp_client.servers
}

resource "routeros_system_note" "ccr" {
  provider      = routeros.ccr
  note          = ""
  show_at_login = var.ccr.show_note_at_login
}

resource "routeros_ip_settings" "ccr" {
  provider       = routeros.ccr
  ip_forward     = var.ccr.ip_settings.ip_forward
  send_redirects = var.ccr.ip_settings.send_redirects
  rp_filter      = var.ccr.ip_settings.rp_filter
  tcp_syncookies = var.ccr.ip_settings.tcp_syncookies
}

resource "routeros_ip_cloud" "ccr" {
  provider     = routeros.ccr
  ddns_enabled = var.ccr.ip_cloud.ddns_enabled
  update_time  = var.ccr.ip_cloud.update_time
}

resource "routeros_ip_neighbor_discovery_settings" "ccr" {
  provider                = routeros.ccr
  discover_interface_list = var.ccr.neighbor_discovery_list

  depends_on = [routeros_interface_list.ccr]
}

resource "routeros_ip_service" "ccr" {
  provider    = routeros.ccr
  for_each    = var.ccr.services
  numbers     = each.value.numbers
  port        = each.value.port
  address     = each.value.address
  certificate = each.value.certificate
  tls_version = each.value.tls_version
  disabled    = each.value.disabled
}

resource "routeros_tool_bandwidth_server" "ccr" {
  provider = routeros.ccr
  enabled  = var.ccr.bandwidth_server_enabled
}

resource "routeros_tool_mac_server" "ccr" {
  provider               = routeros.ccr
  allowed_interface_list = var.ccr.mac_server_list

  depends_on = [routeros_interface_list.ccr]
}

resource "routeros_tool_mac_server_winbox" "ccr" {
  provider               = routeros.ccr
  allowed_interface_list = var.ccr.mac_winbox_list

  depends_on = [routeros_interface_list.ccr]
}

resource "routeros_tool_mac_server_ping" "ccr" {
  provider = routeros.ccr
  enabled  = var.ccr.mac_ping_enabled
}
