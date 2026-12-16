mock_provider "cloudflare" {}

override_data {
  target = data.cloudflare_zone.primary
  values = { zone_id = "0123456789abcdef0123456789abcdef" }
}

variables {
  state_encryption_passphrase = "test-only-passphrase-at-least-32-chars!"
  mail_enabled                = true
  resend_records_json         = "[{\"type\":\"TXT\",\"name\":\"resend._domainkey\",\"value\":\"test-key\",\"record\":\"DKIM\"}]"
  homelab_wan_ipv4_address    = "203.0.113.20"
}

run "paused_declines_mail_without_advertising_released_ip" {
  command = plan

  variables {
    mail_enabled = false
  }

  assert {
    condition     = cloudflare_dns_record.mail_exchange.content == "." && cloudflare_dns_record.mail_exchange.priority == 0 && length(cloudflare_dns_record.mail_hosts) == 0 && output.mail_ipv4_address == null
    error_message = "Paused mail must publish Null MX and must not retain public mail A records."
  }

  assert {
    condition     = cloudflare_dns_record.apex_spf.content == "v=spf1 -all" && cloudflare_dns_record.mta_sts == null && cloudflare_dns_record.tls_reports == null && cloudflare_dns_record.mail_spf == null
    error_message = "Paused mail must not authorize the released EIP or advertise unavailable mail transport policies."
  }

  assert {
    condition = (
      toset([for record in cloudflare_dns_record.public_identity : record.name]) == toset(["id.example.invalid"]) &&
      alltrue([for record in concat(values(cloudflare_dns_record.public_identity), [
        cloudflare_dns_record.netbird, cloudflare_dns_record.netbird_stun, one(cloudflare_dns_record.sroster_public), one(cloudflare_dns_record.streaming_public)
      ]) : record.type == "A" && record.content == var.homelab_wan_ipv4_address && !record.proxied])
    )
    error_message = "Pausing mail must preserve the sole public issuer, NetBird, STUN, Sroster and streaming on the WAN gateway."
  }

  assert {
    condition     = one(values(cloudflare_dns_record.resend_verification)).name == "resend._domainkey.example.invalid"
    error_message = "Pausing mail must preserve Resend verification."
  }
}

run "active_requires_mail_address" {
  command         = plan
  expect_failures = [var.mail_ipv4_address]
}

run "google_admin_uses_iap" {
  command = plan
  variables {
    mail_enabled       = false
    mail_admin_via_iap = true
  }
  assert {
    condition     = cloudflare_dns_record.mail_direct_vpn == null && !contains(keys(cloudflare_dns_record.private_services), "mail-admin") && contains(keys(cloudflare_dns_record.private_services), "netbird-api")
    error_message = "IAP administration retires both AWS panel records and preserves unrelated private services."
  }
}

run "resumed_publishes_new_address" {
  command = plan

  variables {
    mail_ipv4_address = "203.0.113.10"
  }

  assert {
    condition     = cloudflare_dns_record.mail_exchange.content == "mail.example.invalid" && cloudflare_dns_record.mail_exchange.priority == 10 && cloudflare_dns_record.mail_hosts["mail"].content == "203.0.113.10"
    error_message = "Resumed mail must publish its new EIP and normal MX."
  }
}

run "stage_hostnames_before_accepting_mail" {
  command = plan
  variables {
    mail_enabled      = false
    stage_mail_hosts  = true
    mail_ipv4_address = "203.0.113.10"
  }
  assert {
    condition     = cloudflare_dns_record.mail_exchange.content == "." && cloudflare_dns_record.mail_hosts["mail"].content == "203.0.113.10" && !cloudflare_dns_record.mail_hosts["mail"].proxied && cloudflare_dns_record.apex_spf.content == "v=spf1 -all"
    error_message = "Staging must publish DNS-only hostnames while mail delivery remains paused."
  }
}
