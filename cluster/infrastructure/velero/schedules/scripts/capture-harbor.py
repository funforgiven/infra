#!/usr/bin/env python3
"""Take a cold Harbor backup and restore its original Helm and replica settings."""

import argparse
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import time
import uuid

CLAIMS = {"harbor-database", "harbor-registry"}
DATABASE = "statefulset/harbor-database"
WRITERS = ("deployment/harbor-core", "deployment/harbor-jobservice", "deployment/harbor-registry")
RELEASE = "helmrelease.helm.toolkit.fluxcd.io/harbor"
BACKUPS = "velero-v2"
LOCK = "backup.homelab.internal/harbor-capture"


def kubectl(*args, namespace="harbor", body=None):
    result = subprocess.run(
        [options.kubectl, "-n", namespace, *args],
        input=None if body is None else json.dumps(body).encode(), stdout=subprocess.PIPE, check=True,
    )
    return result.stdout


def get(resource, *args, namespace="harbor"):
    return json.loads(kubectl("get", resource, *args, "-o", "json", namespace=namespace))


def wait(check, description, seconds=600):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(3)
    raise TimeoutError(description)


def scale(resource, target):
    obj = get(resource)
    old = obj["spec"]["replicas"]
    if obj["metadata"]["uid"] != state["objects"][resource]["uid"]:
        raise RuntimeError(f"Workload identity changed: {resource}")
    if old not in (0, state["objects"][resource]["replicas"]):
        raise RuntimeError(f"Replica count changed outside this backup: {resource}")
    if old != target:
        kubectl("scale", resource, f"--current-replicas={old}", f"--replicas={target}")


def no_pods(resource):
    labels = get(resource)["spec"]["selector"]["matchLabels"]
    selector = ",".join(f"{key}={value}" for key, value in labels.items())
    return not get("pods", "-l", selector)["items"]


def restore_workloads():
    current = get(RELEASE)
    if current["metadata"]["uid"] != state["release_uid"]:
        raise RuntimeError("Harbor release identity changed")
    owner = current["metadata"].get("annotations", {}).get(LOCK)
    if owner is None and current["spec"].get("suspend", False) == state["prior_suspended"]:
        for ref, initial in state["objects"].items():
            obj = get(ref)
            if (obj["metadata"]["uid"], obj["spec"]["replicas"]) != (initial["uid"], initial["replicas"]):
                raise RuntimeError("The capture lock is absent and Harbor has changed")
        options.state_file.unlink()
        return
    if owner != state["lock"]:
        raise RuntimeError("This recovery state does not own the Harbor capture lock")
    try:
        for resource in (DATABASE, *WRITERS):
            scale(resource, state["objects"][resource]["replicas"])
        for resource in (DATABASE, *WRITERS):
            kubectl("rollout", "status", resource, "--timeout=10m")
    finally:
        if not state["prior_suspended"] and get(RELEASE)["spec"].get("suspend"):
            kubectl("patch", RELEASE, "--type=merge", "-p", '{"spec":{"suspend":null}}')
    pointer = "/metadata/annotations/" + LOCK.replace("/", "~1")
    patch = [{"op": "test", "path": pointer, "value": owner}, {"op": "remove", "path": pointer}]
    kubectl("patch", RELEASE, "--type=json", "-p", json.dumps(patch))
    print("Harbor replicas and Helm reconciliation restored", flush=True)
    options.state_file.unlink()


def transfers():
    return get("datauploads.velero.io", "-l", f"velero.io/backup-name={options.backup}", namespace=BACKUPS)["items"]


def snapshots_ready():
    backup = get(f"backups.velero.io/{options.backup}", namespace=BACKUPS)
    if backup.get("status", {}).get("phase") in {"FailedValidation", "Failed", "PartiallyFailed"}:
        raise RuntimeError(f"Backup failed: {options.backup}")
    found = {}
    for item in transfers():
        spec, status = item["spec"], item.get("status", {})
        if spec["sourceNamespace"] != "harbor" or spec["sourcePVC"] not in CLAIMS:
            raise RuntimeError("Unexpected PVC in the Harbor backup")
        if spec["sourcePVC"] in found or status.get("phase") in {"Failed", "Canceled"}:
            raise RuntimeError("Duplicate or failed Harbor snapshot transfer")
        # InProgress transfers read the already-prepared CSI snapshot, independent of live writes.
        found[spec["sourcePVC"]] = status.get("phase") in {"InProgress", "Completed"}
    return found.keys() == CLAIMS and all(found.values())


def complete():
    if not snapshots_ready():
        return False
    status = get(f"backups.velero.io/{options.backup}", namespace=BACKUPS).get("status", {})
    if status.get("phase") != "Completed":
        return False
    for item in transfers():
        status = item["status"]
        if status["phase"] != "Completed" or status["progress"]["bytesDone"] <= 0:
            raise RuntimeError("Harbor data transfer incomplete")
        print(item["spec"]["sourcePVC"], item["metadata"]["name"], status["snapshotID"], status["progress"]["bytesDone"])
    return True


