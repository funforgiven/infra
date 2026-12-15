# Monitoring and recovery

Check [persistent targets](persistent-targets.yaml), [scheduled jobs](job-health.yaml)
and the [chart settings](kube-prometheus-stack.yaml). Compare firing and resolved
label sets across evaluations. Email groups share alert name and severity.
Changing group membership can trigger mail well before the repeat interval.
Keep notification history on persistent storage. Check both email delivery and
the [Watchdog heartbeat](watchdog.yaml) against [independent GCP monitoring](../../../tofu/monitoring-gcp/).

Keep kubelet discovery on Endpoints until a coordinated operator upgrade tests
EndpointSlices and the manually managed targets. Keep cert-manager responsible
for the admission certificate. Confirm monitoring CRDs are ready before
releasing database controllers.

After [history recovery](../velero/schedules/README.md), require bound claims,
ready Helm releases, healthy host and storage targets, successful Grafana SSO,
searchable logs, and a delivered test alert and recovery. Verify
[etcd exports](etcd-backups.yaml) separately.
