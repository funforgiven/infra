# ZITADEL notification mail

ZITADEL uses an active instance email provider backed by Resend. The sender is `accounts@example.invalid`, with `resend` as the SMTP user and STARTTLS on `smtp.resend.com:587`. The provider uses a send-only credential scoped to the verified `example.invalid` domain. The recovery copy is held in [SOPS](../../../../secrets/workstation/zitadel-smtp.sops.yaml). [Resend SMTP setup](https://resend.com/docs/send-with-smtp)

ZITADEL stores the active configuration in its database. After recovery, check the current provider before recreating it. On rotation, create and verify STARTTLS with the replacement Resend key before updating the active provider and its encrypted recovery copy. For Sroster onboarding, create a human user in the Homelab organization and send a native invitation for the player to set a password. Grant no infrastructure memberships for Sroster use. [ZITADEL invitations](https://help.zitadel.com/how-to-invite-a-user-to-an-organization)
