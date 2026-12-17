#!/usr/bin/env python3
"""Validate all prepared Kustomize resources with kubeconform and domain invariants.

No cluster or provider calls. Optional Helm rendering uses an existing local
chart cache. Secret values and schema failure instances are never printed.
"""
import argparse
from graphlib import TopologicalSorter
import gzip
import hashlib
from ipaddress import IPv4Address
import json
import re
import subprocess
import tempfile
from pathlib import Path

import yaml

from manifests import (
    RECOVERY_HOLD,
    chart_source,
    decrypted_objects,
    entrypoints as rendered_entrypoints,
    flux_builder,
    helm_template,
    key,
    release_values,
    unpack_chart,
    verify_vendors,
)

SCHEMA_PATH_RE = re.compile(r"at '([^']*)'")


def normalize_schema(schema):
    if not isinstance(schema, dict):
        return
    if schema.get("x-kubernetes-int-or-string") or schema.get("format") == "int-or-string":
        schema.pop("type", None)
        schema.pop("format", None)
        schema["oneOf"] = [{"type": "string"}, {"type": "integer"}]
    if schema.get("nullable") and "type" in schema:
        value = schema["type"]
        schema["type"] = value + ["null"] if isinstance(value, list) else [value, "null"]
    if schema.get("type") == "object" and "properties" in schema and not schema.get("x-kubernetes-preserve-unknown-fields"):
        schema.setdefault("additionalProperties", False)
    if "$ref" in schema and isinstance(schema["$ref"], str) and schema["$ref"].startswith("#/definitions/"):
        schema["$ref"] = "_definitions.json" + schema["$ref"]
    for k, value in list(schema.items()):
        if k in ("properties", "definitions", "patternProperties") and isinstance(value, dict):
            for item in value.values():
                normalize_schema(item)
        elif k in ("items", "additionalProperties", "not"):
            normalize_schema(value)
        elif k in ("allOf", "anyOf", "oneOf") and isinstance(value, list):
            for item in value:
                normalize_schema(item)


def write_schema_dir(bundle, directory):
    definitions = bundle["definitions"]
    for definition in definitions.values():
        normalize_schema(definition)
    (directory / "_definitions.json").write_text(json.dumps({"definitions": definitions}, separators=(",", ":")))
    for gvk, schema in bundle["schemas"].items():
        api_version, kind = gvk.split(":", 1)
        group, version = api_version.split("/", 1) if "/" in api_version else (api_version, api_version)
        normalize_schema(schema)
        (directory / f"{group}_{kind.lower()}_{version}.json").write_text(json.dumps(schema, separators=(",", ":")))


def omit_null_fields(value):
    """Match API decoding of omitted optional fields; required nulls still fail."""
    if isinstance(value, dict):
        return {k: omit_null_fields(item) for k, item in value.items() if item is not None}
    if isinstance(value, list):
        return [omit_null_fields(item) for item in value]
    return value


def sanitize_for_schema(document):
    cleaned = omit_null_fields(document)
    cleaned.pop("sops", None)
    if cleaned.get("kind") == "Secret":
        # SOPS ciphertext is not Kubernetes base64; redact before passing to kubeconform.
        if "data" in cleaned:
            cleaned["data"] = {k: "AA==" for k in cleaned["data"]}
        if "stringData" in cleaned:
            cleaned["stringData"] = {k: "REDACTED" for k in cleaned["stringData"]}
    return cleaned


