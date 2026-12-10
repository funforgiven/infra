resource "google_monitoring_notification_channel" "operator" {
  display_name = "Homelab monitoring operator"
  type         = "email"
  labels       = { email_address = var.alert_email }
  depends_on   = [google_project_service.monitoring]
}

resource "google_monitoring_metric_descriptor" "watchdog" {
  type         = "custom.googleapis.com/homelab/watchdog"
  metric_kind  = "GAUGE"
  value_type   = "DOUBLE"
  display_name = "Homelab Watchdog heartbeat"
  description  = "Periodic heartbeat confirming Prometheus, Alertmanager, K3s scheduling, and WAN egress are operational"
  depends_on   = [google_project_service.monitoring]
}

resource "google_monitoring_alert_policy" "watchdog_absent" {
  display_name          = "Homelab Watchdog heartbeat missing"
  enabled               = var.watchdog_enabled
  combiner              = "OR"
  notification_channels = [google_monitoring_notification_channel.operator.name]

  conditions {
    display_name = "No homelab Watchdog heartbeat for 10 minutes"
    condition_absent {
      filter   = "resource.type = \"global\" AND metric.type = \"${google_monitoring_metric_descriptor.watchdog.type}\""
      duration = "600s"
    }
  }

  documentation {
    content   = "No Watchdog heartbeat has arrived from the homelab cluster for 10 minutes. Check home power/ISP, core router, K3s nodes, Rook-Ceph, Prometheus, and Alertmanager."
    mime_type = "text/markdown"
  }
}

resource "google_monitoring_uptime_check_config" "endpoint" {
  for_each     = var.public_endpoints
  display_name = "Homelab public endpoint: ${each.key}"
  timeout      = "10s"
  period       = "300s"

  monitored_resource {
    type = "uptime_url"
    labels = {
      project_id = var.project_id
      host       = each.value.host
    }
  }

  http_check {
    path         = each.value.path
    port         = 443
    use_ssl      = true
    validate_ssl = true
  }

  dynamic "content_matchers" {
    for_each = each.value.content_match != "" ? [each.value.content_match] : []
    content {
      content = content_matchers.value
      matcher = "CONTAINS_STRING"
    }
  }

  depends_on = [google_project_service.monitoring]
}

resource "google_monitoring_alert_policy" "endpoint_down" {
  for_each              = var.public_endpoints
  display_name          = "Homelab public endpoint unavailable: ${each.key}"
  combiner              = "OR"
  notification_channels = [google_monitoring_notification_channel.operator.name]

  conditions {
    display_name = "Public HTTPS check failing for ${each.value.host}"
    condition_threshold {
      filter          = "resource.type = \"uptime_url\" AND metric.type = \"monitoring.googleapis.com/uptime_check/check_passed\" AND metric.labels.check_id = \"${google_monitoring_uptime_check_config.endpoint[each.key].uptime_check_id}\""
      comparison      = "COMPARISON_LT"
      threshold_value = 1
      duration        = "600s"
      aggregations {
        alignment_period   = "300s"
        per_series_aligner = "ALIGN_FRACTION_TRUE"
      }
    }
  }
}
