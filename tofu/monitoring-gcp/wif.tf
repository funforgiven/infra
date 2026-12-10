variable "github_repository" {
  description = "GitHub owner/repo allowed to authenticate via Workload Identity Federation (empty disables WIF)"
  type        = string
  default     = ""
}

resource "google_iam_workload_identity_pool" "github_actions" {
  count                     = var.github_repository != "" ? 1 : 0
  workload_identity_pool_id = "github-actions"
  display_name              = "GitHub Actions"
  description               = "OIDC Workload Identity Pool for external OpenTofu automation"
  depends_on                = [google_project_service.monitoring]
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

resource "google_service_account" "github_actions" {
  count        = var.github_repository != "" ? 1 : 0
  account_id   = "github-actions-tofu"
  display_name = "GitHub Actions OpenTofu (monitoring)"
  description  = "Keyless WIF service account for tofu/monitoring-gcp"
  depends_on   = [google_project_service.monitoring]
}

resource "google_service_account_iam_member" "github_actions_wif" {
  count              = var.github_repository != "" ? 1 : 0
  service_account_id = google_service_account.github_actions[0].name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github_actions[0].name}/attribute.repository/${var.github_repository}"
}

resource "google_project_iam_member" "github_actions" {
  for_each = var.github_repository != "" ? toset([
    "roles/iam.serviceAccountAdmin",
    "roles/iam.workloadIdentityPoolAdmin",
    "roles/monitoring.editor",
    "roles/resourcemanager.projectIamAdmin",
    "roles/serviceusage.serviceUsageAdmin",
    "roles/viewer",
  ]) : toset([])
  project = var.project_id
  role    = each.key
  member  = google_service_account.github_actions[0].member
}

resource "google_billing_account_iam_member" "github_actions_billing" {
  for_each = var.github_repository != "" ? toset([
    "roles/billing.costsManager",
    "roles/billing.viewer",
  ]) : toset([])
  billing_account_id = data.google_project.monitoring.billing_account
  role               = each.key
  member             = google_service_account.github_actions[0].member
}

output "github_actions_wif_provider" {
  value = var.github_repository != "" ? google_iam_workload_identity_pool_provider.github[0].name : null
}

output "github_actions_service_account" {
  value = var.github_repository != "" ? google_service_account.github_actions[0].email : null
}
