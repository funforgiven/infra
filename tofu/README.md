# OpenTofu ownership

The private deployment provides inputs and backends. Its path-filtered
GitHub Actions own external cloud and SaaS roots. Keep state and plans
encrypted, backend access independent of K3s and locking enabled.
See [DNS pause and resume](dns/README.md), [R2 token rotation](r2/README.md)
and [mail recovery](../machines/mail-gcp/README.md).

[Flux reconcilers](../cluster/infrastructure/tofu-reconcilers/) own cluster-local
providers. Preserve the recovery hold and deletion safeguards. Recover their
state Secrets from [encrypted etcd exports](../nix/hosts/cluster/README.md#restoring-an-etcd-export)
before resuming reconciliation. [External Secrets](../cluster/infrastructure/secret-stores/)
distributes selected outputs to consumers.
