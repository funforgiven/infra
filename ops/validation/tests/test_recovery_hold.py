import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validate import require_recovery_hold, require_shared_workload_health


def stage(name, held=False, suspend=False):
    labels = {"homelab.internal/recovery": "hold"} if held else {}
    spec = {"suspend": True} if suspend else {}
    return {"kind": "Kustomization", "metadata": {"name": name, "labels": labels}, "spec": spec}


class RecoveryHold(unittest.TestCase):
    def test_helm_health_matches_effective_workload_checks(self):
        rules = [{"apiVersion": "apps/v1", "kind": kind, "current": "true"}
                 for kind in ("Deployment", "StatefulSet", "DaemonSet")]
        wave = stage("apps")
        wave["spec"]["healthCheckExprs"] = [*rules, {"apiVersion": "v1", "kind": "Node", "current": "true"}]
        release = {"kind": "HelmRelease", "metadata": {"name": "test"}, "spec": {}}
        release["spec"]["healthCheckExprs"] = rules[::-1]
        require_shared_workload_health(wave, [release])
        for broken in ([], rules[1:], rules + [rules[0]], [dict(rules[0], current="false"), *rules[1:]]):
            release["spec"]["healthCheckExprs"] = broken
            with self.assertRaises(ValueError):
                require_shared_workload_health(wave, [release])

    def test_labelled_stages_must_be_suspended(self):
        waves = [stage("ceph", True), stage("media", True), stage("gateway")]
        require_recovery_hold(waves, [stage("ceph", True, True), stage("media", True, True), stage("gateway")])
        with self.assertRaisesRegex(ValueError, "prematurely"):
            require_recovery_hold(waves, [stage("ceph", True, True), stage("media", True), stage("gateway")])

    def test_ceph_cannot_lose_its_label(self):
        with self.assertRaisesRegex(ValueError, "Ceph"):
            require_recovery_hold([stage("ceph"), stage("media", True)], [stage("media", True, True)])

    def test_unlabelled_suspension_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "without the hold label"):
            require_recovery_hold([stage("ceph", True), stage("gateway")],
                                  [stage("ceph", True, True), stage("gateway", suspend=True)])


if __name__ == "__main__":
    unittest.main()
