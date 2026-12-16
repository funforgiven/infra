import json
from pathlib import Path
import sys
import unittest

import yaml
from rule_cases import check_rules

ROOT = Path(__file__).resolve().parents[3]
INFRA = ROOT / "cluster/infrastructure"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from manifests import chart_owner, key, release_values, render


class VeleroGenerations(unittest.TestCase):
    def test_velero_v2_owns_chart_and_targets_r2(self):
        objects = {key(doc): doc for doc in render("kustomize", INFRA / "velero/controller")}
        self.assertNotIn(("HelmRelease", "velero", "velero"), objects)
        protected = objects["HelmRelease", "velero", "velero-v2"]
        self.assertIs(chart_owner(protected, objects), protected)
        self.assertEqual(protected["spec"]["targetNamespace"], "velero-v2")
        values = release_values(protected, objects)
        self.assertEqual(values["credentials"]["existingSecret"], "velero-r2-object-storage")
        self.assertTrue(values["metrics"]["prometheusRule"]["enabled"])
        protected_location, = values["configuration"]["backupStorageLocation"]
        self.assertEqual(protected_location["accessMode"], "ReadWrite")
        self.assertEqual(protected_location["bucket"], "${R2_VELERO_BUCKET}")
        self.assertEqual(protected_location["prefix"], "velero-v2")
        self.assertEqual(protected_location["credential"]["name"], "velero-r2-object-storage")
        self.assertEqual(protected_location["config"]["s3Url"], "${R2_ENDPOINT}")
        self.assertEqual(protected_location["config"]["region"], "auto")

    def test_restore_cache_is_disposable_rbd_with_bounded_host_use(self):
        objects = {key(doc): doc for doc in render("kustomize", INFRA / "velero/controller")}
        release = objects["HelmRelease", "velero", "velero-v2"]
        values = release_values(release, objects)
        option, = [a for a in values["nodeAgent"]["extraArgs"] if a.startswith("--node-agent-configmap=")]
        config, = [cm for suffix, cm in values["configMaps"].items()
                   if option.split("=")[1] == release["spec"]["releaseName"] + "-" + suffix]
        data, = config["data"].values()
        config = json.loads(data)
        cache = config["cachePVC"]
        self.assertIs(config["restorePVC"]["ignoreDelayBinding"], True)
        self.assertTrue(0 < cache["residentThresholdInMB"] <= 256)
        classes = {o["metadata"]["name"]: o for o in render("kustomize", INFRA / "rook/storage")
                   if o["kind"] == "StorageClass"}
        for storage in [*classes.values(), *(o for o in self.objects.values() if o["kind"] == "StorageClass")]:
            self.assertIn(storage["provisioner"], {"rook-ceph.rbd.csi.ceph.com", "rook-ceph.cephfs.csi.ceph.com"})
            self.assertFalse(storage.get("allowedTopologies"))
        disk, production = classes[cache["storageClass"]], classes["ceph-block"]
        self.assertEqual(production["reclaimPolicy"], "Retain")
        self.assertEqual(disk["reclaimPolicy"], "Delete")
        self.assertEqual(disk["volumeBindingMode"], "WaitForFirstConsumer")
        for field in ("provisioner", "parameters"):
            self.assertEqual(disk[field], production[field])

    @classmethod
    def setUpClass(cls):
        cls.objects = {key(doc): doc for doc in render("kustomize", INFRA / "velero/schedules")}
        cls.schedules = {name: doc["spec"] for (kind, ns, name), doc in cls.objects.items() if kind == "Schedule"}

    def test_schedules_cannot_archive_kubernetes_secret_objects(self):
        for (kind, ns, name), obj in self.objects.items():
            if kind != "Schedule":
                continue
            with self.subTest(schedule=name):
                self.assertEqual(ns, "velero-v2")
                template = obj["spec"]["template"]
                if "includedResources" in template:
                    self.assertEqual(set(template["includedResources"]), {"persistentvolumeclaims", "persistentvolumes"})
                else:
                    self.assertIn("secrets", template["excludedResources"])
                if template["defaultVolumesToFsBackup"]:
                    ref = template["resourcePolicy"]
                    data = self.objects[ref["kind"], ns, ref["name"]]["data"]
                    policy, = data.values()
                    self.assertEqual(yaml.safe_load(policy)["volumePolicies"], [
                        {"conditions": {"volumeTypes": ["emptyDir"]}, "action": {"type": "skip"}}])

    def test_intraday_matches_daily_coverage_and_leaves_time_for_one_miss(self):
        self.assertEqual(self.schedules["services-weekly"]["template"]["ttl"], "2160h")
        for name in ("services-daily", "harbor-state", "observability-history", "volume-snapshots"):
            with self.subTest(schedule=name):
                daily = self.schedules[name]
                extra = self.schedules["intraday-" + name]
                self.assertEqual(daily["template"]["ttl"], "720h")
                self.assertEqual(extra["template"], dict(daily["template"], ttl="72h"))
                times = []
                for schedule in (daily, extra):
                    self.assertFalse(schedule.get("paused"))
                    self.assertFalse(schedule.get("useOwnerReferencesInBackup"))
                    minute, hours, *days = schedule["schedule"].split()
                    self.assertEqual(days, ["*", "*", "*"])
                    times.extend(int(h) * 60 + int(minute) for h in hours.split(","))
                times.sort()
                self.assertEqual([b - a for a, b in zip(times, times[1:] + [times[0] + 1440])], [480] * 3)

    def test_recovery_alerts(self):
        groups = [group for name in ("offsite-coverage", "csi-drill-reclamation", "csi-restore")
                  for group in self.objects["PrometheusRule", "backup-qualification", name]["spec"]["groups"]]

        def series(metric, name, values):
            return {"series": f'velero_backup_{metric}{{namespace="velero-v2",schedule="{name}"}}',
                    "values": values}

        def firing(alert, when, schedule=None, claim=None):
            labels = 'severity="warning"' if alert == "CSIRecoveryDiskLeftBehind" else 'severity="critical"'
            if alert in ("CSIRestoreStale", "CSIRestoreFailed"):
                labels += ',namespace="backup-qualification",cronjob="csi-restore"'
            if schedule:
                key = "coverage" if alert == "VeleroRecoveryPointStale" else "schedule"
                labels += f',namespace="velero-v2",{key}="{schedule}"'
            if claim:
                labels += f',source_namespace="{claim[0]}",persistentvolumeclaim="{claim[1]}"'
            return {"expr": f'ALERTS{{alertname="{alert}",alertstate="firing"}}', "eval_time": when,
                    "exp_samples": [dict(labels=f'ALERTS{{alertname="{alert}",alertstate="firing",{labels}}}', value=1)]}

        def healthy(alert, when):
            return {"expr": f'ALERTS{{alertname="{alert}",alertstate="firing"}}', "eval_time": when, "exp_samples": []}

        access = "VeleroBackupLocationUnavailable"
        age = "VeleroRecoveryPointStale"
        missing = "VeleroScheduleMissing"
        failed = "VeleroBackupErrors"
        orphan = "CSIRecoveryDiskLeftBehind"
        attempts = [series("attempt_total", name, "0x60") for name in self.schedules]
        drill = '{namespace="backup-qualification",cronjob="csi-restore"}'
        tests = [
            {"input_series": [
                {"series": 'velero_backup_location_status_gauge{namespace="velero-v2",backup_location_name="default"}',
                 "values": "1x2 0x4 1x2 0x11 1x3 stale _x11 1x3"},
                {"series": 'velero_backup_location_status_gauge{namespace="velero-v2",backup_location_name="other"}',
                 "values": "1x44"}],
             "promql_expr_test": [healthy(access, "10m"), firing(access, "21m"), healthy(access, "24m"),
                                  firing(access, "38m"), healthy(access, "41m")]},
            {"input_series": [{"series": 'services_cronjob_unrecovered_failure' + drill, "values": "1x20 stale"}],
             "promql_expr_test": [healthy("CSIRestoreFailed", "14m"), firing("CSIRestoreFailed", "16m"),
                                  healthy("CSIRestoreFailed", "22m"), firing("CSIRestoreStale", "61m")]},
            {"input_series": [{"series": 'kube_cronjob_status_last_successful_time' + drill,
                               "values": "-3456001x64 3900x5"}],
             "promql_expr_test": [healthy("CSIRestoreStale", "59m"), firing("CSIRestoreStale", "61m"),
                                  healthy("CSIRestoreStale", "66m")]},
            {"input_series": [
                {"series": 'kube_persistentvolume_info{persistentvolume="scratch",storageclass="drill-csi"}',
                 "values": "1x19 stale"},
                {"series": 'kube_persistentvolume_status_phase{persistentvolume="scratch",phase="Released"}',
                 "values": "1x24"},
                {"series": 'kube_persistentvolume_info{persistentvolume="source",storageclass="ceph-block"}',
                 "values": "1x24"},
                {"series": 'kube_persistentvolume_status_phase{persistentvolume="source",phase="Released"}',
                 "values": "1x24"}],
             "promql_expr_test": [healthy(orphan, "9m"), firing(orphan, "11m"), healthy(orphan, "22m")]},
            {"input_series": [
                {"series": 'kube_persistentvolume_info{persistentvolume="scratch",storageclass="restore-cache"}',
                 "values": "1x140"},
                {"series": 'kube_persistentvolume_created{persistentvolume="scratch"}', "values": "0x140"}],
             "promql_expr_test": [healthy(orphan, "2h"), firing(orphan, "2h11m")]},
            {"input_series": attempts[:-1] + [series("attempt_total", "unknown", "0x60")],
             "promql_expr_test": [firing(missing, "16m")]},
            {"input_series": attempts + [
                series("last_successful_timestamp", "services-daily", "0x600"),
                series("last_successful_timestamp", "services-weekly", "0+60x600"),
                series("last_successful_timestamp", "intraday-services-daily", "0x560 33660x39")],
             "promql_expr_test": [healthy(missing, "16m"), healthy(age, "9h"),
                                  firing(age, "9h16m", "services-daily"), healthy(age, "9h25m")]},
        ]
        problems = ("failure", "partial_failure", "validation_failure", "warning")
        for kind in problems:
            tests.append({
                "input_series": [series(k + "_total", "harbor-state", "0x4 1x55" if k == kind else "0x60")
                                 for k in problems],
                "promql_expr_test": [healthy(failed, "10m"), firing(failed, "22m", "harbor-state"),
                                     healthy(failed, "36m")]})
        incomplete = "VeleroBackupIncomplete"
        inventory = "VeleroBackupInventoryMissing"
        source = 'backup_namespace="velero-v2",phase="Completed",location="default",backup_uid="b"'
        snapshot = source + ',customresource_kind="DataUpload",source_namespace="harbor"'
        point = 'kube_customresource_velero_backup_started_timestamp_seconds'
        transfer = 'kube_customresource_velero_snapshot_'
        retired = 'backup_namespace="velero",phase="Completed",location="default",backup_uid="old"'
        tests.append({
            "input_series": [{"series": point + '{' + retired + f',schedule="{s}"}}', "values": "1x30"}
                             for s in self.schedules],
            "promql_expr_test": [firing(inventory, "16m"), healthy(incomplete, "16m")]})
        # Two transfers for the same PVC must not hide a short second claim.
        tests.append({
            "input_series": [
                {"series": point + '{' + source + ',schedule="harbor-state"}', "values": "1x30"},
            ] + [
                {"series": f'kube_persistentvolumeclaim_created{{namespace="harbor",persistentvolumeclaim="{claim}"}}',
                 "values": "2x30" if claim == "added-later" else "1x30"}
                for claim in ("one", "two", "added-later", "harbor-trivy")
            ] + [
                {"series": transfer + metric + '{' + snapshot +
                 f',transfer="{i}",pvc_uid="{claim}",persistentvolumeclaim="{claim}"}}',
                 "values": "9x18 10x12" if i == 2 and metric == "upload_bytes" else "10x30"}
                for i, claim in enumerate(["one", "one", "two"]) for metric in ("upload_bytes", "expected_bytes")
            ],
            "promql_expr_test": [healthy(incomplete, "14m"), firing(incomplete, "16m", "harbor-state", ("harbor", "two")),
                                 healthy(incomplete, "20m"), firing(inventory, "16m")]})
        # A lost CSI selector must not make the missing Sroster transfer invisible.
        tests.append({
            "input_series": [
                {"series": point + '{' + source + ',schedule="volume-snapshots"}', "values": "1x20"},
                {"series": 'kube_persistentvolumeclaim_created{namespace="sroster",persistentvolumeclaim="sroster-data"}',
                 "values": "1x20"}],
            "promql_expr_test": [firing(incomplete, "16m", "volume-snapshots", ("sroster", "sroster-data"))]})
        # A single missing hook fails even when the volume set is complete.
        for schedule in ("services-weekly", "intraday-services-daily"):
            tests.append({
                "input_series": [
                    {"series": point + '{' + source + f',schedule="{schedule}"}}', "values": "5x30"},
                    {"series": 'kube_customresource_velero_backup_hooks_attempted{' + source + f',schedule="{schedule}"}}',
                     "values": "1x18 2x12"},
                ] + [
                    {"series": metric + f'{{namespace="games",pod="game-{i}",uid="{i}"' + extra + '}',
                     "values": "7x30" if i == 3 and not extra else "1x30"}
                    for i in (1, 2, 3) for metric, extra in [
                        ("kube_pod_created", ""), ("kube_pod_annotations", ',annotation_pre_hook_backup_velero_io_on_error="Fail"')]
                ],
                "promql_expr_test": [firing(incomplete, "16m", schedule), healthy(incomplete, "20m")]})
        check_rules(groups, tests)


if __name__ == "__main__":
    unittest.main()
