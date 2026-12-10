variable "github_repository" {
  description = "GitHub owner/repo allowed to authenticate via Workload Identity Federation (empty disables WIF)"
  type        = string
  default     = ""
}

variable "state_bucket" {
  description = "Existing GCS bucket storing tofu/mail-gcp state (granted to github-actions-mail-tofu when set)"
  type        = string
  default     = ""
}

resource "google_iam_workload_identity_pool" "github_actions" {
  count                     = var.github_repository != "" ? 1 : 0
  workload_identity_pool_id = "github-actions"
  display_name              = "GitHub Actions"
  description               = "OIDC Workload Identity Pool for external mail-gcp OpenTofu automation"
  depends_on                = [google_project_service.mail]
}

resource "google_iam_workload_identity_pool_provider" "github" {
  count                              = var.github_repository != "" ? 1 : 0
  workload_identity_pool_id          = google_iam_workload_identity_pool.github_actions[0].workload_identity_pool_id
  workload_identity_pool_provider_id = "github"
  display_name                       = "GitHub OIDC"
  attribute_mapping = {
    "google.subject"       = "assertion.sub"
    "attribute.actor"      = "assertion.actor"
    "attribute.repository" = "assertion.repository"
    "attribute.ref"        = "assertion.ref"
  }
  attribute_condition = "assertion.repository == '${var.github_repository}'"
  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account" "github_actions_tofu" {
  count        = var.github_repository != "" ? 1 : 0
  account_id   = "github-actions-mail-tofu"
  display_name = "GitHub Actions OpenTofu (mail-gcp)"
  description  = "Keyless WIF service account for tofu/mail-gcp"
  depends_on   = [google_project_service.mail]
}

resource "google_service_account_iam_member" "github_actions_tofu_wif" {
  count              = var.github_repository != "" ? 1 : 0
  service_account_id = google_service_account.github_actions_tofu[0].name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github_actions[0].name}/attribute.repository/${var.github_repository}"
}

resource "google_project_iam_member" "github_actions_tofu" {
  for_each = var.github_repository != "" ? toset([
    "roles/cloudsql.admin",
    "roles/compute.admin",
    "roles/iam.serviceAccountAdmin",
    "roles/iam.serviceAccountUser",
    "roles/iam.workloadIdentityPoolAdmin",
    "roles/monitoring.editor",
    "roles/resourcemanager.projectIamAdmin",
    "roles/secretmanager.admin",
    "roles/servicenetworking.networksAdmin",
    "roles/serviceusage.serviceUsageAdmin",
    "roles/storage.admin",
    "roles/viewer",
  ]) : toset([])
  project = var.project_id
  role    = each.key
  member  = google_service_account.github_actions_tofu[0].member
}

resource "google_storage_bucket_iam_member" "github_actions_tofu_state" {
  count  = var.github_repository != "" && var.state_bucket != "" ? 1 : 0
  bucket = var.state_bucket
  role   = "roles/storage.objectAdmin"
  member = google_service_account.github_actions_tofu[0].member
}

resource "google_billing_account_iam_member" "github_actions_tofu_billing" {
  for_each = var.github_repository != "" ? toset([
    "roles/billing.costsManager",
    "roles/billing.viewer",
  ]) : toset([])
  billing_account_id = data.google_project.mail.billing_account
  role               = each.key
  member             = google_service_account.github_actions_tofu[0].member
}

# Narrowly-scoped WIF service account for tofu/r2 and tofu/resend to push ONLY
# mail-backup and mail-resend secret versions without access to other mail secrets or infra.
resource "google_service_account" "github_actions_secrets" {
  count        = var.github_repository != "" ? 1 : 0
  account_id   = "github-actions-mail-secrets"
  display_name = "GitHub Actions mail secret updater"
  description  = "Narrowly scoped writer for mail-backup and mail-resend Secret Manager versions"
  depends_on   = [google_project_service.mail]
}

resource "google_service_account_iam_member" "github_actions_secrets_wif" {
  count              = var.github_repository != "" ? 1 : 0
  service_account_id = google_service_account.github_actions_secrets[0].name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github_actions[0].name}/attribute.repository/${var.github_repository}"
}

resource "google_secret_manager_secret_iam_member" "github_actions_secrets_adder" {
  for_each  = var.github_repository != "" ? toset(["backup", "resend"]) : toset([])
  secret_id = google_secret_manager_secret.runtime[each.key].id
  role      = "roles/secretmanager.secretVersionManager"
  member    = google_service_account.github_actions_secrets[0].member
}

resource "google_secret_manager_secret_iam_member" "github_actions_secrets_accessor" {
  for_each  = var.github_repository != "" ? toset(["backup", "resend"]) : toset([])
  secret_id = google_secret_manager_secret.runtime[each.key].id
  role      = "roles/secretmanager.secretAccessor"
  member    = google_service_account.github_actions_secrets[0].member
}

output "github_actions_wif_provider" {
  value = var.github_repository != "" ? google_iam_workload_identity_pool_provider.github[0].name : null
}

output "github_actions_mail_tofu_sa" {
  value = var.github_repository != "" ? google_service_account.github_actions_tofu[0].email : null
}

output "github_actions_mail_secrets_sa" {
  value = var.github_repository != "" ? google_service_account.github_actions_secrets[0].email : null
}
