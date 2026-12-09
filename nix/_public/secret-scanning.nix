{ inputs, ... }:
{
  perSystem =
    { lib, pkgs, ... }:
    let
      publicBoundaryCheck = pkgs.writeShellScript "public-boundary-guard" ''
        set -euo pipefail
        target="$1"

        if [ -d "$target/.git" ]; then
          if ${pkgs.gitMinimal}/bin/git -C "$target" ls-files --cached --others --exclude-standard \
            | grep -E '(^|/)(\.sops\.yaml|.*\.sops\.yaml)$|^secrets/' >/dev/null; then
            echo "ERROR: SOPS or secrets files must live in infra-private, not public infra" >&2
            exit 1
          fi
        elif find "$target" -maxdepth 6 \( -name '*.sops.yaml' -o -name '.sops.yaml' -o -path "$target/secrets" \) -print -quit | grep -q .; then
          echo "ERROR: SOPS or secrets files must live in infra-private, not public infra" >&2
          exit 1
        fi

        if ${pkgs.ripgrep}/bin/rg -U --hidden --glob '!.git/**' --glob '!.local/**' --glob '!*.gz' --glob '!**/nix/_public/secret-scanning.nix' \
          '(@gmail\.com|age1(?:pq1)?[0-9a-z]{40,}|AGE-SECRET-KEY-|0x(001788|54ef44|a4c138|e456ac)[0-9a-fA-F]{10}|-----BEGIN (CERTIFICATE|.*PRIVATE KEY)-----\s+[A-Za-z0-9+/]{32,})' \
          "$target"; then
          echo "ERROR: Personal email, hardware EUI-64, PEM material, or age key detected in public infra" >&2
          exit 1
        fi
      '';
      secretScan = pkgs.writeShellApplication {
        name = "repository-secret-scan";
        runtimeInputs = [
          pkgs.gitMinimal
          pkgs.gitleaks
          pkgs.ripgrep
        ];
        text = ''
          set -euo pipefail

          repository_root="$(git rev-parse --show-toplevel)"
          readonly repository_root

          ${publicBoundaryCheck} "$repository_root"

          gitleaks dir \
            --no-banner \
            --redact \
            "$repository_root"

          gitleaks git \
            --no-banner \
            --redact \
            "$repository_root"
        '';
      };
    in
    {
      packages.repository-secret-scan = secretScan;

      pre-commit.settings.hooks.gitleaks = {
        enable = true;
        name = "gitleaks staged secret scan";
        description = "Reject staged plaintext secrets with redacted output";
        entry = "${pkgs.gitleaks}/bin/gitleaks git --staged --no-banner --redact";
        args = lib.mkForce [ ];
        pass_filenames = false;
        stages = [ "pre-commit" ];
      };

      checks.repository-secret-scan =
        pkgs.runCommandLocal "repository-secret-scan"
          {
            nativeBuildInputs = [
              pkgs.gitleaks
              pkgs.ripgrep
            ];
          }
          ''
            ${publicBoundaryCheck} ${inputs.self}
            gitleaks dir \
              --no-banner \
              --redact \
              ${inputs.self}
            touch "$out"
          '';
    };
}
