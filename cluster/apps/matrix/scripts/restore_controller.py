#!/usr/bin/env python3
"""Restore the newest daily Matrix backup into a namespace with denied networking."""

import datetime
import json
import subprocess
import time
import uuid
from pathlib import Path

# Restored workloads, the claims they mount and where the verifier reads them.
WORKLOADS = {
    "matrix-dumps": ("matrix-dumps", "dumps", "/var/lib/matrix/dumps"),
    "matrix-synapse": ("matrix-media", "media", "/var/lib/matrix/media"),
    "matrix-relay": ("matrix-relay", "state", "/var/lib/matrix/relay"),
}
PODS = [workload + "-0" for workload in WORKLOADS]


def run(argv, data=None):
    return subprocess.run(
        ["kubectl", "--cache-dir", "/tmp/kubecache"] + argv,
        input=data,
        capture_output=True,
        check=True,
    ).stdout


def get(namespace, resource, name=None):
    return json.loads(
        run(
            ["-n", namespace, "get", resource]
            + ([name] if name else [])
            + ["-o", "json"]
        )
    )


def apply(document):
    run(["apply", "-f", "-"], json.dumps(document).encode())


def main():
    # Created before even copying registry authentication or restoring resources.
    apply(
        {
            "apiVersion": "networking.k8s.io/v1",
            "kind": "NetworkPolicy",
            "metadata": {
                "name": "matrix-restore-deny-all",
                "namespace": "matrix-restore",
            },
            "spec": {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]},
        }
    )
    now = datetime.datetime.now(datetime.timezone.utc)
    candidates = []
    for backup in get("velero-v2", "backups.velero.io")["items"]:
        if (
            backup["metadata"].get("labels", {}).get("velero.io/schedule-name")
            != "services-daily"
        ):
            continue
        status = backup.get("status", {})
        if status.get("phase") != "Completed" or "matrix" not in backup["spec"].get(
            "includedNamespaces", []
        ):
            continue
        completed = datetime.datetime.fromisoformat(
            status["completionTimestamp"].replace("Z", "+00:00")
        )
        if now - completed < datetime.timedelta(hours=26):
            candidates.append((completed, backup["metadata"]["name"]))
    if not candidates:
        raise ValueError("no recent completed Matrix backup")
    backup_name = max(candidates)[1]
    # Copy the active Matrix image reader into the isolated restore namespace.
    registry = get("matrix", "secret", "matrix-registry")
    registry["metadata"] = {"name": "matrix-registry", "namespace": "matrix-restore"}
    # Client-side apply would duplicate the registry password in an annotation.
    run(
        [
            "apply", "--server-side", "--field-manager=matrix-restore-controller",
            "--force-conflicts", "-f", "-",
        ],
        json.dumps(registry).encode(),
    )
    scripts = {
        "apiVersion": "v1",
        "kind": "ConfigMap",
        "metadata": {"name": "matrix-restore-tools", "namespace": "matrix-restore"},
        "data": {"restore.py": Path("/scripts/restore.py").read_text()},
    }
    apply(scripts)
    run(
        [
            "-n",
            "matrix-restore",
            "delete",
            "jobs",
            "-l",
            "matrix.homelab.internal/qualification=true",
            "--ignore-not-found=true",
        ]
    )
    for resource, names in (
        ("pods", PODS),
        ("pvc", [claim for claim, _, _ in WORKLOADS.values()]),
    ):
        run(
            ["-n", "matrix-restore", "delete", resource]
            + names
            + ["--ignore-not-found=true", "--wait=true"]
        )
    restore_name = "matrix-qualification-" + uuid.uuid4().hex[:12]
    apply(
        {
            "apiVersion": "velero.io/v1",
            "kind": "Restore",
            "metadata": {"name": restore_name, "namespace": "velero-v2"},
            "spec": {
                "backupName": backup_name,
                "includedNamespaces": ["matrix"],
                "namespaceMapping": {"matrix": "matrix-restore"},
                "includedResources": ["pods", "persistentvolumeclaims", "persistentvolumes"],
                "includeClusterResources": False,
                "restorePVs": True,
                "labelSelector": {
                    "matchExpressions": [
                        {
                            "key": "app.kubernetes.io/name",
                            "operator": "In",
                            "values": list(WORKLOADS),
                        }
                    ]
                },
                "resourceModifier": {
                    "kind": "ConfigMap",
                    "name": "matrix-restore-modifiers",
                },
            },
        }
    )
    deadline = time.monotonic() + 4800
    while time.monotonic() < deadline:
        state = (
            get("velero-v2", "restores.velero.io", restore_name)
            .get("status", {})
            .get("phase")
        )
        if state == "Completed":
            break
        if state in ("Failed", "PartiallyFailed", "FailedValidation"):
            raise ValueError("isolated restore failed")
        time.sleep(10)
    else:
        raise ValueError("isolated restore timed out")
    # All restored sleepers co-locate so RWO attachments are shared safely.
    run(
        ["-n", "matrix-restore", "wait", "--for=condition=Ready", "--timeout=15m"]
        + ["pod/" + pod for pod in PODS]
    )
    source_pod = get("matrix", "pod", "matrix-dumps-0")
    image = source_pod["spec"]["containers"][0]["image"]
    job = {
        "apiVersion": "batch/v1",
        "kind": "Job",
        "metadata": {
            "name": restore_name,
            "namespace": "matrix-restore",
            "labels": {"matrix.homelab.internal/qualification": "true"},
        },
        "spec": {
            "backoffLimit": 0,
            "activeDeadlineSeconds": 900,
            "template": {
                "metadata": {
                    "labels": {"matrix.homelab.internal/restore-cohort": "matrix"}
                },
                "spec": {
                    "automountServiceAccountToken": False,
                    "restartPolicy": "Never",
                    "imagePullSecrets": [{"name": "matrix-registry"}],
                    "securityContext": {
                        "fsGroup": 1000,
                        "seccompProfile": {"type": "RuntimeDefault"},
                    },
                    "affinity": {
                        "podAffinity": {
                            "requiredDuringSchedulingIgnoredDuringExecution": [
                                {
                                    "topologyKey": "kubernetes.io/hostname",
                                    "labelSelector": {
                                        "matchLabels": {
                                            "matrix.homelab.internal/restore-cohort": "matrix"
                                        }
                                    },
                                }
                            ]
                        }
                    },
                    "containers": [
                        {
                            "name": "verify",
                            "image": image,
                            "command": ["python", "/scripts/restore.py"],
                            "resources": {
                                "requests": {"cpu": "100m", "memory": "256Mi"},
                                "limits": {"cpu": "1", "memory": "1Gi"},
                            },
                            "securityContext": {
                                "runAsNonRoot": True,
                                "runAsUser": 1000,
                                "runAsGroup": 1000,
                                "allowPrivilegeEscalation": False,
                                "readOnlyRootFilesystem": True,
                                "capabilities": {"drop": ["ALL"]},
                            },
                            "volumeMounts": [
                                {"name": name, "mountPath": path, "readOnly": True}
                                for _, name, path in WORKLOADS.values()
                            ]
                            + [
                                {
                                    "name": "scripts",
                                    "mountPath": "/scripts",
                                    "readOnly": True,
                                }
                            ]
                            + [{"name": "tmp", "mountPath": "/tmp"}],
                        }
                    ],
                    "volumes": [
                        {"name": name, "persistentVolumeClaim": {"claimName": claim}}
                        for claim, name, _ in WORKLOADS.values()
                    ]
                    + [
                        {
                            "name": "scripts",
                            "configMap": {"name": "matrix-restore-tools"},
                        },
                        {"name": "tmp", "emptyDir": {}},
                    ],
                },
            },
        },
    }
    apply(job)
    run(
        [
            "-n",
            "matrix-restore",
            "wait",
            "--for=condition=Complete",
            "job/" + restore_name,
            "--timeout=15m",
        ]
    )
    print("Matrix isolated restore qualification completed.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit(
            "Matrix isolated restore failed; secret-bearing diagnostics suppressed."
        ) from None
