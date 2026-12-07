#!/usr/bin/env python3
"""Verify scoped robot grants and image contents against a restored Harbor core."""

import argparse
import base64
import hashlib
import http.client
import json
from pathlib import Path
import re
import socket
import ssl
import sys

DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
MEDIA_TYPES = ", ".join((
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
))
MAX_JSON = 16 * 1024 * 1024


def read_json(response):
    data = response.read(MAX_JSON + 1)
    if len(data) > MAX_JSON:
        raise ValueError("Oversized JSON response")
    return json.loads(data)


class RestoredHarbor:
    """The port is a loopback-only authenticated SSH/Kubernetes forward to restored core."""

    def __init__(self, port, hostname, ca_file, tls_name):
        self.port = port
        self.hostname = hostname
        self.tls_name = tls_name
        self.tls = ssl.create_default_context(cafile=ca_file)
        self.tls.minimum_version = ssl.TLSVersion.TLSv1_3

    def get(self, path, authorization=""):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=180)
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=180)
        conn.sock = self.tls.wrap_socket(sock, server_hostname=self.tls_name)
        accepts = MEDIA_TYPES if path.startswith("/v2/") else "application/json"
        headers = {"Host": self.hostname, "Accept": accepts, "Connection": "close"}
        if authorization:
            headers["Authorization"] = authorization
        conn.request("GET", path, headers=headers)
        return conn.getresponse()

    def pull_token(self, repository, basic, expected_actions):
        if expected_actions not in (set(), {"pull"}, {"pull", "push"}):
            raise ValueError("Unsupported Harbor qualification scope")
        requested = "pull,push" if expected_actions == {"pull", "push"} else "pull"
        path = f"/service/token?service=harbor-registry&scope=repository:{repository}:{requested}"
        with self.get(path, basic) as response:
            if not expected_actions and response.status in (401, 403):
                return basic
            if response.status != 200:
                raise ValueError(f"Token endpoint returned {response.status} for {repository}")
            token = read_json(response)["token"]
        # Core issued this token over the authenticated forward. The restored
        # registry independently checks its signature when we use it below.
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        actions = set()
        for access in claims.get("access") or []:
            if (access["type"], access["name"]) != ("repository", repository):
                raise ValueError(f"Unexpected additional token grant for {repository}")
            actions.update(access.get("actions") or [])
        if actions != expected_actions:
            raise ValueError(f"Unexpected repository permissions for {repository}: {sorted(actions)}")
        return "Bearer " + token

    def verify(self, repository, digest, token):
        contents = {}

        def visit(descriptor, structured):
            expected = descriptor["digest"]
            if not DIGEST.fullmatch(expected):
                raise ValueError(f"Invalid content digest in {repository}")
            expected_size = descriptor.get("size")
            if expected in contents:
                if contents[expected] != expected_size:
                    raise ValueError(f"Conflicting descriptor size for {expected}")
                return
            category = "manifests" if structured else "blobs"
            path = f"/v2/{repository}/{category}/{expected}"
            with self.get(path, token) as response:
                if response.status != 200:
                    raise ValueError(f"Registry returned {response.status} for {repository}/{expected}")
                checksum = hashlib.sha256()
                size = 0
                content = bytearray()
                while chunk := response.read(1024 * 1024):
                    size += len(chunk)
                    checksum.update(chunk)
                    if structured:
                        if size > MAX_JSON:
                            raise ValueError(f"Oversized manifest {expected}")
                        content.extend(chunk)
            if expected != "sha256:" + checksum.hexdigest() or expected_size not in (None, size):
                raise ValueError(f"Incorrect content digest or length for {repository}/{expected}")
            contents[expected] = size
            if structured:
                item = json.loads(content)
                if item.get("schemaVersion") != 2:
                    raise ValueError(f"Unexpected manifest schema for {expected}")
                if "manifests" in item:
                    if not item["manifests"]:
                        raise ValueError(f"Empty manifest index {expected}")
                    for child in item["manifests"]:
                        visit(child, True)
                else:
                    visit(item["config"], False)
                    for layer in item["layers"]:
                        visit(layer, False)

        visit({"digest": digest}, True)
        print(f"{repository}@{digest} verified ({len(contents)} content digests, {sum(contents.values())} bytes)")

    def verify_denied(self, repository, digest, basic):
        token = self.pull_token(repository, basic, set())
        with self.get(f"/v2/{repository}/manifests/{digest}", token) as response:
            if response.status not in (401, 403):
                raise ValueError(f"Expected denied manifest read on {repository}, got {response.status}")


def verify_robot_record(records, project, username, actions):
    matches = [r for r in records if r["name"] == username]
    if len(matches) != 1:
        raise ValueError(f"Missing or ambiguous robot record for {project}")
    robot = matches[0]
    permissions = robot["permissions"]
    if robot["level"] != "project" or robot["disable"] or len(permissions) != 1:
        raise ValueError(f"Unexpected robot scope for {project}")
    permission = permissions[0]
    grants = {(entry["resource"], entry["action"]) for entry in permission["access"]}
    if (permission["kind"] != "project" or permission["namespace"] != project
            or grants != {("repository", a) for a in actions}
            or any(entry.get("effect") not in (None, "", "allow") for entry in permission["access"])):
        raise ValueError(f"Unexpected server-side robot grants for {project}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True, help="loopback port forwarded only to the recovery core")
    parser.add_argument("--hostname", required=True, help="Harbor hostname used by the application pull Secrets")
    parser.add_argument("--ca-file", required=True, help="public CA of the recovery core's TLS certificate")
    parser.add_argument("--tls-name", default="harbor-core", help="DNS name in the core's TLS certificate")
    parser.add_argument("--robot-records", required=True, type=Path,
                        help="JSON array of complete robot grant records read from the recovered Harbor API")
    parser.add_argument("references", nargs="+", help="repository@sha256:<digest> from the deployed manifests")
    args = parser.parse_args()
    registry = RestoredHarbor(args.port, args.hostname, args.ca_file, args.tls_name)
    projects = {}
    for ref in args.references:
        repo, _, digest = ref.rpartition("@")
        if not re.fullmatch(r"[a-z0-9._-]+(?:/[a-z0-9._-]+)+", repo) or not DIGEST.fullmatch(digest):
            raise ValueError(f"Invalid image reference {ref}")
        projects.setdefault(repo.split("/")[0], []).append((repo, digest))
    # Standard Docker configs, streamed on stdin as {project: {auths: ...}}.
    credentials = json.load(sys.stdin)
    records = json.loads(args.robot_records.read_text())
    if set(credentials) != set(projects):
        raise ValueError("A separate reader Docker config is required for every recovered private project")
    for project, config in credentials.items():
        entry = config["auths"][args.hostname]
        auth = entry.get("auth") or base64.b64encode(f"{entry['username']}:{entry['password']}".encode()).decode()
        username = base64.b64decode(auth, validate=True).decode().partition(":")[0]
        verify_robot_record(records, project, username, {"pull"})
        basic = "Basic " + auth
        for owner, images in projects.items():
            for repository, digest in images:
                if project == owner:
                    registry.verify(repository, digest, registry.pull_token(repository, basic, {"pull"}))
                    registry.verify_denied(repository, digest, "")
                else:
                    registry.verify_denied(repository, digest, basic)
        print(f"{project} reader permissions and anonymous denials verified")


if __name__ == "__main__":
    main()
