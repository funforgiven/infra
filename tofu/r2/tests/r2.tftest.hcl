mock_provider "cloudflare" {
  mock_data "cloudflare_account_api_token_permission_groups_list" {
    defaults = {
      result = [
        {
          id     = "6a018a9f2fc74eb6b293b0c548f38b39"
          name   = "Workers R2 Storage Bucket Item Read"
          scopes = ["com.cloudflare.edge.r2.bucket"]
        },
        {
          id     = "2efd5506f9c8494dacb1fa10a3e7d5b6"
          name   = "Workers R2 Storage Bucket Item Write"
          scopes = ["com.cloudflare.edge.r2.bucket"]
        },
      ]
    }
  }
}

variables {
  state_encryption_passphrase = "test-only-passphrase-at-least-32-chars!"
  account_id                  = "0123456789abcdef0123456789abcdef"
  bucket_prefix               = "homelab-test"
  location                    = "weur"
}

run "creates_isolated_buckets_and_scoped_tokens" {
  command = plan

  assert {
    condition     = length(cloudflare_r2_bucket.storage) == 7
    error_message = "Expected 7 isolated R2 buckets."
  }

  assert {
    condition     = cloudflare_r2_bucket.storage["tofu-state"].name == "homelab-test-tofu-state"
    error_message = "Unexpected tofu-state bucket name."
  }

  assert {
    condition = length(cloudflare_account_token.bucket) == 9 && alltrue([
      for bucket in ["homelab-zitadel", "homelab-netbird"] :
      jsondecode(cloudflare_account_token.bucket["${bucket}-reader"].policies[0].resources) == {
        "com.cloudflare.edge.r2.bucket.${var.account_id}_default_${var.bucket_prefix}-${bucket}" = "*"
      } &&
      contains(keys(output.homelab_credentials), "${bucket}-reader") &&
      length(cloudflare_account_token.bucket["${bucket}-reader"].policies) == 1 &&
      [for g in cloudflare_account_token.bucket["${bucket}-reader"].policies[0].permission_groups : g.id] == ["6a018a9f2fc74eb6b293b0c548f38b39"]
    ])
    error_message = "Each PostgreSQL restore token must only have Item Read on its own bucket."
  }

  assert {
    condition = alltrue([
      for k in ["homelab-zitadel-writer", "homelab-netbird", "mail-backups"] :
      toset([for g in cloudflare_account_token.bucket[k].policies[0].permission_groups : g.id]) == toset(["6a018a9f2fc74eb6b293b0c548f38b39", "2efd5506f9c8494dacb1fa10a3e7d5b6"])
    ])
    error_message = "Backup writers must retain read and write access."
  }

  assert {
    condition     = !contains(keys(output.homelab_credentials), "tofu-state") && !contains(keys(output.homelab_credentials), "mail-backups")
    error_message = "homelab_credentials must exclude tfstate and mail-backups tokens."
  }
}
