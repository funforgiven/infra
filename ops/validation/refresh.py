#!/usr/bin/env python3
"""Refresh the public offline schema bundle and cache of verified chart archives."""
import argparse
import concurrent.futures
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from urllib.parse import urljoin

import requests
import yaml

from manifests import (KUBE_VERSION, chart_source, entrypoints, flux_builder, helm_template,
                       key, release_values, unpack_chart, verify_vendors)


def download(url):
    if not url.startswith("https://"):
        raise ValueError("Expected an HTTPS source")
    response = requests.get(url, timeout=120)
    response.raise_for_status()
    return response.content


def fetch_chart(helm, cache, pin, previous=None):
    source = dict(pin)
    if previous and pin.items() <= previous.items():
        source.update(previous)
    elif "repository" in pin:
        index = yaml.safe_load(download(pin["repository"].rstrip("/") + "/index.yaml"))
        entry = next(item for item in index["entries"][pin["chart"]] if item["version"] == pin["ref"])
        source.update(url=urljoin(pin["repository"].rstrip("/") + "/", entry["urls"][0]), archiveSHA256=entry["digest"])

    digest = source.get("archiveSHA256")
    if not digest or not (cache / (digest + ".tgz")).exists():
        if source["url"].startswith("oci://"):
            with tempfile.TemporaryDirectory() as temp:
                url = source["url"] if "repository" in source else source["url"] + "@" + source["ref"]
                subprocess.run([helm, "pull", url, "--destination", temp],
                               capture_output=True, check=True, timeout=120)
                archive, = Path(temp).glob("*.tgz")
                data = archive.read_bytes()
        else:
            data = download(source["url"])
        actual = hashlib.sha256(data).hexdigest()
        if digest and actual != digest:
            raise ValueError("Upstream chart checksum mismatch")
        (cache / (actual + ".tgz")).write_bytes(data)
        source["archiveSHA256"] = actual
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--flux", default="flux")
    parser.add_argument("--helm", default="helm")
    args = parser.parse_args()
    root = args.repository_root.resolve()
    cache = args.cache.resolve()
    cache.mkdir(parents=True, exist_ok=True)
    output = root / "ops/validation"
    previous = json.loads((output / "sources.json").read_text())
    vendors, vendor_digest = verify_vendors(root)
    native = [d for _, docs in entrypoints(root, flux_builder(root, args.flux)) for d in docs]
    objects = {key(d): d for d in native}
    releases = [d for d in objects.values() if d["kind"] == "HelmRelease"]
    sources = dict(chart_source(release, objects) for release in releases)

    def fetch(item):
        name, pin = item
        source = fetch_chart(args.helm, cache, pin, previous["charts"].get(name))
        prior = source.pop("dependencies", [])
        if "path" in pin:
            with tempfile.TemporaryDirectory() as temp:
                lock = unpack_chart(cache, source, Path(temp)) / "Chart.lock"
                if lock.is_file():
                    for dep in yaml.safe_load(lock.read_bytes())["dependencies"]:
                        spec = dict(repository=dep["repository"], chart=dep["name"], ref=dep["version"])
                        known = next((p for p in prior if p.get("chart") == dep["name"]), None)
                        source.setdefault("dependencies", []).append(fetch_chart(args.helm, cache, spec, known))
        return name, source

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        charts = dict(pool.map(fetch, sources.items()))
    rendered = []
    for release in releases:
        name, _ = chart_source(release, objects)
        print(f"Checking {name}", flush=True)
        with tempfile.TemporaryDirectory() as temp:
            path = unpack_chart(cache, charts[name], Path(temp))
            values = release_values(release, objects, schema_only=True)
            rendered.extend(helm_template(args.helm, release, path, values))

    def swagger(url, prior):
        pinned = prior.get("sha256") if prior["url"] == url else None
        cached = cache / (hashlib.sha256(url.encode()).hexdigest() + ".json")
        data = cached.read_bytes() if pinned and cached.is_file() else download(url)
        digest = hashlib.sha256(data).hexdigest()
        if pinned and digest != pinned:
            raise ValueError("OpenAPI checksum mismatch")
        if not cached.is_file() or not pinned:
            cached.write_bytes(data)
        return json.loads(data), {"url": url, "sha256": digest}

    base = "https://raw.githubusercontent.com/"
    kubernetes, k8s = swagger(base + f"kubernetes/kubernetes/v{KUBE_VERSION}/api/openapi-spec/swagger.json", previous["kubernetes"])
    operator, = (v for v in vendors["files"] if v["file"].endswith("kubevirt/vendor/operator.yaml"))
    tag = operator["url"].split("/")[-2]
    kubevirt, kv = swagger(base + f"kubevirt/kubevirt/{tag}/api/openapi-spec/swagger.json", previous["kubevirt"])
    definitions = kubernetes["definitions"]
    schemas = {}
    for name, definition in definitions.items():
        for gvk in definition.get("x-kubernetes-group-version-kind", []):
            version = (gvk["group"] + "/" if gvk["group"] else "") + gvk["version"]
            schemas[version + ":" + gvk["kind"]] = {"$ref": "#/definitions/" + name}
    definitions.update(kubevirt["definitions"])
    for kind in ["KubeVirt", "VirtualMachine", "VirtualMachineInstance", "VirtualMachineInstanceMigration"]:
        if "v1." + kind not in kubevirt["definitions"]:
            raise ValueError("Missing KubeVirt definition for " + kind)
        schemas["kubevirt.io/v1:" + kind] = {"$ref": "#/definitions/v1." + kind}
    for doc in native + rendered:
        if doc["kind"] != "CustomResourceDefinition":
            continue
        spec = doc["spec"]
        for version in spec["versions"]:
            schema = version.get("schema", {}).get("openAPIV3Schema")
            if schema:
                schemas[spec["group"] + "/" + version["name"] + ":" + spec["names"]["kind"]] = schema

    bundle = json.dumps({"definitions": definitions, "schemas": schemas}, separators=(",", ":")).encode()
    (output / "schemas.json.gz").write_bytes(gzip.compress(bundle, mtime=0))
    provenance = {"kubernetes": k8s, "kubevirt": kv, "charts": charts,
                  "vendorsSHA256": vendor_digest, "bundleSHA256": hashlib.sha256(bundle).hexdigest()}
    (output / "sources.json").write_text(json.dumps(provenance, indent=2) + "\n")
    print(f"Verified {len(charts)} charts and bundled {len(schemas)} schemas.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        import traceback
        site = traceback.extract_tb(error.__traceback__)[-1]
        where = f"{Path(site.filename).name}:{site.lineno} ({site.name})"
        raise SystemExit(f"Public schema refresh failed at {where} ({type(error).__name__})") from None