def run_kubeconform(kubeconform, schema_dir, batches):
    """Validate rendered manifest batches with upstream kubeconform -strict."""
    failures = []
    checked = 0
    with tempfile.TemporaryDirectory() as docs_tmp:
        docs_dir = Path(docs_tmp)
        file_sources = {}
        for idx, (source, documents) in enumerate(batches):
            if not documents:
                continue
            target = docs_dir / f"{idx:04d}.yaml"
            target.write_text(yaml.safe_dump_all(documents, sort_keys=False))
            file_sources[str(target)] = source
            checked += len(documents)
        if not file_sources:
            return checked, failures
        location = str(schema_dir) + "/{{ .Group }}_{{ .ResourceKind }}_{{ .ResourceAPIVersion }}.json"
        result = subprocess.run(
            [kubeconform, "-strict", "-schema-location", location, "-summary", "-output", "json", *file_sources],
            capture_output=True,
            text=True,
        )
        if result.returncode not in (0, 1) or not result.stdout.strip():
            raise ValueError("kubeconform execution failed")
        report = json.loads(result.stdout)
        for entry in report.get("resources") or []:
            status = entry.get("status")
            if status == "statusValid":
                continue
            source = file_sources.get(entry.get("filename", ""), entry.get("filename", ""))
            identity = f"{entry.get('version', '?')}:{entry.get('kind', '?')} {entry.get('name', '?')}"
            msg = entry.get("msg", "")
            if status == "statusError" and "could not find schema" in msg:
                failures.append(f"{source}: missing schema {identity}")
            else:
                # Never echo full error messages that could contain field values.
                match = SCHEMA_PATH_RE.search(msg)
                detail = f" field {match.group(1)}" if match else ""
                failures.append(f"{source}: {identity}{detail} failed kubeconform ({status})")
        if not failures and (result.returncode or report["summary"]["valid"] != checked):
            raise ValueError("Incomplete kubeconform validation")
    return checked, failures


def require_bounded_postgres_wal(objects):
    """Keep an offline replica's WAL budget within half its storage volume."""
    units = {"MB": 2**20, "GB": 2**30, "TB": 2**40, "Mi": 2**20, "Gi": 2**30, "Ti": 2**40}
    for document in objects.values():
        if document.get("apiVersion") != "postgresql.cnpg.io/v1" or document.get("kind") != "Cluster":
            continue
        spec = document["spec"]
        if spec.get("instances", 1) < 2:
            continue
        name = document["metadata"]["name"]
        limit = str(spec.get("postgresql", {}).get("parameters", {}).get("max_slot_wal_keep_size", ""))
        wal = re.fullmatch(r"([1-9][0-9]*)\s*(MB|GB|TB)", limit)
        storage = spec.get("walStorage") or spec.get("storage", {})
        disk = re.fullmatch(r"([1-9][0-9]*)(Mi|Gi|Ti)", storage.get("size", ""))
        if not wal or not disk:
            raise ValueError(name + ": replicated PostgreSQL requires an explicit finite WAL budget and volume size")
        if int(wal[1]) * units[wal[2]] > int(disk[1]) * units[disk[2]] // 2:
            raise ValueError(name + ": replica WAL budget exceeds half its storage volume")


def require_snapshot_support(objects):
    if any(d["kind"] == "VolumeSnapshotClass" for d in objects.values()):
        required_snapshot_crds = {
            "volumesnapshots.snapshot.storage.k8s.io",
            "volumesnapshotcontents.snapshot.storage.k8s.io",
            "volumesnapshotclasses.snapshot.storage.k8s.io",
        }
        declared_crds = {d["metadata"]["name"] for d in objects.values() if d["kind"] == "CustomResourceDefinition"}
        if not required_snapshot_crds <= declared_crds:
            raise ValueError("Snapshot backup requires installed snapshot API CRDs")
        if ("Deployment", "kube-system", "snapshot-controller") not in objects:
            raise ValueError("Snapshot backup requires its independent controller")
        drivers = objects[("HelmRelease", "rook-ceph", "ceph-csi-drivers")]
        if drivers["spec"]["values"]["drivers"]["rbd"]["snapshotPolicy"] != "volumeSnapshot":
            raise ValueError("Snapshot backup requires enabled RBD CSI snapshots")


