# phBot party monitor

A standalone, read-only web app. Each phBot process reports its own character to a configurable HTTPS endpoint every 20 seconds. The roster uses the server and character name reported by phBot. It accepts new characters automatically and distinguishes identical names on different servers.

## Install the plugin on another phBot

1. Copy `PartyStats.py` to the phBot `Plugins` directory. Place `PartyStats.json` in the directory returned by phBot’s `get_config_dir()` (normally `Config`).
2. Configure the receiver and a private token file. Relative file paths resolve from the configuration directory. Give the phBot user read access to the token. Add `ca_file` when using a private CA. `kubernetes_proxy` defaults to false and is only needed when using the Kubernetes API service proxy.

```json
{
  "endpoint": "https://stats.example.org/v1/report",
  "token_file": "publisher.token"
}
```

3. Reload the plugins in phBot. The character appears after the next report. The plugin reads gameplay fields on the phBot event loop, performs HTTPS on a background thread, and ignores the response body. It does not accept commands.

## Web service

The browser’s `GET /api/party` returns the current roster. The web listener serves only that read API, static files and a health check. A separate ingestion listener accepts `POST /v1/report`. The portable legacy client sends `X-Stats-Key` matching `PHBOT_STATS_KEY`. The managed Windows client signs the exact request bytes with HMAC-SHA-256 using `PHBOT_STATS_PROOF_KEY`. The private roster returns the server-assigned `publisher_auth` value with each character, so operators can track the rotation. Terminate HTTPS at your reverse proxy. Route viewer traffic to port 8080 and publisher traffic to port 8081. Only give viewer access to trusted users through a private network or authenticated reverse proxy.

The readout includes HP, MP, level progress, XP/min, equipment, masteries, buffs, nearby monsters and supplies. XP rate appears after a minute of reports and covers up to the last five and a half minutes. One-level rollovers use phBot’s own XP threshold. Longer gaps restart the measurement. A character is marked stale after 90 seconds. The process holds the last report for up to 24 hours in memory. A service restart repopulates the view from active clients.

## Homelab deployment

Open https://phbot.example.invalid on the workstation LAN or from an authorized NetBird device. Both shared gateways terminate HTTPS and route to the same viewer Service. The application and plugin use standard HTTP interfaces and also work behind other reverse proxies. the Windows host posts through the private Kubernetes API, using a service account with `create` on the single named ingestion proxy. The dashboard pod has no Kubernetes service-account mount.

### Enroll a managed Windows publisher

The signed-in phBot user owns the installation. Obtain upstream curl-for-Windows x64 8.23.0_11 and verify the archive SHA-256 `95e9a72971c5e84ddf601884abdcc05e7eb6c2507100133283aa79e83c8cb610`. Extract `bin/curl.exe` (SHA-256 `b1766b4450ea20037b35a0fdd9e3e004d13c533227a7c5f7cf9c85ff46cecc85`). Qualification on Windows embedded Python 3.8.10 under Wine exchanged a synthetic report with a TLS 1.3 server restricted to X25519MLKEM768. A server offering only X25519 and a receiver with an untrusted certificate both received zero HTTP requests. Requalify newer curl binaries against both groups and update their pins before distribution. [Upstream Windows releases](https://curl.se/windows/)

For console enrollment, generate a temporary hybrid age identity as the target Windows user (`age-keygen -pq -o publisher-enroll.agekey`) in an ACL-protected directory. Take only its public recipient to the operator workstation. On the workstation run the helper against the intended Kubernetes context.

```sh
python scripts/install-publisher.py --age-recipient "$PUBLIC_PQ_RECIPIENT" \
  --output publisher-enroll.age --curl-exe /path/to/curl.exe --phbot-dir 'C:\phBot'
```

Deliver the encrypted envelope and the signed repository copy of `scripts/install-publisher.ps1` on read-only media. Independently compare the printed envelope digest and the installer digest from the trusted checkout at the physical console. In cmd.exe, decrypt directly into the installer under the same Windows user. Use the actual identity and media paths. After acceptance, delete the temporary recipient identity and its envelope.

```bat
age.exe -d -i "%LOCALAPPDATA%\phBotPartyStats\publisher-enroll.agekey" E:\publisher-enroll.age | powershell.exe -NoProfile -NonInteractive -File E:\install-publisher.ps1
```

For a Windows SSH listener with a pinned composite host key and a provisioned composite user key, substitute `--ssh-config /path/to/pinned-config --host host-alias` for the age and output options. The December 6 the Windows host Windows OpenSSH 9.5 listener offered classical exchanges. Console enrollment preserves the existing Windows account and running phBot sessions. Both enrollment paths keep the new token out of process arguments and restrict its local directory to the enrolling SID and SYSTEM.

Each new plugin instance prefers `Config/PartyStats.pq.json`. The installer uses separate v2 credential and CA files and an absolute, hash-pinned curl executable. The plugin requires TLS 1.3 with X25519MLKEM768, authenticates the API using the supplied private CA, disables redirects and proxies, and fails closed if the strict configuration or transport fails. Existing loaded plugin code continues reading `Config/PartyStats.json`. Reload one instance at a time and check its next report before reloading another.

### Rotate the scoped token

The cluster uses the `legion-publisher-token-v2` Secret for the `legion-publisher` service account. Its single-Service proxy grant is revocable by deleting the Secret and has no automatic expiration. For the v2 path, only the API request’s `Authorization` field contains the bearer. The authenticated API filter removes this field before forwarding to the Service. Ingestion checks for its absence and authenticates `X-Stats-Proof` over the domain-separated raw body. The last API-to-pod HTTP hop still carries the report and its short-lived body proof in plaintext. The existing report timestamp and duplicate handling limit replays. The cluster receiver accepts only the body proof. [Kubernetes authentication filter](https://github.com/kubernetes/kubernetes/blob/v1.36.4/staging/src/k8s.io/apiserver/pkg/endpoints/filters/authentication.go#L79-L83)

For the next rotation, create a separately named Secret and credential file. Stage receiver support for both generations, reload one reporter at a time, and verify that every expected reporter advances on the new generation over several 20-second intervals. Remove the old verifier credential and Secret from Git, let Flux reconcile, and confirm Kubernetes returns 401 for the old bearer while current reports continue. Then remove the retired host credential and config files.
