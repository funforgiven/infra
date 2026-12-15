# Offline validation

[Vendor provenance](vendors.json) records upstream and local checksums.
Keep vendor bytes intact and apply deployment changes through Kustomize.
[Chart and schema provenance](sources.json) tracks pinned inputs for
[refresh.py](refresh.py). Review changed sources and hashes alongside the
bundle. Keep decrypted values and rendered Secrets out of the chart cache.

Run the [repository checks](../../README.md#local-validation) after refreshing.
[Validation](validate.py) combines strict offline kubeconform with cross-resource
checks. In particular, a CSI sidecar alone cannot coordinate snapshots. Keep
the snapshot CRDs, controller and RBD snapshot policy together.
