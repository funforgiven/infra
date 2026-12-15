# Cluster entry points

Read the [architecture](../docs/ARCHITECTURE.md), then follow the
[Flux dependencies](waves/stages.yaml) and [shared settings](waves/kustomization.yaml).
The private deployment supplies the production waves, overlays and secrets.

For disaster recovery, bootstrap the private counterpart of the [recovery overlay](recovery/kustomization.yaml)
from the [host runbook](../nix/hosts/cluster/README.md#rebuilding-the-whole-cluster).
Keep recovery holds until each dependency and its data are ready. Bring up
storage first, then observability for its monitoring CRDs, then database
controllers and native restores before dependent apps and reconcilers.
