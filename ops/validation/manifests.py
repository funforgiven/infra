"""Offline rendering shared by schema refresh and validation.

Nothing here prints values: failures name only the resource that failed.
"""
import base64
import hashlib
import io
import json
import re
import shutil
import subprocess
import tarfile
import tempfile
import traceback
from pathlib import Path

import yaml
yaml.SafeLoader.add_constructor("tag:yaml.org,2002:value", lambda loader, node: loader.construct_scalar(node))


def failure_location(error):
    """Report the failing step without echoing value-bearing diagnostics."""
    site = traceback.extract_tb(error.__traceback__)[-1]
    return f"{Path(site.filename).name}:{site.lineno} ({site.name}, {type(error).__name__})"


def _decrypt_sops(path):
    result = subprocess.run(["sops", "decrypt", str(path)], capture_output=True, check=True)
    return [doc for doc in yaml.safe_load_all(result.stdout) if doc]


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


def verify_vendors(root):
    vendors = json.loads((root / "ops/validation/vendors.json").read_text())
    prefix = root / "vendor/infra" if (root / "vendor/infra/cluster").is_dir() else root
    for entry in vendors["files"]:
        target = prefix / entry["file"]
        if not target.is_file():
            target = root / entry["file"]
        if hashlib.sha256(target.read_bytes()).hexdigest() != entry["localSHA256"]:
            raise ValueError("vendored manifest checksum mismatch: " + entry["file"])
    return vendors, hashlib.sha256(json.dumps(vendors, sort_keys=True).encode()).hexdigest()


def render(kustomize, path):
    result = subprocess.run([kustomize, "build", str(path)], capture_output=True)
    if result.returncode:
        raise ValueError("Kustomize build failed: " + str(path))
    return [document for document in yaml.safe_load_all(result.stdout) if document]


def entrypoints(root, flux, private_overlay=False):
    """Build the root, deployed stages, then auxiliary overlays with the Flux CLI."""
    root = root.resolve()
    cluster = (root / "cluster").resolve()
    source = ("ConfigMap", "flux-system", "cluster-vars")
    variables = {}

    def build(path, stage=None):
        if not path.is_relative_to(root) or not (path / "kustomization.yaml").is_file():
            raise ValueError("Invalid Flux path")
        resource = stage or {
            "apiVersion": "kustomize.toolkit.fluxcd.io/v1", "kind": "Kustomization",
            "metadata": {"name": "validate", "namespace": "flux-system"}, "spec": {},
        }
        # Flux dry-runs skip substituteFrom. Inline the rendered ConfigMap over stdin.
        spec = resource["spec"]
        post = spec.get("postBuild", {})
        refs = post.get("substituteFrom", [])
        if any((r["kind"], resource["metadata"]["namespace"], r["name"]) != source for r in refs):
            raise ValueError("Unsupported offline substitution source")
        values = {} if private_overlay and stage and not refs else variables
        post = {"substituteStrategy": "Always", "substitute": {**values, **post.get("substitute", {})}}
        result = subprocess.run(
            [shutil.which(flux), "build", "kustomization", resource["metadata"]["name"],
             "--dry-run", "--in-memory-build", "--strict-substitute", "--kustomization-file=/dev/stdin",
             "--path", str(path)],
            input=json.dumps({**resource, "spec": {**spec, "postBuild": post}}).encode(), capture_output=True, env={},
        )
        if result.returncode:
            raise ValueError("Flux build failed for " + str(path))
        return [document for document in yaml.safe_load_all(result.stdout) if document]

    documents = build(cluster)
    if private_overlay:
        config, = (d for d in documents if key(d) == source)
    else:
        config = yaml.safe_load((cluster / "waves/cluster-vars.yaml").read_bytes())
    if key(config) != source or not config.get("data"):
        raise ValueError("Missing Flux variables")
    variables = config["data"]
    yield "cluster", documents
    stages = [((root / d["spec"]["path"]).resolve(), d) for d in documents
              if d["kind"] == "Kustomization" and d["metadata"]["name"] != "flux-system"]
    standalone = {p.parent.resolve() for p in cluster.rglob("kustomization.yaml")} - {cluster}
    for path, stage in sorted(stages, key=lambda item: item[0]):
        standalone.discard(path)
        yield "stage/" + stage["metadata"]["name"], build(path, stage)
    for path in sorted(standalone):
        yield str(path.relative_to(root)), build(path)


def decrypted_objects(root, releases):
    """Only open SOPS files providing valuesFrom inputs requested by Helm."""
    needed = {(ref["kind"], key(doc)[1], ref["name"])
              for doc in releases for ref in doc["spec"].get("valuesFrom", [])}
    objects = {}
    for path in (root / "cluster").rglob("*.sops.yaml"):
        metadata = [key(d) for d in yaml.safe_load_all(path.read_bytes())
                    if d and d.get("kind") in ("Secret", "ConfigMap")]
        if needed.intersection(metadata):
            for doc in _decrypt_sops(path):
                if key(doc) in needed:
                    objects[key(doc)] = doc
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