def require_inventory_copies(inventory, objects):
    """Manifests that cannot read hosts/inventory.json must repeat it exactly."""
    cluster, hosts = inventory["cluster"], inventory["hosts"]
    values = yaml.safe_load(objects[("ConfigMap", "kube-system", "cilium-values")]["data"]["values.yaml"])
    if values["k8sServiceHost"] != cluster["apiVip"]:
        raise ValueError("Cilium API host differs from the inventory VIP")
    api_name = cluster["apiName"]
    suffix = "." + api_name.partition(".")[2]
    if not suffix.startswith(".mgmt."):
        raise ValueError("Cluster apiName must include .mgmt.<zone>")
    # The workstation and CoreDNS consume the same file. Never shadow an app or issuer.
    data = objects[("ConfigMap", "network-services", "internal-coredns")]["data"]
    records = {}
    for line in data["management.hosts"].splitlines():
        address, fqdn = line.split()
        if (fqdn in records or not fqdn.endswith(suffix) or not IPv4Address(address).is_private
                or not re.fullmatch(r"[a-z0-9-]+", fqdn.removesuffix(suffix))):
            raise ValueError("Invalid or duplicate management DNS record")
        records[fqdn] = address
    expected = {name + suffix: host["management"] for name, host in hosts.items()}
    expected[api_name] = cluster["apiVip"]
    if not expected.items() <= records.items():
        raise ValueError("Internal DNS records differ from the inventory")
    nodes = {d["metadata"]["name"]: d["metadata"].get("annotations", {}).get("network.rook.io/mon-ip") for d in objects.values() if d["kind"] == "Node"}
    if nodes != {name: host["ceph"] for name, host in hosts.items()}:
        raise ValueError("Ceph monitor addresses differ from the inventory")


def require_shared_workload_health(waves):
    """HelmRelease waits must judge workloads exactly as the stage health checks do."""
    for wave in waves:
        stage = {(e["apiVersion"], e["kind"]): e for e in wave["spec"].get("healthCheckExprs", [])}
        patches = [p for p in wave["spec"].get("patches", []) if p.get("target", {}).get("kind") == "HelmRelease"]
        if len(patches) != 1:
            raise ValueError(wave["metadata"]["name"] + ": stage must patch HelmRelease health checks once")
        for expression in yaml.safe_load(patches[0]["patch"])[0]["value"]:
            if stage.get((expression["apiVersion"], expression["kind"])) != expression:
                raise ValueError(wave["metadata"]["name"] + ": HelmRelease health for " + expression["kind"] + " differs from the stage check")


def require_recovery_hold(waves, recovery):
    """Every stage labelled for recovery hold must be suspended by the overlay."""
    label, value = RECOVERY_HOLD
    held = {d["metadata"]["name"] for d in waves if d["metadata"].get("labels", {}).get(label) == value}
    if "ceph" not in held:
        raise ValueError("Ceph must stay held in the recovery overlay")
    paused = {d["metadata"]["name"] for d in recovery if d["kind"] == "Kustomization" and d["spec"].get("suspend")}
    if not held <= paused:
        raise ValueError("Recovery overlay releases Ceph or stateful applications prematurely")
    if paused - held:
        raise ValueError("Recovery overlay suspends stages without the hold label")


def collect_documents(document, source, batches):
    cleaned = sanitize_for_schema(document)
    batches.setdefault(source, []).append(cleaned)
    if cleaned.get("kind") == "ConfigMap":
        for name, value in (cleaned.get("data") or {}).items():
            if not name.endswith((".yaml", ".json")):
                continue
            try:
                embedded = list(yaml.safe_load_all(value))
            except yaml.YAMLError:
                continue
            for item in embedded:
                if isinstance(item, dict) and all(k in item for k in ("apiVersion", "kind", "metadata")):
                    collect_documents(item, source + " embedded " + name, batches)


