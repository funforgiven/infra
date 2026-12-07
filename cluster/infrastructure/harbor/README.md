# Private Harbor registry

Harbor serves the cluster and workstation at `https://harbor.cloud.example.invalid`. The private DNS zone points to the services gateway. SNI selects the Harbor TLSRoute, which passes the original TLS connection to either Harbor edge pod. The public certificate uses the existing DNS01 issuer. A cold install may wait for a cached negative TXT answer to expire at the issuer's recursive DNS resolvers.

The client connection and each edge-to-backend connection require TLS 1.3 with X25519MLKEM768. Envoy verifies the private CA and the backend service's DNS name. The portal accepts hybrid TLS directly. For the API and image transfers, a second Envoy in the Core pod accepts hybrid TLS and forwards over authenticated TLS 1.3 to Core on loopback. The underlying chart components use their supported internal TLS. The public certificate, internal CA and Harbor token signer use conventional signatures.

Core, Registry, Jobservice, Portal, Trivy, PostgreSQL and Valkey use required pod affinity to share a host. The upstream chart uses ordinary TCP for PostgreSQL and Valkey. Keeping these clients together confines their traffic to one node. Both live nodes can host the group, and each of the two stateless edge replicas requires a different node. One healthy edge can serve while the other node is unavailable. Ceph keeps the database and registry on separate persistent volumes with independent filesystem ownership.

Harbor 2.15.5 uses AES-CFB for application fields that it must decrypt. The installed chart specifies a 16-character key, and this deployment uses 16 bytes (AES-128). Project robot passwords have a separate verification mechanism. [Harbor encryption implementation](https://github.com/goharbor/harbor/blob/v2.15.5/src/common/utils/encrypt.go)

The recovery identity opens the operator login in `secrets/escrow/harbor.yaml`. Flux and recovery can open `credentials.sops.yaml` and `token.sops.yaml`. The latter preserves the token signer across reinstalls. Use project-scoped robot accounts for pulls and pushes. A Harbor restore needs the database, the registry blob volume and the matching Git-managed secrets. The recovery Flux overlay holds the Harbor stage until the volumes have been recovered.

Verify the split DNS and client TLS from the workstation. The first request returns `Pong`, the second returns HTTP 401 and a Bearer challenge, and the final connection fails during the TLS handshake.

```sh
getent ahostsv4 harbor.cloud.example.invalid
curl --fail --tlsv1.3 --curves X25519MLKEM768 https://harbor.cloud.example.invalid/api/v2.0/ping
curl --head --tlsv1.3 --curves X25519MLKEM768 https://harbor.cloud.example.invalid/v2/
curl --tlsv1.3 --curves X25519 https://harbor.cloud.example.invalid/api/v2.0/ping
```

## Private projects

| Project | Repositories | Access |
| --- | --- | --- |
| `matrix` | `matrix/runtime` | Matrix and its restore verifier share the project's pull-only robot. |
| `sroster` | `sroster/api`, `sroster/web` | The API and web deployments use the Sroster pull-only robot. |

Each project has a separate publisher with repository pull and push permissions. Operator robot credentials are encrypted in `secrets/workstation/harbor-registry.yaml`. Consumer namespaces receive only their own reader. The empty default `library` project is private.

## Publish an image

From the repository's Linux development shell with an enrolled SOPS identity, run the publisher with an application name, a new tag and either an OCI image layout or a Docker image archive.

```sh
ops/tools/publish-image.py matrix release-20261207 /path/to/image.tar
```

The other application names are `sroster-api` and `sroster-web`. The command fetches the manifest back and prints the digest-qualified image name. Pin that digest in the workload and its recovery manifests.

## Rotate project access

The four robot grants have no automatic expiry. To rotate a grant without interrupting pulls or pushes, create a second robot in the same private project with the same repository permissions and a fresh random secret. For a reader, enroll the replacement in the relevant image pull Secrets, including `backup-qualification/matrix-registry` for Matrix. For a publisher, update the corresponding encrypted operator entry. Verify a fresh pull or publication, verify the other project denies access, then disable and remove the old robot. Preserve recovery access for retained backups according to the restore procedure.

Harbor stores project and grant information in PostgreSQL and stores manifests and image layers in the registry volume. Recover both and reapply the token-signing and runtime secrets from SOPS. [Protected volume recovery](../backups/README.md)
