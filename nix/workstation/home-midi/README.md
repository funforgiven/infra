# RØDECaster home controls

Two SMART pads trigger room lighting and HVAC airflow Home Assistant webhooks from the workstation.
Configure each pad as **MIDI → Custom → Control Change**, **channel 16**,
**value 127**, **On only**:

| Pad label | CC | Action |
| --- | --- | --- |
| Room light | 106 | Toggle the configured room light entity |
| HVAC airflow | 107 | Alternate vertical airflow mode |

See RØDE's [SMART pad MIDI instructions](https://help.rode.com/hc/en-us/articles/8565481010063-MIDI-Triggers-for-R%C3%98DECaster-Pro-II-Duo).
CC 102, 104, and 105 remain assigned to the existing audio-routing pads.
Concrete action names and Home Assistant entity automations are configured in `infra-private`.

## Runtime

`funforgiven-home-midi.service` starts with the graphical session and subscribes
to the Duo's named ALSA MIDI input. It reconnects after USB unplug/replug. This
requires the Duo to be connected to the running PC session.

The audio-routing listener runs independently. Home commands do not inspect
window focus or need active audio. Only positive control-change messages on
channel 16 for the configured CCs are accepted; releases and other pads are ignored.
Duplicate presses are debounced independently per action. Queued commands expire
after 3 seconds, and failed HTTP requests are never retried automatically because
a toggle may already have happened.

```sh
systemctl --user status funforgiven-home-midi
journalctl --user -u funforgiven-home-midi -n 30
funforgiven-home-midi trigger room-light --dry-run
funforgiven-home-midi trigger room-airflow --dry-run
```

## Credentials and recovery

Two random webhook capabilities are SOPS encrypted in
`infra-private/secrets/workstation/home-assistant-midi.yaml`. The host deploys
the JSON value at `/run/secrets/home-assistant-midi-webhooks`, owned by the user
with mode `0400`. systemd passes it using `LoadCredential`; no secret appears in
command arguments or plaintext in the Nix store.

The HA automations accept only local POST requests over the existing HTTPS
endpoint. Their target entities/actions are fixed; incoming payloads cannot
select another service. The desktop receives no general-purpose HA control
token. TLS certificate validation remains enabled and redirects are refused.
See [HA webhook documentation](https://www.home-assistant.io/docs/automation/trigger/#webhook-trigger).

Recovery templates and their installer live in
`infra-private/cluster/apps/home-automation/`.

## Verification

```sh
nix build .#checks.x86_64-linux.home-midi .#checks.x86_64-linux.audio-midi
```
