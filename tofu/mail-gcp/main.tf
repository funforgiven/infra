terraform {
  required_version = ">= 1.12.1, < 2.0.0"
  backend "gcs" {
    prefix = "opentofu/mail"
  }

  encryption {
    key_provider "pbkdf2" "state" {
      passphrase = var.state_encryption_passphrase
    }

    method "aes_gcm" "state" {
      keys = key_provider.pbkdf2.state
    }

    method "unencrypted" "migrate" {}

    state {
      method = method.aes_gcm.state
      fallback {
        method = method.unencrypted.migrate
      }
    }

    plan {
      method   = method.aes_gcm.state
      enforced = true
    }
  }

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "= 8.12.0"
    }
  }
}

variable "state_encryption_passphrase" {
  description = "Passphrase (minimum 32 characters) for OpenTofu client-side state and plan encryption"
  type        = string
  sensitive   = true

  validation {
    condition     = length(var.state_encryption_passphrase) >= 32
    error_message = "State encryption passphrase must be at least 32 characters."
  }
}

variable "project_id" {
  type = string
}

variable "alert_email" {
  type        = string
  description = "Operator mailbox outside var.domain for independent delivery of alerts"
  validation {
    condition     = can(regex("^[^@ ]+@[^@ ]+\\.[^@ ]+$", var.alert_email)) && !endswith(lower(var.alert_email), "@${var.domain}")
    error_message = "Use an external notification mailbox that remains available during a mail outage."
  }
}

variable "domain" {
  description = "Primary mail domain"
  type        = string
  default     = "example.invalid"
}

variable "owner" {
  description = "Primary mailbox local-part owner"
  type        = string
  default     = "owner"
}

variable "vpc_subnet_cidr" {
  description = "Private VPC subnet CIDR for the mail VM"
  type        = string
  default     = "198.19.91.0/28"
}

variable "enable_runtime" {
  description = "Start Stalwart after the database, blobs and runtime secrets have been migrated"
  type        = bool
  default     = false
}

variable "monitor_delivery" {
  description = "Enable public checks and the delivery canary once Cloudflare publishes the live MX"
  type        = bool
  default     = false
  validation {
    condition     = !var.monitor_delivery || var.enable_runtime
    error_message = "Delivery checks require the running mail service."
  }
}

variable "nixos_image" {
  description = "Immutable NixOS GCE image self-link or family for the Stalwart VM"
  type        = string
  default     = ""
}

locals {
  region = "europe-west1"
  zone   = "europe-west1-b"
}

provider "google" {
  billing_project       = var.project_id
  user_project_override = true
  project               = var.project_id
  region                = local.region
  zone                  = local.zone
}

resource "google_project_service" "mail" {
  for_each = toset([
    "compute.googleapis.com", "iam.googleapis.com", "iamcredentials.googleapis.com", "iap.googleapis.com",
    "logging.googleapis.com", "monitoring.googleapis.com", "oslogin.googleapis.com", "secretmanager.googleapis.com",
    "servicenetworking.googleapis.com", "sqladmin.googleapis.com", "storage.googleapis.com", "sts.googleapis.com",
  ])
  service            = each.key
  disable_on_destroy = false
}

resource "google_compute_network" "mail" {
  name                    = "mail"
  auto_create_subnetworks = false
  depends_on              = [google_project_service.mail]
}

resource "google_compute_subnetwork" "mail" {
  name                     = "mail"
  network                  = google_compute_network.mail.id
  ip_cidr_range            = var.vpc_subnet_cidr
  private_ip_google_access = true
}

resource "google_compute_global_address" "sql" {
  name          = "mail-private-services"
  purpose       = "VPC_PEERING"
  address_type  = "INTERNAL"
  prefix_length = 24
  network       = google_compute_network.mail.id
}

resource "google_service_networking_connection" "sql" {
  network                 = google_compute_network.mail.id
  service                 = "servicenetworking.googleapis.com"
  reserved_peering_ranges = [google_compute_global_address.sql.name]
}

resource "google_compute_address" "mail" {
  name       = "mail"
  depends_on = [google_project_service.mail]
}

resource "google_service_account" "vm" {
  account_id   = "mail-runtime"
  display_name = "Stalwart VM"
  depends_on   = [google_project_service.mail]
}

resource "google_service_account" "blobs" {
  account_id   = "mail-blobs"
  display_name = "Stalwart GCS interoperable storage"
  depends_on   = [google_project_service.mail]
}

resource "google_project_iam_member" "vm" {
  for_each = toset(["roles/cloudsql.client", "roles/cloudsql.instanceUser", "roles/logging.logWriter", "roles/monitoring.metricWriter"])
  project  = var.project_id
  role     = each.key
  member   = google_service_account.vm.member
}

resource "google_compute_firewall" "mail" {
  name                    = "mail-public"
  network                 = google_compute_network.mail.name
  source_ranges           = ["0.0.0.0/0"]
  target_service_accounts = [google_service_account.vm.email]
  allow {
    protocol = "tcp"
    ports    = ["25", "443"]
  }
}

resource "google_compute_firewall" "iap" {
  name                    = "mail-iap-ssh"
  network                 = google_compute_network.mail.name
  source_ranges           = ["35.235.240.0/20"]
  target_service_accounts = [google_service_account.vm.email]
  allow {
    protocol = "tcp"
    ports    = ["22"]
  }
}

resource "google_compute_instance" "mail" {
  name         = "stalwart"
  machine_type = "e2-micro"
  zone         = local.zone

  boot_disk {
    auto_delete = true
    initialize_params {
      image = var.nixos_image != "" ? var.nixos_image : "projects/${var.project_id}/global/images/family/nixos-mail-gcp"
      type  = "pd-standard"
      size  = 20
    }
  }
  network_interface {
    subnetwork = google_compute_subnetwork.mail.id
    access_config {
      nat_ip = google_compute_address.mail.address
    }
  }
  service_account {
    email  = google_service_account.vm.email
    scopes = ["cloud-platform"]
  }
  shielded_instance_config {
    enable_secure_boot          = false
    enable_vtpm                 = true
    enable_integrity_monitoring = true
  }
  metadata = {
    enable-oslogin         = "TRUE"
    block-project-ssh-keys = "TRUE"
    mail-project           = var.project_id
    mail-domain            = var.domain
    mail-owner             = var.owner
    mail-sql               = google_sql_database_instance.mail.connection_name
    mail-db-user           = google_sql_user.mail.name
    mail-bucket            = google_storage_bucket.blobs.name
    mail-runtime           = tostring(var.enable_runtime)
    mail-monitor           = tostring(var.monitor_delivery)
  }
  depends_on = [google_project_iam_member.vm, google_secret_manager_secret_iam_member.vm, google_sql_database.mail]
}

output "ipv4_address" {
  value = google_compute_address.mail.address
}
output "blob_bucket" {
  value = google_storage_bucket.blobs.name
}
output "image_bucket" {
  value = google_storage_bucket.images.name
}
output "sql_user" {
  value = google_sql_user.mail.name
}
