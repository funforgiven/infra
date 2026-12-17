terraform {
  required_version = ">= 1.12.1, < 2.0.0"
  required_providers {
    pocketid = {
      source  = "pocket-id/pocketid"
      version = "= 3.0.0"
    }
  }
}

variable "api_token" {
  description = "Static or scoped API key for Pocket ID administration"
  type        = string
  sensitive   = true
  ephemeral   = true
}

variable "domain" {
  description = "Primary DNS domain for OIDC client URLs"
  type        = string
}

variable "owner_username" {
  description = "Everyday administrator username"
  type        = string
}

variable "owner_email" {
  description = "Everyday administrator email address"
  type        = string
}

variable "owner_first_name" {
  description = "Everyday administrator first name"
  type        = string
}

variable "owner_last_name" {
  description = "Everyday administrator last name"
  type        = string
}

provider "pocketid" {
  base_url  = "https://id.${var.domain}"
  api_token = var.api_token
}

locals {
  icon_base = "https://cdn.jsdelivr.net/gh/selfhst/icons@main"

  groups = {
    infra_admin = {
      name          = "infra-admin"
      friendly_name = "Infrastructure Administrators"
    }
    infra_viewer = {
      name          = "infra-viewer"
      friendly_name = "Infrastructure Viewers"
    }
    netbird_services = {
      name          = "netbird-services"
      friendly_name = "NetBird Private Services"
    }
    media_users = {
      name          = "media-users"
      friendly_name = "Media Users"
    }
    home_users = {
      name          = "home-users"
      friendly_name = "Home Automation Users"
    }
    sroster_players = {
      name          = "sroster-players"
      friendly_name = "Sroster Players"
    }
  }

  admin_groups = [
    pocketid_group.role["infra_admin"].id,
    pocketid_group.role["netbird_services"].id,
    pocketid_group.role["media_users"].id,
    pocketid_group.role["home_users"].id,
    pocketid_group.role["sroster_players"].id,
  ]

  oidc_clients = {
    kubernetes = {
      name                 = "Kubernetes Homelab"
      client_id            = "kubernetes-homelab"
      is_public            = true
      pkce_enabled         = true
      callback_urls        = ["http://localhost:8000", "http://localhost:18000"]
      logout_callback_urls = null
      launch_url           = null
      logo_url             = "${local.icon_base}/svg/kubernetes.svg"
      dark_logo_url        = "${local.icon_base}/svg/kubernetes-light.svg"
      allowed_groups       = ["infra_admin", "infra_viewer"]
    }
    grafana = {
      name                 = "Grafana"
      client_id            = "grafana"
      is_public            = false
      pkce_enabled         = true
      callback_urls        = ["https://grafana.ops.${var.domain}/login/generic_oauth"]
      logout_callback_urls = ["https://grafana.ops.${var.domain}/"]
      launch_url           = "https://grafana.ops.${var.domain}"
      logo_url             = "${local.icon_base}/svg/grafana.svg"
      dark_logo_url        = "${local.icon_base}/svg/grafana-light.svg"
      allowed_groups       = ["infra_admin", "infra_viewer"]
    }
    argo = {
      name                 = "Argo Workflows"
      client_id            = "argo-workflows"
      is_public            = false
      pkce_enabled         = false
      callback_urls        = ["https://argo.ops.${var.domain}/oauth2/callback"]
      logout_callback_urls = ["https://argo.ops.${var.domain}/"]
      launch_url           = "https://argo.ops.${var.domain}"
      logo_url             = "${local.icon_base}/svg/argo-cd.svg"
      dark_logo_url        = "${local.icon_base}/svg/argo-cd-light.svg"
      allowed_groups       = ["infra_admin"]
    }
    harbor = {
      name                 = "Harbor"
      client_id            = "harbor"
      is_public            = false
      pkce_enabled         = true
      callback_urls        = ["https://harbor.ops.${var.domain}/c/oidc/callback"]
      logout_callback_urls = ["https://harbor.ops.${var.domain}/"]
      launch_url           = "https://harbor.ops.${var.domain}"
      logo_url             = "${local.icon_base}/svg/harbor.svg"
      dark_logo_url        = "${local.icon_base}/svg/harbor-light.svg"
      allowed_groups       = ["infra_admin"]
    }
    home_assistant = {
      name                 = "Home Assistant"
      client_id            = "home-assistant"
      is_public            = false
      pkce_enabled         = true
      callback_urls        = ["https://home.${var.domain}/auth/oidc/callback"]
      logout_callback_urls = ["https://home.${var.domain}/"]
      launch_url           = "https://home.${var.domain}"
      logo_url             = "${local.icon_base}/svg/home-assistant.svg"
      dark_logo_url        = "${local.icon_base}/svg/home-assistant-light.svg"
      allowed_groups       = ["infra_admin", "home_users"]
    }
    zigbee = {
      name                 = "Zigbee2MQTT"
      client_id            = "zigbee2mqtt"
      is_public            = false
      pkce_enabled         = true
      callback_urls        = ["https://zigbee.ops.${var.domain}/oauth2/callback"]
      logout_callback_urls = ["https://zigbee.ops.${var.domain}/"]
      launch_url           = "https://zigbee.ops.${var.domain}"
      logo_url             = "${local.icon_base}/svg/zigbee2mqtt.svg"
      dark_logo_url        = "${local.icon_base}/svg/zigbee2mqtt-light.svg"
      allowed_groups       = ["infra_admin"]
    }
    navidrome = {
      name                 = "Navidrome"
      client_id            = "navidrome"
      is_public            = false
      pkce_enabled         = true
      callback_urls        = ["https://music.${var.domain}/oauth2/callback"]
      logout_callback_urls = ["https://music.${var.domain}/"]
      launch_url           = "https://music.${var.domain}"
      logo_url             = "${local.icon_base}/svg/navidrome.svg"
      dark_logo_url        = "${local.icon_base}/svg/navidrome-light.svg"
      allowed_groups       = ["infra_admin", "media_users"]
    }
    audiomuse = {
      name                 = "AudioMuse"
      client_id            = "audiomuse"
      is_public            = false
      pkce_enabled         = true
      callback_urls        = ["https://audiomuse.${var.domain}/oauth2/callback"]
      logout_callback_urls = ["https://audiomuse.${var.domain}/"]
      launch_url           = "https://audiomuse.${var.domain}"
      logo_url             = "${local.icon_base}/png/audiomuse-ai.png"
      dark_logo_url        = null
      allowed_groups       = ["infra_admin"]
    }
    sftpgo = {
      name                 = "SFTPGo Music Upload"
      client_id            = "sftpgo"
      is_public            = false
      pkce_enabled         = false
      callback_urls        = ["https://upload.${var.domain}/web/oidc/redirect"]
      logout_callback_urls = ["https://upload.${var.domain}/web/client/logout"]
      launch_url           = "https://upload.${var.domain}"
      logo_url             = "${local.icon_base}/svg/sftpgo.svg"
      dark_logo_url        = "${local.icon_base}/svg/sftpgo-light.svg"
      allowed_groups       = ["infra_admin", "media_users"]
    }
    netbird = {
      name                 = "NetBird"
      client_id            = "netbird"
      is_public            = false
      pkce_enabled         = false
      callback_urls        = ["https://netbird.${var.domain}/oauth2/callback"]
      logout_callback_urls = null
      launch_url           = null
      logo_url             = "${local.icon_base}/svg/netbird.svg"
      dark_logo_url        = "${local.icon_base}/svg/netbird-light.svg"
      allowed_groups       = ["infra_admin", "netbird_services"]
    }
    sroster_production = {
      name                 = "Sroster"
      client_id            = "sroster-production"
      is_public            = false
      pkce_enabled         = true
      callback_urls        = ["https://sroster.${var.domain}/auth/callback"]
      logout_callback_urls = ["https://sroster.${var.domain}/"]
      launch_url           = "https://sroster.${var.domain}"
      logo_url             = null
      dark_logo_url        = null
      allowed_groups       = ["infra_admin", "sroster_players"]
    }
    sroster_development = {
      name                 = "Sroster Local Development"
      client_id            = "sroster-development"
      is_public            = false
      pkce_enabled         = true
      callback_urls        = ["http://localhost:8000/auth/callback"]
      logout_callback_urls = ["http://localhost:8000/"]
      launch_url           = null
      logo_url             = null
      dark_logo_url        = null
      allowed_groups       = ["infra_admin", "sroster_players"]
    }
    jellyfin = {
      name                 = "Jellyfin"
      client_id            = "jellyfin"
      is_public            = false
      pkce_enabled         = true
      callback_urls        = ["https://watch.${var.domain}/sso/OIDC/Callback/pocket-id"]
      logout_callback_urls = ["https://watch.${var.domain}/"]
      launch_url           = "https://watch.${var.domain}"
      logo_url             = "${local.icon_base}/svg/jellyfin.svg"
      dark_logo_url        = "${local.icon_base}/svg/jellyfin-light.svg"
      allowed_groups       = ["infra_admin"]
    }
    shoko = {
      name                 = "Shoko Server"
      client_id            = "shoko"
      is_public            = false
      pkce_enabled         = true
      callback_urls        = ["https://shoko.ops.${var.domain}/oauth2/callback"]
      logout_callback_urls = ["https://shoko.ops.${var.domain}/"]
      launch_url           = "https://shoko.ops.${var.domain}"
      logo_url             = "${local.icon_base}/svg/shoko.svg"
      dark_logo_url        = null
      allowed_groups       = ["infra_admin"]
    }
    infinidysk = {
      name                 = "InfiniDysk"
      client_id            = "infinidysk"
      is_public            = false
      pkce_enabled         = true
      callback_urls        = ["https://infinidysk.ops.${var.domain}/oauth2/callback"]
      logout_callback_urls = ["https://infinidysk.ops.${var.domain}/"]
      launch_url           = "https://infinidysk.ops.${var.domain}"
      logo_url             = null
      dark_logo_url        = null
      allowed_groups       = ["infra_admin"]
    }
  }
}

