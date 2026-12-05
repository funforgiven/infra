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

The browser’s `GET /api/party` returns the current roster. The web listener serves only that read API, static files and a health check. A separate ingestion listener accepts `POST /v1/report` with an `X-Stats-Key` header matching `PHBOT_STATS_KEY`. Terminate HTTPS at your reverse proxy. Route viewer traffic to port 8080 and publisher traffic to port 8081. Only give viewer access to trusted users through a private network or authenticated reverse proxy.

The readout includes HP, MP, level progress, XP/min, equipment, masteries, buffs, nearby monsters and supplies. XP rate appears after a minute of reports and covers up to the last five and a half minutes. One-level rollovers use phBot’s own XP threshold. Longer gaps restart the measurement. A character is marked stale after 90 seconds. The process holds the last report for up to 24 hours in memory. A service restart repopulates the view from active clients.

## Homelab deployment

Open https://phbot.fahrican.com on the workstation LAN or from an authorized NetBird device. Both shared gateways terminate HTTPS and route to the same viewer Service. The application and plugin use standard HTTP interfaces and also work behind other reverse proxies. Gorgonzola posts through the private Kubernetes API, using a service account with `create` on the single named ingestion proxy. The dashboard pod has no Kubernetes service-account mount. The enrollment helper derives the ingestion endpoint from the current Kubernetes context and takes the phBot install directory and SSH host from its arguments. It reads the scoped publisher token privately from Kubernetes and restricts the Windows credential directory to the enrolling user and SYSTEM. Enrollment opens a fresh SSH connection, requires a pinned host key, a hybrid key exchange and a 256-bit AEAD cipher. The Windows OpenSSH 9.5 listener on Gorgonzola offered only classical exchanges on 6 December. Before re-enrollment, install a supported hybrid SSH server or enable a supported hybrid exchange on the host, verify its host key from a trusted console, and place that pin in the supplied SSH configuration. Verify the first real report with the new publisher identity before revoking the previous one.
