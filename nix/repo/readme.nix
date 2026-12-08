{ config, ... }:
let
  hostName = "workstation";
  host = config.dendritic.hosts.${hostName};
  user = config.users.${host.user};
  homeConfigurationName = "${user.username}@${hostName}";
in
{
  perSystem.files.file."README.md".text = ''
    # infra

    NixOS, Kubernetes, desktop and physical-network configuration for this
    homelab. Three NixOS/K3s servers run one Flux-managed cluster with direct
    Rook-Ceph storage. GCP mail and external provider resources (identity, DNS,
    NetBird) are managed by separate OpenTofu roots run from the workstation.

    ## Repository map

    - `nix/`: dendritic NixOS/Home Manager modules (`core/`, `hardware/`, `workstation/`, `users/`, `hosts/`, `homelab/`, `packages/`, `repo/`) with co-located subsystem checks.
      - `nix/hosts/cluster/`: physical cluster host inventory (`inventory.json`), declarative mirrored-SATA disko, NixOS networking, K3s and encrypted bootstrap.
    - `cluster/`: Flux dependency graph (`waves/`), infrastructure (`metallb/`, `rook/`, `velero/`, etc.), apps, and disaster-recovery overlay (`recovery/`).
    - `tofu/`: OpenTofu roots and non-secret var-files for identity (ZITADEL), Cloudflare DNS, GCP mail and NetBird.
    - `network/`: RouterOS, Omada and UniFi desired network state (`inventory/`), Ansible/Python reconcilers and runbooks.
    - `machines/`: non-NixOS hosts (`mail-gcp/`, `windows/`, `pikvm/`) and shared SSH host-key pins (`ssh-host-keys.json`).
    - `ops/`: validation (`validation/`), non-secret credential/backup contracts (`contracts/`), activation CLIs (`activation/`), and shared helpers (`tools/`).
    - `secrets/`: SOPS ciphertext organized by consumer and lifecycle (`workstation/`, `homelab/`, `escrow/`, `archive/`), public keys (`keys/`) and [recovery instructions](secrets/README.md).
    - `docs/`: [architecture](docs/ARCHITECTURE.md), [post-quantum audit](docs/post-quantum-audit.md) and [desktop gaming](docs/gaming.md).

    `outputs.nix` loads every Nix module below `nix/` (ignoring files prefixed
    with `_`). Edit generated `AGENTS.md`, `flake.nix`, `.gitignore`, `README.md`,
    `LICENSE` and `THIRD_PARTY_NOTICES.md` through their Nix sources, then run:

    ```sh
    nix run .#write-flake --accept-flake-config
    nix run .#write-files --accept-flake-config
    ```

    ## Local validation

    ```sh
    nix develop --accept-flake-config
    nix fmt --accept-flake-config
    nix flake check --no-build --accept-flake-config
    nix build .#checks.${host.system}.homelab-configuration --no-link --accept-flake-config
    nix run .#repository-secret-scan --accept-flake-config
    ```

    The homelab check combines strict native manifest validation, service
    tests, OpenTofu formatting, RouterOS syntax and shell checks. It uses the
    committed schema bundle and needs no decryption or network access.

    Full pinned Helm rendering and schema validation need Python with
    PyYAML/requests, Helm, Kustomize and SOPS. Refresh the public schema and
    chart cache, then validate with decrypted Helm values:

    ```sh
    python ops/validation/refresh.py --cache /tmp/homelab-validation
    python ops/validation/validate.py --helm-cache /tmp/homelab-validation --decrypt
    ```

    The cache holds only public upstream data, never decrypted values.
    Pinned sources are described in
    [the validation README](ops/validation/README.md).

    Read-only evaluations of host and disk configuration:

    ```sh
    nix eval .#nixosConfigurations.node-1.config.system.build.toplevel.drvPath
    nix eval --json .#diskoConfigurations.node-1.disko.devices.disk --apply 'disks: builtins.mapAttrs (_: disk: disk.device) disks'
    nix eval .#nixosConfigurations.${hostName}.config.system.build.toplevel.drvPath
    nix eval .#homeConfigurations."${homeConfigurationName}".activationPackage.drvPath
    ```

    ## Secrets

    The personal hybrid age key is in `~/.config/sops/age/recovery-pq.txt`.
    It can recover every SOPS file. The workstation, each cluster host and Flux
    have separate hybrid identities backed up in `secrets/escrow/age-bootstrap.yaml`.
    Each node’s SSH keys are in its own `nix/hosts/cluster/<host>.sops.yaml`.

    `render-cluster-credentials` refreshes encrypted application Secrets from
    local enrollment inputs; `provider-state` exports a provider's OpenTofu
    state. Neither applies changes.

    See [secret recovery](secrets/README.md) and
    [architecture](docs/ARCHITECTURE.md).

    ## Desktop and gaming

    LSRO Legion / phBot and World of Warcraft Forever launcher and addon guides
    live in [docs/gaming.md](docs/gaming.md).

    ## Wallpaper

    The wallpaper is at
    `${user.homeDirectory}/Pictures/Wallpapers/current.png`; after replacing
    it, refresh the lock with `nix flake update wallpaper --accept-flake-config`.

    ## Credits

    The Nix module layout follows
    [mightyiam's dendritic pattern](https://github.com/mightyiam/dendritic).
    Quickshell adaptations and licenses are recorded in `THIRD_PARTY_NOTICES.md`.
  '';
}
