_: {
  perSystem =
    { pkgs, ... }:
    let
      tofuRoot = ../../tofu/routeros;
      routerosTofu = pkgs.writeShellApplication {
        name = "routeros-tofu";
        runtimeInputs = [
          pkgs.coreutils
          pkgs.curl
          pkgs.dig
          pkgs.jq
          pkgs.opentofu
          pkgs.python3
          pkgs.sops
        ];
        text = ''
                    set -euo pipefail
                    umask 077

                    PRIVATE_ROOT="''${ROUTEROS_PRIVATE_ROOT:-$PWD}"
                    if [ ! -f "$PRIVATE_ROOT/tofu/routeros/routeros.tfvars.json" ] || [ ! -f "$PRIVATE_ROOT/tofu/routeros/backend.hcl" ]; then
                      echo "Run routeros-tofu from infra-private (or set ROUTEROS_PRIVATE_ROOT)." >&2
                      exit 1
                    fi

                    CA_PEM="$PRIVATE_ROOT/tofu/routeros/ca.pem"
                    TFVARS="$PRIVATE_ROOT/tofu/routeros/routeros.tfvars.json"
                    BACKEND_HCL="$PRIVATE_ROOT/tofu/routeros/backend.hcl"
                    export SOPS_AGE_KEY_FILE="''${SOPS_AGE_KEY_FILE:-''${XDG_CONFIG_HOME:-$HOME/.config}/sops/age/recovery-pq.txt}"

                    TD=$(mktemp -d /dev/shm/routeros-tofu.XXXXXX)
                    trap 'rm -rf "$TD"' EXIT

                    # Copy public module into a scratch workdir (or use local ../infra/tofu/routeros when developing).
                    MODULE_SRC="''${ROUTEROS_MODULE_DIR:-${tofuRoot}}"
                    cp -R "$MODULE_SRC" "$TD/module"
                    chmod -R u+w "$TD/module"

                    # Load R2 state credentials, OpenTofu state passphrase, and RouterOS API passwords into /dev/shm.
                    AWS_ACCESS_KEY_ID=$(sops -d --extract '["stringData"]["AWS_ACCESS_KEY_ID"]' "$PRIVATE_ROOT/secrets/homelab/r2-tfstate-credentials.sops.yaml")
                    AWS_SECRET_ACCESS_KEY=$(sops -d --extract '["stringData"]["AWS_SECRET_ACCESS_KEY"]' "$PRIVATE_ROOT/secrets/homelab/r2-tfstate-credentials.sops.yaml")
                    TF_VAR_state_encryption_passphrase=$(sops -d --extract '["stringData"]["passphrase"]' "$PRIVATE_ROOT/secrets/escrow/tofu-state-encryption.yaml")
                    CCR_SECRET_KEY=$(jq -r '.ccr_password_sops_key // "router_tofu_password"' "$TFVARS")
                    CRS_SECRET_KEY=$(jq -r '.crs_password_sops_key // "switch_tofu_password"' "$TFVARS")
                    TF_VAR_ccr_password=$(sops -d --extract "[\"routeros\"][\"$CCR_SECRET_KEY\"]" "$PRIVATE_ROOT/secrets/workstation/routeros.yaml")
                    TF_VAR_crs_password=$(sops -d --extract "[\"routeros\"][\"$CRS_SECRET_KEY\"]" "$PRIVATE_ROOT/secrets/workstation/routeros.yaml")
                    export AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY
                    export TF_VAR_state_encryption_passphrase TF_VAR_ccr_password TF_VAR_crs_password
                    export TF_VAR_ca_certificate="$CA_PEM"

                    CCR_ENDPOINT=$(jq -r '.ccr_endpoint' "$TFVARS")
                    CRS_ENDPOINT=$(jq -r '.crs_endpoint' "$TFVARS")
                    CCR_USER=$(jq -r '.ccr_username // "tofu"' "$TFVARS")
                    CRS_USER=$(jq -r '.crs_username // "tofu"' "$TFVARS")
                    CCR_HOST=$(printf '%s' "$CCR_ENDPOINT" | sed -E 's|^https://([^/:]+).*|\1|')

                    printf 'user = "%s:%s"\n' "$CCR_USER" "$TF_VAR_ccr_password" > "$TD/ccr.curl"
                    printf 'user = "%s:%s"\n' "$CRS_USER" "$TF_VAR_crs_password" > "$TD/crs.curl"

                    disarm_device() {
                      local name="$1" base="$2" cfg="$3"
                      local ids id
                      ids=$(curl -fsS --max-time 10 --cacert "$CA_PEM" -K "$cfg" "$base/rest/system/scheduler?name=tofu-rollback-timer" | jq -r '.[].".id"' || true)
                      for id in $ids; do
                        curl -fsS --max-time 10 --cacert "$CA_PEM" -K "$cfg" -X DELETE "$base/rest/system/scheduler/$id" >/dev/null
                      done
                      ids=$(curl -fsS --max-time 10 --cacert "$CA_PEM" -K "$cfg" "$base/rest/file?name=tofu-rollback.backup" | jq -r '.[].".id"' || true)
                      for id in $ids; do
                        curl -fsS --max-time 10 --cacert "$CA_PEM" -K "$cfg" -X DELETE "$base/rest/file/$id" >/dev/null
                      done
                      echo "Disarmed rollback timer on $name."
                    }

                    arm_device() {
                      local name="$1" base="$2" cfg="$3" minutes="''${4:-7}"
                      disarm_device "$name" "$base" "$cfg" >/dev/null 2>&1 || true
                      local clock dt start_date start_time bpw payload
                      clock=$(curl -fsS --max-time 10 --cacert "$CA_PEM" -K "$cfg" "$base/rest/system/clock")
                      dt=$(printf '%s' "$clock" | jq -r '"\(.date) \(.time)"')
                      read -r start_date start_time < <(python3 -c '
          import datetime, sys
          t = datetime.datetime.strptime(sys.argv[1], "%Y-%m-%d %H:%M:%S") + datetime.timedelta(minutes=int(sys.argv[2]))
          print(t.strftime("%Y-%m-%d %H:%M:%S"))
          ' "$dt" "$minutes")
                      bpw=$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')

                      jq -n --arg pw "$bpw" '{name:"tofu-rollback","dont-encrypt":"no",password:$pw}' \
                        | curl -fsS --max-time 20 --cacert "$CA_PEM" -K "$cfg" -X POST -H 'Content-Type: application/json' --data-binary @- "$base/rest/system/backup/save" >/dev/null

                      payload=$(jq -n \
                        --arg sd "$start_date" \
                        --arg st "$start_time" \
                        --arg ev "/system backup load name=tofu-rollback password=\"$bpw\"" \
                        '{name:"tofu-rollback-timer","start-date":$sd,"start-time":$st,interval:"0s",policy:"read,write,policy,test,reboot","on-event":$ev}')
                      printf '%s' "$payload" \
                        | curl -fsS --max-time 10 --cacert "$CA_PEM" -K "$cfg" -X PUT -H 'Content-Type: application/json' --data-binary @- "$base/rest/system/scheduler" >/dev/null
                      echo "Armed $minutes-minute dead-man rollback timer on $name ($start_date $start_time device time)."
                    }

                    verify_health() {
                      echo "Verifying post-apply network health..."
                      curl -fsS --max-time 10 --cacert "$CA_PEM" -K "$TD/ccr.curl" "$CCR_ENDPOINT/rest/system/identity" >/dev/null
                      curl -fsS --max-time 10 --cacert "$CA_PEM" -K "$TD/crs.curl" "$CRS_ENDPOINT/rest/system/identity" >/dev/null
                      # Flush CCR DNS cache so stale cached records cannot mask broken DoH/DNS resolution.
                      curl -fsS --max-time 10 --cacert "$CA_PEM" -K "$TD/ccr.curl" -X POST -H 'Content-Type: application/json' -d '{}' "$CCR_ENDPOINT/rest/ip/dns/cache/flush" >/dev/null
                      local dns_ok=0
                      for _ in 1 2 3; do
                        if dig +short +time=4 +tries=1 @"$CCR_HOST" example.com A | grep -qE '^[0-9]+\.' \
                          && dig +short +time=4 +tries=1 @"$CCR_HOST" cloudflare.com A | grep -qE '^[0-9]+\.'; then
                          dns_ok=1
                          break
                        fi
                        sleep 1
                      done
                      if [ "$dns_ok" -ne 1 ]; then
                        echo "ERROR: Uncached external DNS resolution via CCR ($CCR_HOST) failed!" >&2
                        return 1
                      fi
                      curl -fsS --max-time 8 https://1.1.1.1/cdn-cgi/trace >/dev/null
                      local bgp_up
                      bgp_up=$(curl -fsS --max-time 10 --cacert "$CA_PEM" -K "$TD/ccr.curl" "$CCR_ENDPOINT/rest/routing/bgp/session" | jq '[.[] | select(.established == "true")] | length')
                      if [ "$bgp_up" -lt 1 ]; then
                        echo "ERROR: No established Kubernetes BGP sessions on CCR!" >&2
                        return 1
                      fi
                      echo "Health OK: CCR/CRS REST APIs, uncached CCR DNS, WAN HTTPS, and $bgp_up BGP session(s) established."
                    }

                    reconcile_rps() {
                      local mode="$1"
                      local desired current
                      desired=$(jq -c '.ccr.rps_interfaces // []' "$TFVARS")
                      current=$(curl -fsS --max-time 10 --cacert "$CA_PEM" -K "$TD/ccr.curl" "$CCR_ENDPOINT/rest/system/resource/irq/rps" 2>/dev/null || echo '[]')
                      [ "$current" = '[]' ] && return 0
                      local changes
                      changes=$(jq -r --argjson want "$desired" '
                        .[] |
                        ((.name as $n | $want | index($n) != null) | not | tostring) as $want_disabled |
                        select(.disabled != $want_disabled) |
                        "\(.[".id"])\t\(.name)\t\(.disabled)\t\($want_disabled)"
                      ' <<<"$current")
                      if [ -z "$changes" ]; then
                        return 0
                      fi
                      while IFS=$'\t' read -r id iface cur_dis want_dis; do
                        if [ "$mode" = "plan" ]; then
                          echo "RPS drift on CCR $iface: disabled=$cur_dis -> $want_dis"
                        else
                          curl -fsS --max-time 10 --cacert "$CA_PEM" -K "$TD/ccr.curl" \
                            -X PATCH -H 'Content-Type: application/json' \
                            -d "{\"disabled\":\"$want_dis\"}" \
                            "$CCR_ENDPOINT/rest/system/resource/irq/rps/$id" >/dev/null
                          echo "Reconciled CCR RPS on $iface: disabled=$want_dis."
                        fi
                      done <<<"$changes"
                    }

                    SUBCMD="''${1:-plan}"
                    if [ "$#" -gt 0 ]; then
                      shift
                    fi

                    case "$SUBCMD" in
                      disarm)
                        disarm_device "CCR" "$CCR_ENDPOINT" "$TD/ccr.curl"
                        disarm_device "CRS" "$CRS_ENDPOINT" "$TD/crs.curl"
                        exit 0
                        ;;
                      health)
                        verify_health
                        exit 0
                        ;;
                    esac

                    cd "$TD/module"
                    tofu init -input=false -backend-config="$BACKEND_HCL" >/dev/null

                    case "$SUBCMD" in
                      plan)
                        tofu plan -var-file="$TFVARS" "$@"
                        reconcile_rps plan
                        ;;
                      apply)
                        arm_device "CCR" "$CCR_ENDPOINT" "$TD/ccr.curl" "''${ROUTEROS_ROLLBACK_MINUTES:-7}"
                        arm_device "CRS" "$CRS_ENDPOINT" "$TD/crs.curl" "''${ROUTEROS_ROLLBACK_MINUTES:-7}"
                        if tofu apply -var-file="$TFVARS" "$@" && reconcile_rps apply; then
                          if verify_health; then
                            disarm_device "CCR" "$CCR_ENDPOINT" "$TD/ccr.curl"
                            disarm_device "CRS" "$CRS_ENDPOINT" "$TD/crs.curl"
                          else
                            echo "CRITICAL: Post-apply verification FAILED. Rollback timers remain ARMED!" >&2
                            exit 1
                          fi
                        else
                          echo "tofu apply exited non-zero. Checking health before deciding on rollback timer..." >&2
                          if verify_health; then
                            echo "Network still healthy; disarming rollback timers." >&2
                            disarm_device "CCR" "$CCR_ENDPOINT" "$TD/ccr.curl"
                            disarm_device "CRS" "$CRS_ENDPOINT" "$TD/crs.curl"
                          else
                            echo "CRITICAL: Network health check FAILED. Rollback timers remain ARMED!" >&2
                          fi
                          exit 1
                        fi
                        ;;
                      import)
                        tofu import -var-file="$TFVARS" "$@"
                        ;;
                      state|show|output|refresh|validate)
                        tofu "$SUBCMD" "$@"
                        ;;
                      *)
                        echo "Usage: routeros-tofu {plan|apply|import|state|show|output|refresh|validate|health|disarm} [args...]" >&2
                        exit 2
                        ;;
                    esac
        '';
      };
    in
    {
      apps.routeros-tofu = {
        meta.description = "Run OpenTofu against RouterOS core router and switch with encrypted R2 state and dead-man rollback";
        program = "${routerosTofu}/bin/routeros-tofu";
      };
    };
}
