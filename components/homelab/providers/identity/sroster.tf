# Sroster checks the user's resource-owner organization in the verified ID token.
# Players are provisioned in the existing organization and need no Infrastructure role.
resource "zitadel_project" "sroster" {
  org_id = local.org_id
  name   = "Sroster"
}

resource "zitadel_application_oidc" "sroster_development" {
  org_id                      = local.org_id
  project_id                  = zitadel_project.sroster.id
  name                        = "Sroster local development"
  redirect_uris               = ["http://localhost:8000/auth/callback"]
  response_types              = ["OIDC_RESPONSE_TYPE_CODE"]
  grant_types                 = ["OIDC_GRANT_TYPE_AUTHORIZATION_CODE"]
  app_type                    = "OIDC_APP_TYPE_WEB"
  auth_method_type            = "OIDC_AUTH_METHOD_TYPE_BASIC"
  version                     = "OIDC_VERSION_1_0"
  access_token_type           = "OIDC_TOKEN_TYPE_BEARER"
  id_token_userinfo_assertion = true
  dev_mode                    = true
}

output "sroster_development_client_id" {
  value     = zitadel_application_oidc.sroster_development.client_id
  sensitive = true
}

output "sroster_development_client_secret" {
  value     = zitadel_application_oidc.sroster_development.client_secret
  sensitive = true
}
