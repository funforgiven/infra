# Velero storage

The [release](v2.yaml) lives in `velero` and targets `velero-v2`.
Restore the matching private `v2-repository.sops.yaml` and
`r2-object-storage.sops.yaml` before releasing the controller. Verify
[the R2 bucket and prefix](runtime-values.yaml). Never initialize over an
existing repository. Kopia uses one password per installation namespace,
so changing the prefix alone cannot select an older password.

Keep recovery credentials outside K3s. The live R2 writer can delete
backups for retention and maintenance. Kopia protects volume content.
Velero object archives and metadata have separate exposure. Check the
policy of each historical generation before restoring it.

Check the Flux stage, the HelmRelease, an Available storage location,
Ready repositories and a ready node agent on each schedulable node.
The agents require privileged kubelet host access. Test both filesystem
and CSI transfers when changing the [S3 plugin](controller-values.yaml)
or checksums. See [restore procedures](../schedules/README.md).
