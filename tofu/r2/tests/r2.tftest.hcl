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
    condition     = length(cloudflare_account_token.bucket) == 8
    error_message = "Expected 8 scoped per-bucket R2 tokens."
  }

  assert {
    condition     = length(cloudflare_account_token.bucket["homelab-zitadel-reader"].policies[0].permission_groups) == 1
    error_message = "ZITADEL reader token must only carry read permission."
  }

  assert {
    condition     = cloudflare_account_token.bucket["homelab-zitadel-reader"].policies[0].permission_groups[0].id == "6a018a9f2fc74eb6b293b0c548f38b39"
    error_message = "ZITADEL reader token must use Workers R2 Storage Bucket Item Read."
  }

  assert {
    condition     = length(cloudflare_account_token.bucket["mail-backups"].policies[0].permission_groups) == 2
    error_message = "Write tokens must carry read and write bucket permissions."
  }

  assert {
    condition     = !contains(keys(output.homelab_credentials), "tofu-state") && !contains(keys(output.homelab_credentials), "mail-backups")
    error_message = "homelab_credentials must exclude tfstate and mail-backups tokens."
  }
}
