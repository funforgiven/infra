# Sroster checks the user's resource-owner organization in the verified ID token.
# Players are provisioned in the existing organization and need no Infrastructure role.
# Keep the initial project and its clients tracked until a project administrator retires them.
resource "zitadel_project" "sroster" {
  org_id = local.org_id
  name   = "Sroster"
}

# An ID token includes the clients in its project. Use separate projects to
# keep the development and production token audiences disjoint.
resource "zitadel_project" "sroster_local" {
  org_id = local.org_id
  name   = "Sroster development"
}

resource "zitadel_project" "sroster_production" {
  org_id = local.org_id
  name   = "Sroster production"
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

resource "zitadel_application_oidc" "sroster_local" {
  org_id                      = local.org_id
  project_id                  = zitadel_project.sroster_local.id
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

resource "zitadel_application_oidc" "sroster_production" {
  org_id                      = local.org_id
  project_id                  = zitadel_project.sroster.id
  name                        = "Sroster production"
  redirect_uris               = ["https://sroster.example.invalid/auth/callback"]
  response_types              = ["OIDC_RESPONSE_TYPE_CODE"]
  grant_types                 = ["OIDC_GRANT_TYPE_AUTHORIZATION_CODE"]
  app_type                    = "OIDC_APP_TYPE_WEB"
  auth_method_type            = "OIDC_AUTH_METHOD_TYPE_BASIC"
  version                     = "OIDC_VERSION_1_0"
  access_token_type           = "OIDC_TOKEN_TYPE_BEARER"
  id_token_userinfo_assertion = true
  dev_mode                    = false
}

resource "zitadel_application_oidc" "sroster_public" {
  org_id                      = local.org_id
  project_id                  = zitadel_project.sroster_production.id
  name                        = "Sroster production"
  redirect_uris               = ["https://sroster.example.invalid/auth/callback"]
  response_types              = ["OIDC_RESPONSE_TYPE_CODE"]
  grant_types                 = ["OIDC_GRANT_TYPE_AUTHORIZATION_CODE"]
  app_type                    = "OIDC_APP_TYPE_WEB"
  auth_method_type            = "OIDC_AUTH_METHOD_TYPE_BASIC"
  version                     = "OIDC_VERSION_1_0"
  access_token_type           = "OIDC_TOKEN_TYPE_BEARER"
  id_token_userinfo_assertion = true
  dev_mode                    = false
}

output "sroster_development_client_id" {
  value     = zitadel_application_oidc.sroster_local.client_id
  sensitive = true
}

output "sroster_development_client_secret" {
  value     = zitadel_application_oidc.sroster_local.client_secret
  sensitive = true
}

output "sroster_development_project_id" {
  value = zitadel_project.sroster_local.id
}

output "sroster_production_client_id" {
  value     = zitadel_application_oidc.sroster_public.client_id
  sensitive = true
}

output "sroster_production_client_secret" {
  value     = zitadel_application_oidc.sroster_public.client_secret
  sensitive = true
}

output "sroster_production_project_id" {
  value = zitadel_project.sroster_production.id
}

output "sroster_org_id" {
  value = local.org_id
}