def backup_spec():
    spec = get("schedules.velero.io/harbor-state", namespace=BACKUPS)["spec"]["template"]
    if (spec["includedNamespaces"] != ["harbor"] or set(spec["includedResources"]) !=
            {"persistentvolumeclaims", "persistentvolumes"} or not spec["snapshotMoveData"] or
            spec["labelSelector"] != {"matchLabels": {"backup.homelab.internal/harbor-state": "true"}}):
        raise RuntimeError("Unexpected Harbor backup schedule")
    claims = get("pvc", "-l", "backup.homelab.internal/harbor-state=true")["items"]
    if {c["metadata"]["name"] for c in claims} != CLAIMS or any(c["status"]["phase"] != "Bound" for c in claims):
        raise RuntimeError("Expected two bound Harbor state volumes")
    return spec


def capture():
    spec = backup_spec()
    if kubectl("get", f"backups.velero.io/{options.backup}", "--ignore-not-found", "-o", "name", namespace=BACKUPS):
        raise RuntimeError("Choose a new backup name")
    release = get(RELEASE)
    expected_url = f"https://harbor.cloud.{os.environ.get('CLUSTER_DOMAIN', 'example.invalid')}"
    if release["spec"]["values"]["externalURL"] != expected_url:
        raise RuntimeError("Unexpected Harbor release URL")
    if any(c["type"] == "Reconciling" and c["status"] == "True" for c in release.get("status", {}).get("conditions", [])):
        raise RuntimeError("Wait for the current Harbor Helm reconciliation to finish")
    if release["metadata"].get("annotations", {}).get(LOCK):
        raise RuntimeError("Another Harbor capture already holds the release lock")
    state.update(release_uid=release["metadata"]["uid"], prior_suspended=release["spec"].get("suspend", False),
                 objects={}, backup=options.backup, lock=str(uuid.uuid4()))
    for resource in (DATABASE, *WRITERS):
        obj = get(resource)
        state["objects"][resource] = {"uid": obj["metadata"]["uid"], "replicas": obj["spec"]["replicas"]}
    # Persist the original values before the first mutation. A hard kill can be
    # recovered using --resume with this file on the original workstation.
    with os.fdopen(os.open(options.state_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump(state, f)
        f.flush()
        os.fsync(f.fileno())
    directory = os.open(options.state_file.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    # Acquire the live lock and suspend reconciliation in one conditional write.
    # An overlapping operator that read the same release gets a version conflict.
    patch = {"metadata": {"resourceVersion": release["metadata"]["resourceVersion"],
                          "annotations": {LOCK: state["lock"]}}, "spec": {"suspend": True}}
    try:
        kubectl("patch", RELEASE, "--type=merge", "-p", json.dumps(patch))
    except BaseException:
        if get(RELEASE)["metadata"].get("annotations", {}).get(LOCK) == state["lock"]:
            restore_workloads()
        else:
            options.state_file.unlink()
        raise
    try:
        for resource in WRITERS:
            scale(resource, 0)
        wait(lambda: all(no_pods(resource) for resource in WRITERS), "Harbor writers did not stop")
        scale(DATABASE, 0)
        wait(lambda: no_pods(DATABASE), "Harbor PostgreSQL did not stop")
        # A new Job or workload concurrently using either claim invalidates the cold capture.
        for pod in get("pods")["items"]:
            if any(v.get("persistentVolumeClaim", {}).get("claimName") in CLAIMS for v in pod["spec"].get("volumes", [])):
                raise RuntimeError("Another pod still mounts Harbor state")
        print("Harbor writers and database stopped before both snapshots", flush=True)
        kubectl("create", "-f", "-", namespace=BACKUPS, body={"apiVersion": "velero.io/v1", "kind": "Backup",
                "metadata": {"name": options.backup, "namespace": BACKUPS}, "spec": spec})
        wait(snapshots_ready, "Harbor snapshots were not both prepared")
    finally:
        restore_workloads()
    wait(complete, "Harbor backup did not finish", seconds=4 * 3600)
    print(f"{options.backup} completed", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backup", help="unique Velero backup name")
    parser.add_argument("--state-file", required=True, type=Path, help="private local recovery state path")
    parser.add_argument("--kubectl", default="kubectl", help="kubectl executable or trusted context wrapper")
    parser.add_argument("--resume", action="store_true", help="restore only the original replicas and release settings")
    options = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9](?:[-a-z0-9]*[a-z0-9])?", options.backup):
        parser.error("Invalid Kubernetes backup name")
    def interrupt(_signum, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    state = {}
    if options.resume:
        state = json.loads(options.state_file.read_text())
        if state["backup"] != options.backup:
            parser.error("State belongs to another backup name")
        restore_workloads()
    else:
        capture()