resource "pocketid_group" "role" {
  for_each = local.groups

  name          = each.value.name
  friendly_name = each.value.friendly_name
}

resource "pocketid_user" "owner" {
  username       = var.owner_username
  email          = var.owner_email
  first_name     = var.owner_first_name
  last_name      = var.owner_last_name
  is_admin       = true
  email_verified = true
  groups         = local.admin_groups
}

resource "pocketid_client" "app" {
  for_each = local.oidc_clients

  name                 = each.value.name
  client_id            = each.value.client_id
  is_public            = each.value.is_public
  pkce_enabled         = each.value.pkce_enabled
  callback_urls        = each.value.callback_urls
  logout_callback_urls = each.value.logout_callback_urls
  launch_url           = each.value.launch_url
  logo_url             = each.value.logo_url
  dark_logo_url        = each.value.dark_logo_url
  allowed_user_groups  = [for g in each.value.allowed_groups : pocketid_group.role[g].id]
}

output "owner_user_id" {
  value = pocketid_user.owner.id
}

output "kubernetes_client_id" {
  value = pocketid_client.app["kubernetes"].id
}

output "grafana_client_id" {
  value     = pocketid_client.app["grafana"].id
  sensitive = true
}

output "grafana_client_secret" {
  value     = pocketid_client.app["grafana"].client_secret
  sensitive = true
}

