{ config, ... }:
let
  hostName = config.dendritic.workstationCheckHost;
  host = config.dendritic.hosts.${hostName};
  user = config.users.${host.user};
  homeConfigurationName = "${user.username}@${hostName}";
in
{
  perSystem.files.file."README.md".text = ''
    # infra

    Host-agnostic NixOS, Kubernetes, desktop and physical-network platform
    for a three-node NixOS/K3s homelab with direct Rook-Ceph storage, Flux
    GitOps, and OpenTofu provider modules.

    Concrete host-to-hardware bindings, SOPS secrets, public keys, personal
    domains, inventories, and Flux overlays live in a separate private
    deployment repository (`infra-private`) that consumes this repository as:

    - A **Nix flake input** (`inputs.infra.flakeModules.default`).
    - A **Flux `GitRepository` include** (`spec.include` → `vendor/infra/cluster`).

    ## Repository map

    - `nix/`: reusable dendritic NixOS/Home Manager modules (`core/`, `hardware/`, `workstation/`, `users/`, `hosts/`, `homelab/`, `packages/`, `repo/`) exported as `flakeModules.default`, plus fixture hosts under `nix/_public/` for standalone validation.
      - `nix/hosts/cluster/`: parameterized cluster node modules, declarative mirrored-SATA disko, NixOS networking, K3s, and example inventory (`inventory.example.json`).
    - `cluster/`: sanitized Kustomize bases for Flux infrastructure (`cilium/`, `gateway/`, `rook/`, `velero/`, `observability/`, etc.), applications, and disaster-recovery overlay (`recovery/`).
    - `tofu/`: parameterized OpenTofu roots for identity (Pocket ID), Harbor, NetBird, Cloudflare DNS, Resend, R2, and GCP mail/monitoring.
    - `network/`: RouterOS and Omada Ansible/Python reconcilers, example inventory fixtures (`inventory/`), and runbooks.
    - `machines/`: generic non-NixOS host setup scripts and runbooks (`mail-gcp/`, `windows/`, `pikvm/`).
    - `ops/`: validation (`validation/`), example credential/backup contracts (`contracts/`), activation CLIs (`activation/`), and shared helpers (`tools/`).
    - `docs/`: [architecture](docs/ARCHITECTURE.md) and [desktop gaming](docs/gaming.md).

    `outputs.nix` loads every Nix module below `nix/` (ignoring files and
    directories prefixed with `_`) into `flakeModules.default`, and composes
    public-only repo files and fixture hosts from `nix/_public/`. Edit
    generated `AGENTS.md`, `flake.nix`, `.gitignore`, `README.md`, `LICENSE`,
    and `THIRD_PARTY_NOTICES.md` through their Nix sources, then run:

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

    The homelab check combines strict native manifest validation (with
    example `postBuild` variables), service tests, OpenTofu formatting,
    RouterOS syntax on the example inventory, and shell checks. It uses the
    committed schema bundle and needs no private repo, decryption, or
    network access.

    Read-only evaluations of example host and disk configurations:

    ```sh
    nix eval .#nixosConfigurations.node-1.config.system.build.toplevel.drvPath
    nix eval --json .#diskoConfigurations.node-1.disko.devices.disk --apply 'disks: builtins.mapAttrs (_: disk: disk.device) disks'
    nix eval .#nixosConfigurations.${hostName}.config.system.build.toplevel.drvPath
    nix eval .#homeConfigurations."${homeConfigurationName}".activationPackage.drvPath
    ```

    ## Desktop and gaming

    LSRO Legion / phBot and World of Warcraft Forever launcher and addon guides
    live in [docs/gaming.md](docs/gaming.md).

    ## Credits

    The Nix module layout follows
    [mightyiam's dendritic pattern](https://github.com/mightyiam/dendritic).
    Quickshell adaptations and licenses are recorded in `THIRD_PARTY_NOTICES.md`.
  '';
}
