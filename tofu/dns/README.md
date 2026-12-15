# Service DNS

Review the [records](main.tf) and [public routes](public.tf) alongside the
private deployment inputs. Keep Cloudflare provider tokens outside state.

Set `mail_enabled = false` when pausing mail. The root removes its public
mail A records, publishes Null MX (`0 .`), removes MTA-STS/TLS-reporting records
and changes the apex SPF to `v=spf1 -all`. Private services, Pocket ID, NetBird,
DKIM and Resend verification records remain. Incoming mail will be rejected
while paused; `mail_ipv4_address` may be omitted while paused. On resume,
enable mail with the new IPv4 address only after the restored host is verified.
See the [GCP mail runbook](../../machines/mail-gcp/README.md).

Resend verification records are supplied as `resend_records_json` from the
reviewed enrollment inputs. OpenTofu validates and creates the returned CNAME, MX, and
TXT records; the Resend administration key never enters provider state.

Before accepting a DNS change, review the complete plan and verify:

- the services Gateway still owns `<services-gateway-vip>`;
- private application names resolve to the routed-LAN address;
- mail A, MX, SPF, DKIM, DMARC, and autoconfiguration records match the active
  GCP mail origin; and
- forward and reverse mail DNS agree before enabling or changing the PTR.
