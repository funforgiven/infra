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
    condition = toset(keys(cloudflare_account_token.bucket)) == toset([
      "tofu-state", "mail-backups", "homelab-velero", "homelab-etcd", "homelab-unifi",
      "homelab-zitadel-reader", "homelab-zitadel-writer", "homelab-netbird-reader", "homelab-netbird",
      "homelab-streaming-reader", "homelab-streaming-writer",
    ])
    error_message = "The plan must contain exactly the approved state, mail, backup and recovery credentials."
  }

  assert {
    condition = toset(keys(cloudflare_r2_bucket.storage)) == toset([
      for key in keys(cloudflare_account_token.bucket) : trimsuffix(key, "-writer") if !endswith(key, "-reader")
      ]) && alltrue([
      for key, bucket in cloudflare_r2_bucket.storage : bucket.name == "${var.bucket_prefix}-${key}"
    ])
    error_message = "Each writer must have its own named bucket."
  }

  assert {
    condition = alltrue([
      for key, token in cloudflare_account_token.bucket :
      length(token.policies) == 1 && token.policies[0].effect == "allow" &&
      jsondecode(token.policies[0].resources) == {
        "com.cloudflare.edge.r2.bucket.${var.account_id}_default_${var.bucket_prefix}-${trimsuffix(trimsuffix(key, "-writer"), "-reader")}" = "*"
      } &&
      toset([for g in token.policies[0].permission_groups : g.id]) == (endswith(key, "-reader") ?
        toset(["6a018a9f2fc74eb6b293b0c548f38b39"]) :
        toset(["6a018a9f2fc74eb6b293b0c548f38b39", "2efd5506f9c8494dacb1fa10a3e7d5b6"])
      )
    ])
    error_message = "Tokens must be confined to their own bucket and restore readers must never write."
  }

  assert {
    condition = toset(keys(output.homelab_credentials)) == toset([
      for key in keys(cloudflare_account_token.bucket) : key if startswith(key, "homelab-")
    ])
    error_message = "Only homelab credentials belong in the cluster."
  }
}