output "argo_client_id" {
  value     = pocketid_client.app["argo"].id
  sensitive = true
}

output "argo_client_secret" {
  value     = pocketid_client.app["argo"].client_secret
  sensitive = true
}

output "harbor_client_id" {
  value     = pocketid_client.app["harbor"].id
  sensitive = true
}

output "harbor_client_secret" {
  value     = pocketid_client.app["harbor"].client_secret
  sensitive = true
}

output "harbor_client_secret_id" {
  value     = pocketid_client.app["harbor"].client_secret_id
  sensitive = true
}

output "home_assistant_client_id" {
  value     = pocketid_client.app["home_assistant"].id
  sensitive = true
}

output "home_assistant_client_secret" {
  value     = pocketid_client.app["home_assistant"].client_secret
  sensitive = true
}

output "zigbee_client_id" {
  value     = pocketid_client.app["zigbee"].id
  sensitive = true
}

output "zigbee_client_secret" {
  value     = pocketid_client.app["zigbee"].client_secret
  sensitive = true
}

output "navidrome_client_id" {
  value     = pocketid_client.app["navidrome"].id
  sensitive = true
}

output "navidrome_client_secret" {
  value     = pocketid_client.app["navidrome"].client_secret
  sensitive = true
}

output "audiomuse_client_id" {
  value     = pocketid_client.app["audiomuse"].id
  sensitive = true
}

output "audiomuse_client_secret" {
  value     = pocketid_client.app["audiomuse"].client_secret
  sensitive = true
}

output "sftpgo_client_id" {
  value     = pocketid_client.app["sftpgo"].id
  sensitive = true
}

output "sftpgo_client_secret" {
  value     = pocketid_client.app["sftpgo"].client_secret
  sensitive = true
}

output "netbird_client_id" {
  value     = pocketid_client.app["netbird"].id
  sensitive = true
}

output "netbird_client_secret" {
  value     = pocketid_client.app["netbird"].client_secret
  sensitive = true
}

output "sroster_production_client_id" {
  value     = pocketid_client.app["sroster_production"].id
  sensitive = true
}

output "sroster_production_client_secret" {
  value     = pocketid_client.app["sroster_production"].client_secret
  sensitive = true
}

output "sroster_development_client_id" {
  value     = pocketid_client.app["sroster_development"].id
  sensitive = true
}

output "sroster_development_client_secret" {
  value     = pocketid_client.app["sroster_development"].client_secret
  sensitive = true
}

output "jellyfin_client_id" {
  value     = pocketid_client.app["jellyfin"].id
  sensitive = true
}

output "jellyfin_client_secret" {
  value     = pocketid_client.app["jellyfin"].client_secret
  sensitive = true
}

output "shoko_client_id" {
  value     = pocketid_client.app["shoko"].id
  sensitive = true
}

output "shoko_client_secret" {
  value     = pocketid_client.app["shoko"].client_secret
  sensitive = true
}

output "infinidysk_client_id" {
  value     = pocketid_client.app["infinidysk"].id
  sensitive = true
}

output "infinidysk_client_secret" {
  value     = pocketid_client.app["infinidysk"].client_secret
  sensitive = true
}
