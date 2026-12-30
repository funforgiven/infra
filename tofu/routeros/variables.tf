variable "state_encryption_passphrase" {
  description = "Passphrase (minimum 32 characters) for OpenTofu client-side state and plan encryption"
  type        = string
  sensitive   = true

  validation {
    condition     = length(var.state_encryption_passphrase) >= 32
    error_message = "State encryption passphrase must be at least 32 characters."
  }
}

variable "ca_certificate" {
  description = "Path to the local CA certificate PEM used to verify RouterOS www-ssl endpoints"
  type        = string
}

variable "ccr_endpoint" {
  description = "HTTPS REST API base URL for the core router"
  type        = string
}

variable "ccr_username" {
  description = "REST API username for the core router"
  type        = string
  default     = "tofu"
}

variable "ccr_password" {
  description = "REST API password for the core router"
  type        = string
  sensitive   = true
}

variable "ccr_password_sops_key" {
  description = "SOPS key name under routeros.* holding the core router REST API password"
  type        = string
  default     = "router_tofu_password"
}

variable "crs_endpoint" {
  description = "HTTPS REST API base URL for the core switch"
  type        = string
}

variable "crs_username" {
  description = "REST API username for the core switch"
  type        = string
  default     = "tofu"
}

variable "crs_password" {
  description = "REST API password for the core switch"
  type        = string
  sensitive   = true
}

variable "crs_password_sops_key" {
  description = "SOPS key name under routeros.* holding the core switch REST API password"
  type        = string
  default     = "switch_tofu_password"
}

variable "crs" {
  description = "Declarative configuration for the RouterOS core fabric switch (CRS)"
  type = object({
    identity  = string
    time_zone = string

    bridge = object({
      name           = string
      admin_mac      = string
      auto_mac       = bool
      vlan_filtering = bool
      comment        = optional(string)
    })

    ethernet = map(object({
      factory_name     = string
      name             = string
      comment          = optional(string)
      auto_negotiation = optional(bool)
      speed            = optional(string)
      fec_mode         = optional(string)
      l2mtu            = optional(number)
      advertise        = optional(string)
      disabled         = optional(bool)
    }))

    bonds = map(object({
      name                 = string
      slaves               = list(string)
      mode                 = string
      lacp_mode            = optional(string)
      lacp_rate            = optional(string)
      min_links            = optional(number)
      mtu                  = optional(number)
      transmit_hash_policy = optional(string)
      comment              = optional(string)
      disabled             = optional(bool)
    }))

    vlans = map(object({
      name      = string
      interface = string
      vlan_id   = number
      comment   = optional(string)
      disabled  = optional(bool)
    }))

    bridge_ports = map(object({
      bridge            = string
      interface         = string
      frame_types       = optional(string)
      ingress_filtering = optional(bool)
      edge              = optional(string)
      pvid              = optional(number)
      hw                = optional(bool)
      comment           = optional(string)
      disabled          = optional(bool)
    }))

    bridge_vlans = map(object({
      bridge   = string
      vlan_ids = list(string)
      tagged   = optional(list(string), [])
      untagged = optional(list(string), [])
      comment  = optional(string)
      disabled = optional(bool)
    }))

    interface_lists = map(object({
      name    = string
      comment = optional(string)
    }))

    interface_list_members = map(object({
      list      = string
      interface = string
      comment   = optional(string)
    }))

    addresses = map(object({
      address   = string
      interface = string
      network   = optional(string)
      comment   = optional(string)
      disabled  = optional(bool)
    }))

    routes = map(object({
      dst_address = string
      gateway     = string
      distance    = optional(number)
      comment     = optional(string)
      disabled    = optional(bool)
    }))

    firewall_filter = list(object({
      rule_id           = string
      chain             = string
      action            = string
      comment           = optional(string)
      connection_state  = optional(string)
      protocol          = optional(string)
      src_address       = optional(string)
      dst_address       = optional(string)
      dst_port          = optional(string)
      in_interface      = optional(string)
      in_interface_list = optional(string)
      jump_target       = optional(string)
      disabled          = optional(bool)
    }))

    services = map(object({
      numbers     = string
      port        = number
      address     = optional(string)
      certificate = optional(string)
      tls_version = optional(string)
      disabled    = bool
    }))

    ip_settings = object({
      ip_forward     = optional(bool)
      send_redirects = optional(bool)
      rp_filter      = optional(string)
      tcp_syncookies = optional(bool)
    })

    ntp_client = object({
      enabled = bool
      servers = optional(list(string), [])
    })

    neighbor_discovery_list = string
    mac_server_list         = string
    mac_winbox_list         = string
    mac_ping_enabled        = bool
  })
}

