"""Offline rendering shared by schema refresh and validation.

Nothing here prints values: failures name only the resource that failed.
"""
import base64
import copy
import hashlib
import json
from pathlib import Path
import re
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
SUBSTITUTE_ANNOTATION = "kustomize.toolkit.fluxcd.io/substitute"
VAR_PATTERN = re.compile(r"\$\{([^}]+)\}")

EXAMPLE_SUBSTITUTE_VARS = {
    "CLUSTER_DOMAIN": "example.invalid",
    "CLUSTER_DOMAIN_REGEX": r"example\.invalid",
    "CLUSTER_BRAND": "Homelab",
    "ACME_EMAIL": "admin@example.invalid",
    "ALERT_EMAIL": "alerts@example.invalid",
    "GCP_MONITORING_PROJECT_ID": "homelab-monitoring-example",
    "MEDIA_OWNER_EMAIL": "owner@example.invalid",
    "R2_ENDPOINT": "https://0123456789abcdef0123456789abcdef.r2.cloudflarestorage.com",
    "R2_ENDPOINT_HOST": "0123456789abcdef0123456789abcdef.r2.cloudflarestorage.com",
    "R2_VELERO_BUCKET": "homelab-example-homelab-velero",
    "R2_ZITADEL_BUCKET": "homelab-example-homelab-zitadel",
    "R2_NETBIRD_BUCKET": "homelab-example-homelab-netbird",
    "ZITADEL_INFRA_PROJECT_ID": "000000000000000000",
    "HOME_WAN_IPV4": "198.51.100.10",
    "CLUSTER_TIMEZONE": "UTC",
    "CLUSTER_COUNTRY": "US",
    "CLUSTER_CURRENCY": "USD",
    "FACTORIO_SERVER_TAG": "homelab",
    "CLUSTER_API_VIP": "10.0.20.128",
    "CLUSTER_DNS_VIP": "10.0.20.129",
    "CLUSTER_MGMT_GW_VIP": "10.0.20.131",
    "CLUSTER_SERVICES_GW_VIP": "10.0.40.122",
    "CLUSTER_PUBLIC_GW_VIP": "10.0.40.128",
    "CLUSTER_NETBIRD_STUN_VIP": "10.0.40.129",
    "CLUSTER_HA_VIP": "10.0.40.120",
    "CLUSTER_FACTORIO_VIP": "10.0.40.123",
    "CLUSTER_VALHEIM_VIP": "10.0.40.124",
    "CLUSTER_BEAMNG_VIP": "10.0.40.125",
    "CLUSTER_UNIFI_IP": "10.0.40.127",
    "CLUSTER_UNIFI_MAC_PRIMARY": "02:00:00:00:01:27",
    "CLUSTER_UNIFI_MAC_SECONDARY": "02:00:00:00:01:28",
    "CLUSTER_POD_CIDR": "10.244.0.0/16",
    "CLUSTER_CEPH_CIDR": "10.0.30.0/24",
    "CLUSTER_LAN_CIDR": "10.0.10.0/24",
    "CLUSTER_MGMT_CIDR": "10.0.20.0/24",
    "CLUSTER_VPN_ADMIN_CIDR": "10.0.91.0/24",
    "CLUSTER_VPN_WORKSTATION_IP": "10.0.91.2",
    "CLUSTER_WORKSTATION_IP": "10.0.10.20",
    "CLUSTER_WINDOWS_HOST_IP": "10.0.10.106",
    "CLUSTER_NODE_1_MGMT_IP": "10.0.20.10",
    "CLUSTER_NODE_2_MGMT_IP": "10.0.20.11",
    "CLUSTER_NODE_3_MGMT_IP": "10.0.20.12",
    "CLUSTER_IOT_HA_IP": "10.0.50.10",
    "CLUSTER_IOT_THREAD_IP": "10.0.50.11",
    "CLUSTER_NETBIRD_SERVICE_IP": "10.96.0.80",
    "CLUSTER_METALLB_SERVICES_RANGE": "10.0.40.122-10.0.40.125",
    "CLUSTER_METALLB_PUBLIC_RANGE": "10.0.40.128-10.0.40.129",
    "CLUSTER_MGMT_VLAN": "20",
    "CLUSTER_SERVICES_VLAN": "40",
    "CLUSTER_IOT_VLAN": "50",
    "GITHUB_OWNER": "example-owner",
    "ATTIC_PUBLIC_KEY": "homelab:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
}


def key(document):
    return (document["kind"], document["metadata"].get("namespace", ""), document["metadata"]["name"])


def merge(left, right):
    for name, value in right.items():
        if isinstance(value, dict) and isinstance(left.get(name), dict):
            merge(left[name], value)
        else:
            left[name] = value


def load_substitute_vars(root):
    """Load real Flux postBuild vars from cluster/waves/cluster-vars.yaml if present, else example defaults."""
    for rel in ("cluster/waves/cluster-vars.yaml", "cluster/cluster-vars.yaml"):
        vars_file = root / rel
        if vars_file.is_file():
            doc = yaml.safe_load(vars_file.read_text())
            if isinstance(doc, dict) and doc.get("kind") == "ConfigMap" and isinstance(doc.get("data"), dict):
                return {str(k): str(v) for k, v in doc["data"].items()}
    return dict(EXAMPLE_SUBSTITUTE_VARS)


def apply_postbuild_substitute(document, variables, source=""):
    """Simulate Flux postBuild.substituteFrom and reject unguarded unknown ${...} expressions."""
    annotations = (document.get("metadata") or {}).get("annotations") or {}
    if annotations.get(SUBSTITUTE_ANNOTATION) == "disabled":
        return document
    # Never run postBuild substitution on SOPS-encrypted Secrets or Flux CRDs themselves.
    if document.get("kind") == "CustomResourceDefinition":
        return document

    identity = (
        f"{document.get('kind', '?')} "
        f"{(document.get('metadata') or {}).get('namespace', '')}/"
        f"{(document.get('metadata') or {}).get('name', '')}"
    )

    def sub_str(text):
        if "${" not in text:
            return text
        def repl(match):
            expr = match.group(1)
            if expr in variables:
                return variables[expr]
            raise ValueError(
                f"{source}: {identity} contains unguarded postBuild variable ${{{expr}}}; "
                "add to cluster-vars or annotate with kustomize.toolkit.fluxcd.io/substitute: disabled"
            )
        return VAR_PATTERN.sub(repl, text)

    def walk(node):
        if isinstance(node, dict):
            return {k: (v if k == "sops" else walk(v)) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(item) for item in node]
        if isinstance(node, str):
            return sub_str(node)
        return node

    return walk(copy.deepcopy(document))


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


def entrypoints(root, kustomize, private_overlay=False):
    """Yield (relative path, documents) for every Kustomize entrypoint."""
    if not private_overlay:
        for path in sorted((root / "cluster").rglob("kustomization.yaml")):
            yield str(path.parent.relative_to(root)), render(kustomize, path.parent)
        return

    seen = set()
    targets = [root / "cluster", root / "cluster/recovery"]
    root_docs = render(kustomize, root / "cluster")
    for doc in root_docs:
        if doc.get("kind") == "Kustomization" and doc.get("metadata", {}).get("name") != "flux-system":
            stage_path = (root / doc["spec"]["path"]).resolve()
            targets.append(stage_path)
    for path in sorted((root / "cluster").rglob("kustomization.yaml")):
        targets.append(path.parent.resolve())
    for target in targets:
        resolved = target.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        yield str(resolved.relative_to(root.resolve())), render(kustomize, resolved)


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
        if document.get("sops") or (document["kind"] == "Secret" and decrypted is None):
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
