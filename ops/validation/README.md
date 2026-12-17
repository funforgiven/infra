# Offline validation

[Vendor provenance](vendors.json) records upstream and local checksums.
Keep vendor bytes intact and apply deployment changes through Kustomize.
After changing pins, run [refresh.py](refresh.py) with `--cache <directory>`
in the public checkout. Review [sources and hashes](sources.json) alongside
the bundle. The cache holds public archives and OpenAPI files only.

Run the [repository checks](../../README.md#local-validation) after refreshing.
[Validation](validate.py) combines strict offline kubeconform with cross-resource
checks. Use `--helm-cache <directory> --decrypt` only in a prepared private
overlay. A CSI sidecar alone cannot coordinate snapshots. Keep the snapshot
CRDs, controller and RBD snapshot policy together.