def validate(root, flux, helm_cache=None, decrypt=False, helm="helm", private_overlay=False, kubeconform="kubeconform"):
    _, vendor_digest = verify_vendors(root)
    provenance = json.loads((root / "ops/validation/sources.json").read_text())
    raw = gzip.decompress((root / "ops/validation/schemas.json.gz").read_bytes())
    if vendor_digest != provenance["vendorsSHA256"] or hashlib.sha256(raw).hexdigest() != provenance["bundleSHA256"]:
        raise ValueError("Offline schema bundle or vendored inputs differ from the recorded hashes")
    bundle = json.loads(raw)
    all_objects = {}
    entrypoints = dict(rendered_entrypoints(root, flux_builder(root, flux), private_overlay=private_overlay))
    batches = {}
    for source, objects in entrypoints.items():
        for document in objects:
            collect_documents(document, source, batches)
            all_objects[key(document)] = document

    helm_count = 0
    releases = [d for d in all_objects.values() if d["kind"] == "HelmRelease"]
    secrets = decrypted_objects(root, releases) if helm_cache and decrypt else None
    for release in releases:
        name, pin = chart_source(release, all_objects)
        source = provenance["charts"].get(name, {})
        if not pin.items() <= source.items():
            raise ValueError("Stale chart provenance for " + name)
        if helm_cache:
            with tempfile.TemporaryDirectory() as temp:
                path = unpack_chart(helm_cache, source, Path(temp))
                values = release_values(release, all_objects, secrets)
                for document in helm_template(helm, release, path, values):
                    collect_documents(document, "Helm " + name, batches)
                    helm_count += 1

    with tempfile.TemporaryDirectory() as schema_tmp:
        schema_dir = Path(schema_tmp)
        write_schema_dir(bundle, schema_dir)
        checked, failures = run_kubeconform(kubeconform, schema_dir, batches.items())

    waves = [d for d in entrypoints["cluster"] if d["kind"] == "Kustomization" and d["metadata"]["name"] != "flux-system"]
    graph = {d["metadata"]["name"]: {dep["name"] for dep in d["spec"].get("dependsOn", [])} for d in waves}
    missing = set().union(*graph.values()) - graph.keys()
    if missing:
        raise ValueError("Missing Flux dependencies: " + ", ".join(sorted(missing)))
    TopologicalSorter(graph).prepare()  # Raises CycleError before accepting any stage.
    for wave in waves:
        path = (root / wave["spec"]["path"]).resolve()
        if not path.is_relative_to(root.resolve()) or not (path / "kustomization.yaml").is_file():
            raise ValueError("Invalid Flux path")
    require_recovery_hold(waves, entrypoints["cluster/recovery"])
    require_shared_workload_health(waves)
    storage = {d["metadata"]["name"] for d in all_objects.values() if d["kind"] == "StorageClass"}

    def inspect(value):
        if isinstance(value, dict):
            for k, item in value.items():
                if k in ["storageClassName", "storageClass"] and isinstance(item, str) and item and item not in storage:
                    failures.append("Unknown direct storage class: " + item)
                inspect(item)
        elif isinstance(value, list):
            for item in value:
                inspect(item)

    for d in all_objects.values():
        if d["kind"] not in ["CustomResourceDefinition", "HelmRelease"]:
            inspect(d)
    require_snapshot_support(all_objects)
    require_bounded_postgres_wal(all_objects)
    inventory_path = root / "nix/hosts/cluster/inventory.json"
    if not inventory_path.is_file():
        inventory_path = root / "nix/hosts/cluster/inventory.example.json"
    require_inventory_copies(json.loads(inventory_path.read_text()), all_objects)

    for failure in sorted(set(failures)):
        print(failure)
    print(json.dumps({"entrypoints": len(entrypoints), "fluxStages": len(graph), "validatedResources": checked, "helmResources": helm_count, "failures": len(failures)}))
    return 1 if failures else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository-root", type=Path, default=Path.cwd())
    parser.add_argument("--flux", default="flux")
    parser.add_argument("--kubeconform", default="kubeconform")
    parser.add_argument("--helm", default="helm")
    parser.add_argument("--helm-cache", type=Path)
    parser.add_argument("--decrypt", action="store_true")
    parser.add_argument("--private-overlay", action="store_true")
    args = parser.parse_args()
    return validate(
        args.repository_root,
        args.flux,
        args.helm_cache,
        args.decrypt,
        args.helm,
        private_overlay=args.private_overlay,
        kubeconform=args.kubeconform,
    )


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        raise SystemExit("Validation could not complete (" + type(error).__name__ + "); value-bearing diagnostics suppressed.") from None
