mock_provider "resend" {
  mock_resource "resend_domain" {
    defaults = {
      id     = "11111111-2222-3333-4444-555555555555"
      status = "verified"
    }
  }
}

mock_provider "google" {}

variables {
  state_encryption_passphrase = "test-only-passphrase-at-least-32-chars!"
  domain                      = "example.invalid"
  region                      = "eu-west-1"
  key_prefix                  = "homelab"
  mail_gcp_project_id         = "test-mail-12345"
}

run "creates_domain_scoped_sending_keys_and_mail_secret" {
  command = plan

  assert {
    condition     = resend_api_key.stalwart.permission == "sending_access" && resend_api_key.alertmanager.permission == "sending_access"
    error_message = "Resend service keys must be scoped strictly to sending_access."
  }

  assert {
    condition     = length(google_secret_manager_secret_version.mail_resend) == 1
    error_message = "Stalwart Resend key must write a Secret Manager version when mail_gcp_project_id is configured."
  }
}