def chart_source(release, objects):
    owner = chart_owner(release, objects)
    _, namespace, name = key(owner)
    chart = owner["spec"].get("chart", {}).get("spec", {})
    ref = owner["spec"].get("chartRef") or chart["sourceRef"]
    source = objects[(ref["kind"], ref.get("namespace", namespace), ref["name"])]["spec"]
    url = source["url"]
    if ref["kind"] == "OCIRepository":
        pin = {"url": url, "ref": source["ref"]["digest"]}
        if not url.startswith("oci://") or not re.fullmatch(r"sha256:[0-9a-f]{64}", pin["ref"]):
            raise ValueError("Chart must have an OCI digest")
    elif ref["kind"] == "GitRepository":
        repo = url.removeprefix("https://github.com/").removesuffix(".git")
        commit = source["ref"]["commit"]
        if not url.startswith("https://github.com/") or not re.fullmatch(r"[0-9a-f]{40}", commit):
            raise ValueError("Git chart must have a GitHub commit")
        pin = {"url": f"https://codeload.github.com/{repo}/tar.gz/{commit}", "ref": commit, "path": chart["chart"]}
    elif ref["kind"] == "HelmRepository":
        pin = {"repository": url, "chart": chart["chart"], "ref": chart["version"]}
    else:
        raise ValueError("Unsupported chart source")
    return namespace + "/" + name, pin


def _local_refs(node):
    # Helm's schema compiler can load network and file URLs. Allow fragments only.
    for field in ("$ref", "$dynamicRef", "$recursiveRef"):
        if field in node and not node[field].startswith("#"):
            raise ValueError("External Helm schema reference")
    if "$schema" in node and not re.fullmatch(
        r"https?://json-schema\.org/(?:draft-0[467]/|draft/2019-09/|draft/2020-12/)?schema#?", node["$schema"]
    ):
        raise ValueError("Unsupported Helm schema dialect")
    return node


def unpack_chart(cache, source, target):
    """Always render fresh copies from the recorded archives, including subcharts."""
    def unpack(archive, dest):
        digest = archive["archiveSHA256"]
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("Invalid chart checksum")
        payload = (cache / (digest + ".tgz")).read_bytes()
        if hashlib.sha256(payload).hexdigest() != digest:
            raise ValueError("Chart checksum mismatch")
        with tarfile.open(fileobj=io.BytesIO(payload)) as package:
            package.extractall(dest, filter="data")

    unpack(source, target)
    root, = target.iterdir()
    chart = (root / source.get("path", "")).resolve()
    if not chart.is_relative_to(root.resolve()) or not (chart / "Chart.yaml").is_file():
        raise ValueError("Invalid chart path")
    for dependency in source.get("dependencies", []):
        unpack(dependency, chart / "charts")

    def inspect(path):
        for archive in (path / "charts").glob("*.tgz"):
            with tarfile.open(archive) as package:
                package.extractall(archive.parent, filter="data")
            archive.unlink()
        for subchart in (path / "charts").glob("*/Chart.yaml"):
            inspect(subchart.parent)
        schema = path / "values.schema.json"
        if schema.is_file():
            json.loads(schema.read_bytes(), object_hook=_local_refs)

    inspect(chart)
    return chart


def release_values(release, objects, decrypted=None, *, schema_only=False):
    """Only the public CRD export may omit credential-bearing values."""
    namespace = release["metadata"]["namespace"]
    name = release["metadata"]["name"]
    config = {}
    for reference in release["spec"].get("valuesFrom", []):
        if schema_only and reference["kind"] == "Secret":
            continue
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
            payload = document.get("stringData", {}).get(values_key)
            if payload is None:
                payload = base64.b64decode(document["data"][values_key])
        else:
            payload = document["data"][values_key]
        merge(config, yaml.safe_load(payload) or {})
    merge(config, release["spec"].get("values", {}))
    return config


def post_render(release, documents):
    """Apply Flux's combined Helm 4 patches to the rendered resources."""
    spec = release["spec"]
    for renderer in spec.get("postRenderers", []):
        config = renderer.get("kustomize", {})
        if (spec.get("postRenderStrategy", "combined") != "combined"
                or renderer.keys() != {"kustomize"} or config.keys() - {"patches", "images"}
                or any("patch" not in patch or "path" in patch for patch in config.get("patches", []))):
            raise ValueError("Expected inline Flux post-render patches")
        # Private chart output can contain credentials. Keep it in a private RAM directory.
        with tempfile.TemporaryDirectory(dir="/dev/shm") as work:
            root = Path(work)
            (root / "chart.yaml").write_text(yaml.safe_dump_all(documents))
            (root / "kustomization.yaml").write_text(json.dumps({"resources": ["chart.yaml"], **config}))
            documents = render("kustomize", root)
    return documents


def helm_template(helm, release, chart, config):
    name = release["metadata"]["name"]
    command = [helm, "template", release["spec"].get("releaseName", name), str(chart),
               "--namespace", release["spec"].get("targetNamespace", release["metadata"]["namespace"]), "--kube-version", KUBE_VERSION,
               "--include-crds", "--values", "/dev/stdin"]
    for version in API_VERSIONS:
        command += ["--api-versions", version]
    result = subprocess.run(command, input=yaml.safe_dump(config).encode(), capture_output=True)
    if result.returncode:
        raise ValueError("Helm render failed for " + name)
    return post_render(release, [doc for doc in yaml.safe_load_all(result.stdout) if doc])
