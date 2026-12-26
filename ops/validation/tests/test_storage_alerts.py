from pathlib import Path
import sys
import unittest

from rule_cases import check_rules

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from manifests import render


def scenario(series, *checks):
    return {
        "input_series": [{"series": key, "values": value} for key, value in series.items()],
        "promql_expr_test": [{
            "expr": f'sum(ALERTS{{alertname="{alert}",alertstate="firing"}}) or vector(0)',
            "eval_time": when, "exp_samples": [{"labels": "{}", "value": count}],
        } for alert, when, count in checks],
    }


class StorageAlerts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.groups = [g for path in ("infrastructure/observability", "infrastructure/velero/schedules", "apps/unifi/base")
                      for obj in render("kustomize", ROOT / "cluster" / path)
                      if obj["kind"] == "PrometheusRule" for g in obj["spec"]["groups"]]

    def test_reboot_requires_a_spare_voter_on_first_evaluation(self):
        alert = "etcdRebootQuorumRisk"
        series = {}
        for member in "abc":
            series[f'up{{job="apiserver",service="kubernetes",instance="{member}"}}'] = (
                "1x7" if member != "c" else "1x2 0 1x3")
            series[f'kube_node_role{{role="etcd",node="{member}"}}'] = "1x7"
            series[f'kube_node_status_condition{{condition="Ready",status="true",node="{member}"}}'] = (
                "1x7" if member != "c" else "0 1x3 stale 1x1")
        # A second scrape of one healthy member is not a spare voter.
        series['up{job="apiserver",service="kubernetes",instance="a",endpoint="second"}'] = "1x7"
        series['kube_node_role{role="etcd",node="b",pod="second"}'] = "1x7"
        check_rules(self.groups, [
            scenario({}, (alert, "0m", 1)),
            scenario(series, (alert, "0m", 1), (alert, "1m", 0), (alert, "3m", 1),
                     (alert, "4m", 0), (alert, "5m", 1), (alert, "6m", 0)),
        ])

    def test_exporter_rollout_preserves_workload_alerts(self):
        series = {}
        for metric, labels, failed, healthy in (
            ("node_status_condition", 'condition="Ready",status="true"', 0, 1),
            ("node_spec_unschedulable", 'service="state"', 0, 0),
            ("node_spec_taint", 'key="node.kubernetes.io/unreachable",effect="NoSchedule"', 1, 0),
            ("deployment_spec_replicas", 'deployment="app"', 2, 2),
            ("deployment_status_replicas_available", 'deployment="app"', 1, 2),
            ("deployment_status_replicas_updated", 'deployment="app"', 2, 2),
            ("deployment_status_condition", 'deployment="app",condition="Progressing",status="false"', 1, 0),
            ("daemonset_status_number_misscheduled", 'daemonset="agent"', 1, 0),
            ("daemonset_status_updated_number_scheduled", 'daemonset="agent"', 2, 2),
            ("poddisruptionbudget_status_desired_healthy", 'poddisruptionbudget="app"', 2, 2),
            ("poddisruptionbudget_status_current_healthy", 'poddisruptionbudget="app"', 1, 2),
        ):
            # Two nodes or namespaces, overlapping exporters, independent recoveries.
            identity = "node" if metric.startswith("node_") else "namespace"
            for ns, end in (("first", 20), ("second", 24)):
                base = f'kube_{metric}{{job="kube-state-metrics",cluster="lab",{identity}="{ns}",{labels}'
                series[base + ',instance="a",pod="old"}'] = f"{failed}x17 stale"
                series[base + ',instance="b",pod="new"}'] = f"_x10 {failed}x{end - 11} {healthy}x10"
        alerts = ("KubeNodeNotReady", "KubeNodeUnreachable", "KubeDeploymentReplicasMismatch", "KubeDeploymentRolloutStuck",
                  "KubeDaemonSetRolloutStuck", "KubeDaemonSetMisScheduled", "KubePdbNotEnoughHealthyPods")
        checks = [(a, f"{m}m", n) for a in alerts for m, n in ((14, 0), (16, 2), (19, 2), (21, 1), (25, 0))]
        check_rules(self.groups, [scenario(series, *checks)])

    def test_flux_reconciliation_across_exporter_rollout(self):
        stalled = "FluxReconciliationStalled"
        missing = "FluxInventoryMissing"
        stage = 'gotk_resource_info{customresource_kind="Kustomization",flux_namespace="flux-system",flux_resource='
        source = stage.replace("Kustomization", "GitRepository")
        check_rules(self.groups, [scenario({
            stage + '"flux-system",ready="True"}': "1x34 stale _x15 1x10",
            source + '"flux-system",ready="False"}': "1x26 stale",
            source + '"flux-system",ready="True"}': "_x26 1x30",
            stage + '"held",suspended="true",ready="False"}': "1x65",
            stage + '"slow",ready="False",pod="old"}': "1x14 stale",
            stage + '"slow",ready="Unknown",pod="new"}': "_x13 1x17 stale",
            stage + '"new"}': "1x29 stale",
            stage + '"retry",ready="False"}': "1x19 stale",
        }, (stalled, "24m", 0), (stalled, "26m", 3), (stalled, "33m", 0),
            (missing, "48m", 0), (missing, "50m", 1), (missing, "52m", 0))])

    def test_expired_backup_without_delete_error(self):
        expiry = "VeleroBackupExpiryStuck"
        deadline = "kube_customresource_velero_backup_expiration_timestamp_seconds"
        labels = 'backup_namespace="velero-v2",location="default",schedule="intraday-services-daily"'
        check_rules(self.groups, [scenario({
            f'{deadline}{{{labels},phase="PartiallyFailed",backup_uid="expired"}}': "600x149 stale",
            f'{deadline}{{{labels},phase="Completed",backup_uid="new"}}': "30000x160",
            f'{deadline}{{{labels},phase="New",backup_uid="pending"}}': "0x160",
            f'{deadline}{{{labels},phase="Completed",backup_uid="unset"}}': "_x152 0x19 stale",
        }, (expiry, "144m", 0), (expiry, "146m", 1), (expiry, "151m", 0),
            (expiry, "168m", 1), (expiry, "174m", 0))])

    def test_retention_review_requires_a_growing_archive(self):
        review = "PostgresArchiveRetentionReview"
        first = "barman_cloud_cloudnative_pg_io_first_recoverability_point"
        last = "barman_cloud_cloudnative_pg_io_last_available_backup_timestamp"
        day = 86400
        check_rules(self.groups, [scenario({
            f'{first}{{namespace="app"}}': f"{day}x89 {5 * day}x20",
            f'{last}{{namespace="app"}}': f"{33 * day}x2 {34 * day}x110",
            # Distinct streams can share a namespace.
            f'{first}{{namespace="app",pod="other"}}': f"{3 * day}x110",
            f'{last}{{namespace="app",pod="other"}}': f"{35 * day}x110",
            f'{first}{{namespace="empty"}}': "0x110",
            f'{last}{{namespace="empty"}}': f"{35 * day}x110",
        }, (review, "62m", 0), (review, "64m", 1), (review, "91m", 0))])

    def test_local_capture_and_upload_are_independent(self):
        stale = "HomelabEtcdSnapshotStale"
        failed = "UniFiBackupRunFailed"
        timer = 'namespace="unifi",name="unifi-backup.timer"'
        check_rules(self.groups, [
            # A restart clears the counter until the first save. Fresh exports alone
            # must not hide a later missed snapshot or a never-run second voter.
            scenario({
                'kube_node_role{role="etcd",node="a"}': "1x570",
                'kube_node_status_condition{node="a",condition="Ready",status="true"}': "1x570",
                'kube_node_role{role="etcd",node="b"}': "1x570",
                'kube_node_status_condition{node="b",condition="Ready",status="true"}': "0x510 1x59",
                'up{node="a",job="kubelet",metrics_path="/metrics"}': "1x570",
                'k3s_etcd_snapshot_save_local_duration_seconds_count{node="a",job="kubelet",status="success"}':
                    "3x2 4x6 stale _x9 1x519 2x30",
                'homelab_etcd_backup_last_success_timestamp_seconds': "0+60x570",
            }, (stale, "495m", 0), (stale, "520m", 1), (stale, "535m", 2), (stale, "545m", 1)),
            scenario({
                'up{namespace="unifi",endpoint="node-metrics"}': "1x108",
                f'node_systemd_unit_state{{{timer},state="active"}}': "1x79 0x19 1x10",
                f'node_systemd_timer_last_trigger_seconds{{{timer}}}': "0x4 300x29 2100x75",
                'unifi_backup_last_success_timestamp_seconds{namespace="unifi"}': "0x8 540x45 3300x54",
                'node_systemd_unit_state{namespace="unifi",name="unifi-backup.service",state="failed"}': "0x9 1x19 0x80",
            }, (failed, "9m", 0), (failed, "26m", 1), (failed, "31m", 0),
                (failed, "51m", 1), (failed, "57m", 0), (failed, "97m", 1), (failed, "103m", 0)),
        ])

    def test_retained_failed_restore_after_successful_retry(self):
        ns = 'namespace="backup-qualification"'
        job = ns + ',job_name="home-automation-restore-1"'
        cron = ns + ',cronjob="home-automation-restore"'
        failure = "HomeAutomationRestoreFailed"
        check_rules(self.groups, [scenario({
            f'kube_job_status_start_time{{{job}}}': "60x30",
            f'kube_job_owner{{{job},owner_kind="CronJob",owner_name="home-automation-restore"}}': "1x30",
            f'kube_job_failed{{{job},condition="true"}}': "0x1 1x28",
            f'kube_job_status_failed{{{job}}}': "0x1 1x28",
            f'kube_cronjob_spec_suspend{{{cron}}}': "0x30",
            f'kube_cronjob_labels{{{cron},label_monitoring_homelab_internal_dedicated_job_alerts="true"}}': "1x30",
            f'kube_cronjob_status_last_successful_time{{{cron}}}': "0x20 1260x9",
        }, (failure, "16m", 0), (failure, "19m", 1), ("KubeJobFailed", "19m", 0), (failure, "23m", 0))])

    def test_failures_and_recovery(self):
        primary = '{namespace="identity",pod="pocket-id-postgres-1"}'
        volume = '{namespace="identity",persistentvolumeclaim="pocket-id-postgres-1"}'
        stream = '{namespace="streaming",persistentvolumeclaim="streaming-postgres-2"}'
        archiver = "cnpg_pg_stat_archiver_last_archived_time" + primary
        stale = "PostgresWALArchiveStale"
        base = "barman_cloud_cloudnative_pg_io_last_available_backup_timestamp"
        failed = "barman_cloud_cloudnative_pg_io_last_failed_backup_timestamp"
        ready = "cnpg_collector_pg_wal_archive_status" + primary[:-1] + ',value="ready"}'
        leases = '{job="apiserver",resource="leases",operation="update"}'
        bucket = "etcd_request_duration_seconds_bucket" + leases[:-1] + ',le="5.0"}'
        history = '{namespace="services-observability",pod="loki-0"}'
        backlog, missing = "PostgresWALArchiveBacklog", "PostgresWALMetricsMissing"
        low, full = "PostgresVolumeSpaceLow", "PostgresVolumeExhaustion"
        backup, lease = "PostgresBaseBackupUnhealthy", "etcdSlowLeaseOperations"
        wal = "MonitoringHistoryWALFailure"
        dns = '{service="internal-coredns-metrics",pod="a"}'
        tests = [
            scenario({}, ("InternalDNSTargetMissing", "6m", 1)),
            scenario({"up" + dns: "1x40", "coredns_hosts_entries" + dns: "_x7 4x8 0x8 4x10"},
                     ("InternalDNSManagementRecordsMissing", "6m", 1),
                     ("InternalDNSManagementRecordsMissing", "10m", 0),
                     ("InternalDNSManagementRecordsMissing", "21m", 1),
                     ("InternalDNSManagementRecordsMissing", "26m", 0)),
            scenario({"up" + dns: "1x30", 'up{service="internal-coredns-metrics",pod="b"}': "_x7 1x23",
                      "coredns_reload_failed_total" + dns: "0x8 1x21"},
                     ("InternalDNSTargetMissing", "5m", 1), ("InternalDNSTargetMissing", "8m", 0),
                     ("InternalDNSReloadFailed", "8m", 0), ("InternalDNSReloadFailed", "11m", 1),
                     ("InternalDNSReloadFailed", "20m", 0)),
            scenario({'ceph_health_status{namespace="rook-ceph"}': "0x2 1x6 2x3 0x20",
                      'ceph_pg_active{namespace="rook-ceph"}': "81x19 80x4 81x6",
                      'ceph_pg_total{namespace="rook-ceph"}': "81x30",
                      'ceph_osd_op_r{namespace="rook-ceph"}': "0+5x15 stale"},
                     ("CephHealthWarning", "8m", 1), ("CephHealthCritical", "8m", 0),
                     ("CephHealthCritical", "12m", 1), ("CephHealthCritical", "16m", 0),
                     ("CephHealthCritical", "23m", 1), ("CephHealthCritical", "26m", 0),
                     ("CephMonitoringMissing", "12m", 0), ("CephMonitoringMissing", "22m", 1)),
            scenario({'kube_node_status_condition{node="a",condition="Ready",status="true"}': "1x40",
                      'kube_node_status_condition{node="b",condition="Ready",status="true"}': "0x40",
                      'kube_pod_info{node="a",namespace="monitor",pod="exporter"}': "1x40",
                      'up{job="node-exporter",namespace="monitor",pod="exporter"}': "1x40",
                      'node_uname_info{job="node-exporter",namespace="monitor",pod="exporter",nodename="b"}': "1x14 stale",
                      'node_uname_info{job="node-exporter",namespace="monitor",pod="exporter",nodename="a"}': "_x15 1x25"},
                     ("NodeExporterIdentityMissing", "11m", 1), ("NodeExporterIdentityMissing", "20m", 0)),
            scenario({}, ("PostgresRestoreStale", "16m", 2)),
            scenario({'kube_cronjob_created{namespace="identity",cronjob="postgres-restore"}': "-92500x40",
                      'kube_cronjob_created{namespace="netbird",cronjob="postgres-restore"}': "0x40",
                      'kube_cronjob_status_last_successful_time{namespace="identity",cronjob="postgres-restore"}': "_x20 1200x20"},
                     ("PostgresRestoreStale", "14m", 0), ("PostgresRestoreStale", "16m", 1),
                     ("PostgresRestoreStale", "22m", 0)),
            scenario({'services_cronjob_unrecovered_failure{namespace="netbird",cronjob="postgres-restore"}': "60x8 stale"},
                     ("PostgresRestoreFailed", "4m", 0), ("PostgresRestoreFailed", "7m", 1),
                     ("PostgresRestoreFailed", "11m", 0)),
            scenario({archiver: "0x80 4860x30"},
                     (stale, "75m", 0), (stale, "77m", 1), (stale, "84m", 0)),
            scenario({ready: "0x3 9x3 10x4 0x10"},
                     (backlog, "9m", 0), (backlog, "11m", 1), (backlog, "13m", 0)),
            scenario({archiver: "100x9 700x10", "cnpg_pg_stat_archiver_last_failed_time" + primary: "0x2 180x18"},
                     (backlog, "2m", 0), (backlog, "7m", 1), (backlog, "11m", 0)),
            scenario({archiver: "0+60x11 stale", "cnpg_pg_stat_archiver_last_archived_time" +
                      '{namespace="netbird",pod="netbird-postgres-1"}': "0+60x25"},
                     (missing, "11m", 0), (missing, "23m", 1)),
            scenario({base + primary: "60x20 1260x20", failed + primary: "0x2 180x30",
                      base + '{namespace="netbird",pod="netbird-postgres-1"}': "-94000x20 1260x20"},
                     (backup, "14m", 0), (backup, "19m", 2), (backup, "22m", 0)),
            scenario({}, (backup, "16m", 2), (missing, "11m", 2), ("etcdLeaseMetricsMissing", "11m", 1)),
            scenario({"kubelet_volume_stats_capacity_bytes" + volume: "1000x43",
                      "kubelet_volume_stats_available_bytes" + volume: "290x13 140x13 950x14"},
                     (low, "11m", 1), (full, "11m", 0), (full, "25m", 1), (full, "30m", 0), (low, "30m", 0)),
            scenario({"kubelet_volume_stats_capacity_bytes" + volume: "1000x60",
                      "kubelet_volume_stats_available_bytes" + volume: "950-2x60"},
                     (full, "45m", 1), (low, "45m", 0)),
            scenario({"kubelet_volume_stats_capacity_bytes" + stream: "1000x95",
                      "kubelet_volume_stats_available_bytes" + stream: "950-2x30 990x20 140x15 990x25",
                      'kubelet_volume_stats_available_bytes{namespace="streaming",persistentvolumeclaim="jellyfin-config"}': "950-2x95"},
                     (full, "9m", 0), (full, "27m", 1), (full, "50m", 0), (full, "65m", 1), (full, "91m", 0)),
            scenario({"etcd_request_duration_seconds_count" + leases: "0+30x9",
                      bucket: "0+30x3 114+30x5"},
                     (lease, "4m", 0), (lease, "6m", 1), (lease, "9m", 0)),
            scenario({"loki_ingester_wal_corruptions_total" + history: "_x4 1x80"},
                     (wal, "2m", 0), (wal, "6m", 1), (wal, "40m", 0)),
            scenario({"prometheus_tsdb_wal_corruptions_total": "0x4 1x45",
                      "prometheus_tsdb_mmap_chunk_corruptions_total": "0x50"},
                     (wal, "4m", 0), (wal, "8m", 1), (wal, "38m", 0)),
            scenario({"loki_ingester_wal_disk_full_failures_total" + history: "1x100",
                      "kube_pod_container_state_started" + history[:-1] + ',container="loki"}': "-5000x50 3060x45"},
                     (wal, "49m", 0), (wal, "52m", 1), (wal, "85m", 0)),
        ]
        check_rules(self.groups, tests)