variable "ccr" {
  description = "Declarative configuration for the RouterOS core edge router (CCR)"
  type = object({
    identity  = string
    time_zone = string

    bridge = object({
      name           = string
      admin_mac      = string
      auto_mac       = bool
      vlan_filtering = bool
      comment        = optional(string)
    })

    ethernet = map(object({
      factory_name = string
      name         = string
      comment      = optional(string)
      disabled     = optional(bool)
    }))

    vlans = map(object({
      name      = string
      interface = string
      vlan_id   = number
      comment   = optional(string)
      disabled  = optional(bool)
    }))

    bridge_ports = map(object({
      bridge            = string
      interface         = string
      frame_types       = optional(string)
      ingress_filtering = optional(bool)
      edge              = optional(string)
      pvid              = optional(number)
      hw                = optional(bool)
      comment           = optional(string)
      disabled          = optional(bool)
    }))

    bridge_vlans = map(object({
      bridge   = string
      vlan_ids = list(string)
      tagged   = optional(list(string), [])
      untagged = optional(list(string), [])
      comment  = optional(string)
      disabled = optional(bool)
    }))

    interface_lists = map(object({
      name    = string
      comment = optional(string)
    }))

    interface_list_members = map(object({
      list      = string
      interface = string
      comment   = optional(string)
    }))

    wireguard_interfaces = map(object({
      name        = string
      listen_port = number
      mtu         = optional(number)
      comment     = optional(string)
      disabled    = optional(bool)
    }))

    wireguard_peers = map(object({
      name                 = optional(string)
      interface            = string
      public_key           = string
      allowed_address      = list(string)
      persistent_keepalive = optional(string)
      comment              = optional(string)
      disabled             = optional(bool)
    }))

    ppp_profiles = map(object({
      name           = string
      change_tcp_mss = optional(string)
      use_ipv6       = optional(string)
      comment        = optional(string)
    }))

    pppoe_clients = map(object({
      name              = string
      interface         = string
      profile           = string
      max_mtu           = optional(string)
      max_mru           = optional(string)
      keepalive_timeout = optional(number)
      add_default_route = optional(bool)
      use_peer_dns      = optional(bool)
      comment           = optional(string)
      disabled          = optional(bool)
    }))

    addresses = map(object({
      address   = string
      interface = string
      network   = optional(string)
      comment   = optional(string)
      disabled  = optional(bool)
    }))

    ip_pools = map(object({
      name    = string
      ranges  = list(string)
      comment = optional(string)
    }))

    dhcp_options = map(object({
      name    = string
      code    = number
      value   = string
      force   = optional(bool)
      comment = optional(string)
    }))

    dhcp_servers = map(object({
      name         = string
      interface    = string
      address_pool = optional(string)
      lease_time   = optional(string)
      comment      = optional(string)
      disabled     = optional(bool)
    }))

    dhcp_networks = map(object({
      address    = string
      gateway    = optional(string)
      dns_server = optional(list(string))
      domain     = optional(string)
      comment    = optional(string)
    }))

    dhcp_leases = map(object({
      address     = string
      mac_address = string
      server      = string
      client_id   = optional(string)
      dhcp_option = optional(string)
      comment     = optional(string)
      disabled    = optional(bool)
    }))

    dns = object({
      allow_remote_requests = bool
      servers               = optional(list(string), [])
      use_doh_server        = optional(string, "")
      verify_doh_cert       = optional(bool, false)
      cache_size            = optional(number)
    })

    dns_records = map(object({
      name            = string
      type            = string
      address         = optional(string)
      forward_to      = optional(string)
      match_subdomain = optional(bool)
      ttl             = optional(string)
      comment         = optional(string)
      disabled        = optional(bool)
    }))

    bgp = object({
      instance = object({
        name          = string
        as            = string
        router_id     = string
        routing_table = optional(string, "main")
        comment       = optional(string)
        disabled      = optional(bool, false)
      })
      template = optional(object({
        name                    = string
        as                      = string
        address_families        = optional(string)
        hold_time               = optional(string)
        keepalive_time          = optional(string)
        multihop                = optional(bool)
        routing_table           = optional(string, "main")
        input_filter            = optional(string)
        input_limit_routes_ipv4 = optional(number)
        output_filter_chain     = optional(string)
        comment                 = optional(string)
        disabled                = optional(bool, false)
      }))
      connections = map(object({
        name                    = string
        as                      = string
        instance                = string
        templates               = optional(list(string))
        address_families        = optional(string)
        connect                 = optional(bool)
        listen                  = optional(bool)
        hold_time               = optional(string)
        keepalive_time          = optional(string)
        multihop                = optional(bool)
        routing_table           = optional(string, "main")
        local_address           = string
        local_port              = optional(number, 179)
        local_role              = string
        remote_address          = string
        remote_as               = string
        input_filter            = optional(string)
        input_limit_routes_ipv4 = optional(number)
        output_filter_chain     = optional(string)
        comment                 = optional(string)
        disabled                = optional(bool, false)
      }))
      filter_rules = list(object({
        rule_id  = string
        chain    = string
        rule     = string
        comment  = optional(string)
        disabled = optional(bool, false)
      }))
    })

    connection_tracking = object({
      udp_timeout = optional(string)
    })

    address_lists = map(object({
      list     = string
      address  = string
      comment  = optional(string)
      disabled = optional(bool)
    }))

    firewall_filter = list(object({
      rule_id              = string
      chain                = string
      action               = string
      comment              = optional(string)
      connection_state     = optional(string)
      connection_nat_state = optional(string)
      protocol             = optional(string)
      src_address          = optional(string)
      src_address_list     = optional(string)
      dst_address          = optional(string)
      dst_address_list     = optional(string)
      src_port             = optional(string)
      dst_port             = optional(string)
      in_interface         = optional(string)
      in_interface_list    = optional(string)
      out_interface        = optional(string)
      out_interface_list   = optional(string)
      jump_target          = optional(string)
      hw_offload           = optional(bool)
      disabled             = optional(bool)
    }))

    firewall_nat = list(object({
      rule_id            = string
      chain              = string
      action             = string
      comment            = optional(string)
      protocol           = optional(string)
      src_address        = optional(string)
      src_address_list   = optional(string)
      dst_address        = optional(string)
      dst_address_list   = optional(string)
      dst_address_type   = optional(string)
      dst_port           = optional(string)
      in_interface       = optional(string)
      in_interface_list  = optional(string)
      out_interface      = optional(string)
      out_interface_list = optional(string)
      to_addresses       = optional(string)
      to_ports           = optional(string)
      disabled           = optional(bool)
    }))

    firewall_mangle = list(object({
      rule_id             = string
      chain               = string
      action              = string
      comment             = optional(string)
      connection_state    = optional(string)
      connection_mark     = optional(string)
      new_connection_mark = optional(string)
      new_packet_mark     = optional(string)
      passthrough         = optional(bool)
      protocol            = optional(string)
      in_interface        = optional(string)
      in_interface_list   = optional(string)
      out_interface       = optional(string)
      out_interface_list  = optional(string)
      disabled            = optional(bool)
    }))

    ipv6_settings = object({
      disable_ipv6                 = optional(bool)
      forward                      = optional(bool)
      accept_router_advertisements = optional(string)
    })

    ipv6_dhcp_clients = map(object({
      interface          = string
      request            = list(string)
      pool_name          = optional(string)
      pool_prefix_length = optional(number)
      prefix_hint        = optional(string)
      add_default_route  = optional(bool)
      use_peer_dns       = optional(bool)
      rapid_commit       = optional(bool)
      comment            = optional(string)
      disabled           = optional(bool)
    }))

    ipv6_addresses = map(object({
      interface = string
      from_pool = optional(string)
      address   = optional(string)
      advertise = optional(bool)
      eui_64    = optional(bool)
      comment   = optional(string)
      disabled  = optional(bool)
    }))

    ipv6_nd = map(object({
      interface                     = string
      advertise_dns                 = optional(bool)
      managed_address_configuration = optional(bool)
      other_configuration           = optional(bool)
      ra_interval                   = optional(string)
      ra_lifetime                   = optional(string)
      mtu                           = optional(number)
      comment                       = optional(string)
      disabled                      = optional(bool)
    }))

    ipv6_firewall_filter = list(object({
      rule_id            = string
      chain              = string
      action             = string
      comment            = optional(string)
      connection_state   = optional(string)
      protocol           = optional(string)
      src_address        = optional(string)
      dst_address        = optional(string)
      src_port           = optional(string)
      dst_port           = optional(string)
      in_interface       = optional(string)
      in_interface_list  = optional(string)
      out_interface      = optional(string)
      out_interface_list = optional(string)
      jump_target        = optional(string)
      disabled           = optional(bool)
    }))

    ipv6_firewall_mangle = optional(list(object({
      rule_id             = string
      chain               = string
      action              = string
      comment             = optional(string)
      connection_state    = optional(string)
      connection_mark     = optional(string)
      new_connection_mark = optional(string)
      new_packet_mark     = optional(string)
      passthrough         = optional(bool)
      protocol            = optional(string)
      in_interface        = optional(string)
      in_interface_list   = optional(string)
      out_interface       = optional(string)
      out_interface_list  = optional(string)
      disabled            = optional(bool)
    })), [])

    queue_types = map(object({
      name                 = string
      kind                 = string
      cake_ack_filter      = optional(string)
      cake_atm             = optional(string)
      cake_bandwidth       = optional(number)
      cake_diffserv        = optional(string)
      cake_flowmode        = optional(string)
      cake_memlimit        = optional(number)
      cake_mpu             = optional(number)
      cake_nat             = optional(bool)
      cake_overhead        = optional(number)
      cake_overhead_scheme = optional(string)
      cake_rtt             = optional(string)
      cake_rtt_scheme      = optional(string)
      cake_wash            = optional(bool)
      fq_codel_ecn         = optional(bool)
      fq_codel_flows       = optional(number)
      fq_codel_interval    = optional(string)
      fq_codel_limit       = optional(number)
      fq_codel_memlimit    = optional(number)
      fq_codel_quantum     = optional(number)
      fq_codel_target      = optional(string)
    }))

    queue_trees = map(object({
      name        = string
      parent      = string
      queue       = string
      max_limit   = optional(string)
      limit_at    = optional(string)
      packet_mark = optional(list(string))
      priority    = optional(number)
      bucket_size = optional(string)
      comment     = optional(string)
      disabled    = optional(bool)
    }))

    services = map(object({
      numbers     = string
      port        = number
      address     = optional(string)
      certificate = optional(string)
      tls_version = optional(string)
      disabled    = bool
    }))

    ip_settings = object({
      ip_forward     = optional(bool)
      send_redirects = optional(bool)
      rp_filter      = optional(string)
      tcp_syncookies = optional(bool)
    })

    ip_cloud = object({
      ddns_enabled = optional(string)
      update_time  = optional(string)
    })

    ntp_client = object({
      enabled = bool
      servers = optional(list(string), [])
    })

    bandwidth_server_enabled = bool
    neighbor_discovery_list  = string
    mac_server_list          = string
    mac_winbox_list          = string
    mac_ping_enabled         = bool
    show_note_at_login       = bool
    rps_interfaces           = optional(list(string), [])
  })
}
