{ config, ... }:
let
  hostName = config.dendritic.workstationCheckHost;
  host = config.dendritic.hosts.${hostName};
in
{
  perSystem.files.file."README.md".text = ''
    # infra

    [Architecture](docs/ARCHITECTURE.md) covers the three-node K3s platform.
    The private deployment pins [NixOS and Home Manager modules](nix/) and
    [Flux bases](cluster/) together. Keep inventories, bindings and secrets there.

    - [Host installation and recovery](nix/hosts/cluster/README.md) · [Backups](cluster/infrastructure/velero/schedules/README.md)
    - [OpenTofu](tofu/) · [Physical network](network/) · [Other machines](machines/)
    - [Workstation](nix/workstation/) · [Gaming](docs/gaming.md)

    Edit generated files through their [Nix sources](nix/_public/) as described
    in [AGENTS.md](AGENTS.md). Regenerate from the repository root.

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

    The [homelab checks](nix/_public/homelab-checks.nix) use public fixtures
    and [offline schemas](ops/validation/) without production credentials.

    ## Credits

    The Nix module layout follows
    [mightyiam's dendritic pattern](https://github.com/mightyiam/dendritic).
    Quickshell adaptations and licenses are recorded in `THIRD_PARTY_NOTICES.md`.
  '';
}
