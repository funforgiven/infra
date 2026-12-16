"""Offline rendering shared by schema refresh and validation.

Nothing here prints values: failures name only the resource that failed.
"""
import base64
import hashlib
import json
import shutil
import subprocess

import yaml
yaml.SafeLoader.add_constructor("tag:yaml.org,2002:value", lambda loader, node: loader.construct_scalar(node))


def _decrypt_sops(path):
    result = subprocess.run(["sops", "decrypt", str(path)], capture_output=True, check=True)
    return [doc for doc in yaml.safe_load_all(result.stdout) if doc]


def _secret_values(document):
    return document.get("stringData") or {
        k: base64.b64decode(v).decode() for k, v in (document.get("data") or {}).items()
    }

KUBE_VERSION = "1.36.4"
API_VERSIONS = ("monitoring.coreos.com/v1", "monitoring.coreos.com/v1/ServiceMonitor", "monitoring.coreos.com/v1/PodMonitor")
# Flux stages labelled with this stay suspended in the recovery overlay.
RECOVERY_HOLD = ("homelab.internal/recovery", "hold")


def key(document):
    return (document["kind"], document["metadata"].get("namespace", ""), document["metadata"]["name"])


def merge(left, right):
    for name, value in right.items():
        if isinstance(value, dict) and isinstance(left.get(name), dict):
            merge(left[name], value)
        else:
            left[name] = value


def flux_builder(root, flux):
    """Flux dry-runs skip substituteFrom. Supply the same ConfigMap inline over stdin."""
    variables = yaml.safe_load((root / "cluster/waves/cluster-vars.yaml").read_bytes())
    if key(variables) != ("ConfigMap", "flux-system", "cluster-vars") or not variables.get("data"):
        raise ValueError("Missing Flux variables")
    stage = json.dumps({
        "apiVersion": "kustomize.toolkit.fluxcd.io/v1", "kind": "Kustomization",
        "metadata": {"name": "validate", "namespace": "flux-system"},
        "spec": {"postBuild": {"substitute": variables["data"]}},
    }).encode()

    def build(path):
        result = subprocess.run(
            [shutil.which(flux), "build", "kustomization", "validate", "--dry-run", "--in-memory-build",
             "--strict-substitute", "--kustomization-file=/dev/stdin", "--path", str(path)],
            input=stage, capture_output=True, env={},
        )
        if result.returncode:
            raise ValueError("Flux build failed for " + str(path))
        return [document for document in yaml.safe_load_all(result.stdout) if document]

    return build


def verify_vendors(root):
    vendors = json.loads((root / "ops/validation/vendors.json").read_text())
    prefix = root / "vendor/infra" if (root / "vendor/infra/cluster").is_dir() else root
    for entry in vendors["files"]:
        target = prefix / entry["file"]
        if not target.is_file():
            target = root / entry["file"]
        if hashlib.sha256(target.read_bytes()).hexdigest() != entry["localSHA256"]:
            raise ValueError("vendored manifest checksum mismatch: " + entry["file"])
    return vendors


def render(kustomize, path):
    result = subprocess.run([kustomize, "build", str(path)], capture_output=True)
    if result.returncode:
        raise ValueError("Kustomize build failed: " + str(path))
    return [document for document in yaml.safe_load_all(result.stdout) if document]


def entrypoints(root, build, private_overlay=False):
    """Yield (relative path, documents) for every Kustomize entrypoint."""
    root = root.resolve()
    cluster = root / "cluster"
    targets = [path.parent.resolve() for path in sorted(cluster.rglob("kustomization.yaml"))]
    if private_overlay:
        # Include stages sourced directly from the public pin, in Flux order.
        documents = build(cluster)
        yield "cluster", documents
        stages = [(root / doc["spec"]["path"]).resolve() for doc in documents
                  if doc["kind"] == "Kustomization" and doc["metadata"]["name"] != "flux-system"]
        targets = [cluster / "recovery", *stages, *targets]
    for path in dict.fromkeys(targets):
        if not path.is_relative_to(root) or not (path / "kustomization.yaml").is_file():
            raise ValueError("Invalid Flux path")
        if not private_overlay or path != cluster:
            yield str(path.relative_to(root)), build(path)


def decrypted_objects(root):
    """Decrypt cluster SOPS Secrets and ConfigMaps into memory only."""
    objects = {}
    for path in (root / "cluster").rglob("*.sops.yaml"):
        for document in _decrypt_sops(path):
            if document.get("kind") in ["Secret", "ConfigMap"]:
                objects[key(document)] = document
    return objects


def chart_owner(release, objects):
    """Resolve a shared Flux-generated HelmChart to its pinned source release."""
    reference = release["spec"].get("chartRef", {})
    if reference.get("kind") != "HelmChart":
        return release
    namespace = reference.get("namespace", release["metadata"]["namespace"])
    for owner in objects.values():
        if owner["kind"] != "HelmRelease" or "chart" not in owner["spec"]:
            continue
        metadata = owner["metadata"]
        source = owner["spec"]["chart"]["spec"]["sourceRef"]
        if (source.get("namespace", metadata["namespace"]) == namespace
                and reference["name"] == metadata["namespace"] + "-" + metadata["name"]):
            return owner
    raise ValueError("Shared HelmChart has no declared source release: " + reference["name"])


def release_values(release, objects, decrypted=None):
    """Resolve a HelmRelease's valuesFrom and inline values like Flux does."""
    namespace = release["metadata"]["namespace"]
    name = release["metadata"]["name"]
    config = {}
    for reference in release["spec"].get("valuesFrom", []):
        source = (reference["kind"], namespace, reference["name"])
        document = (decrypted or {}).get(source, objects.get(source))
        if document is None and reference.get("optional"):
            continue
        if document is None:
            raise ValueError("Missing valuesFrom resource for " + name)
        if reference.get("targetPath"):
            raise ValueError("Explicit targetPath support required")
        if document.get("sops") or (document["kind"] == "Secret" and source not in (decrypted or {})):
            raise ValueError("Use --decrypt to validate encrypted Helm values")
        values_key = reference.get("valuesKey", "values.yaml")
        if document["kind"] == "Secret":
            payload = _secret_values(document)[values_key]
        else:
            payload = document["data"][values_key]
        merge(config, yaml.safe_load(payload) or {})
    merge(config, release["spec"].get("values", {}))
    return config


def helm_template(helm, release, chart, config):
    name = release["metadata"]["name"]
    command = [helm, "template", release["spec"].get("releaseName", name), str(chart),
               "--namespace", release["spec"].get("targetNamespace", release["metadata"]["namespace"]), "--kube-version", KUBE_VERSION,
               "--include-crds", "--values", "/dev/stdin"]
    for version in API_VERSIONS:
        command += ["--api-versions", version]
    result = subprocess.run(command, input=yaml.safe_dump(config).encode(), capture_output=True)
    if result.returncode:
        raise ValueError("Helm render failed for " + name + "; diagnostics suppressed")
    return [document for document in yaml.safe_load_all(result.stdout) if document]
