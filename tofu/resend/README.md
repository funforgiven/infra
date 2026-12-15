# Outbound mail

[This root](main.tf) manages domain-scoped sending access for the Stalwart
relay and Alertmanager. The private workflow delivers the former through
Secret Manager and the latter through a SOPS change. Pocket ID's SMTP
credential is separate. Keep the independent mail canary working too.

Review generation changes carefully. `create_before_destroy` orders the
provider operations but cannot wait for a downstream rollout. Test a
parallel credential and the receiving mailbox before revoking the old key.
