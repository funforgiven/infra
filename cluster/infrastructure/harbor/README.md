# Private Harbor registry

Harbor serves the cluster and workstation at `https://harbor.ops.example.invalid`. The private DNS zone points to the services gateway. SNI selects the Harbor TLSRoute, which passes the original TLS connection to either Harbor edge pod. The public certificate uses the existing DNS01 issuer. A cold install may wait for a cached negative TXT answer to expire at the issuer's recursive DNS resolvers.

The client connection and each edge-to-backend connection require TLS 1.3 with X25519MLKEM768. Envoy verifies the private CA and the backend service's DNS name. The portal accepts hybrid TLS directly. For the API and image transfers, a second Envoy in the Core pod accepts hybrid TLS and forwards over authenticated TLS 1.3 to Core on loopback. The underlying chart components use their supported internal TLS. The public certificate, internal CA and Harbor token signer use conventional signatures.

Core, Registry, Jobservice, Portal, Trivy, PostgreSQL and Valkey use required pod affinity to share a host. The upstream chart uses ordinary TCP for PostgreSQL and Valkey. Keeping these clients together confines their traffic to one node. Both live nodes can host the group, and each of the two stateless edge replicas requires a different node. One healthy edge can serve while the other node is unavailable. Ceph keeps the database and registry on separate persistent volumes with independent filesystem ownership.

Harbor 2.15.5 uses AES-CFB for application fields that it must decrypt. The installed chart specifies a 16-character key, and this deployment uses 16 bytes (AES-128). Project robot passwords have a separate verification mechanism. [Harbor encryption implementation](https://github.com/goharbor/harbor/blob/v2.15.5/src/common/utils/encrypt.go)

The recovery identity opens the operator login in `secrets/escrow/harbor.yaml`. Flux and recovery can open `credentials.sops.yaml` and `token.sops.yaml`. The latter preserves the token signer across reinstalls. Use project-scoped robot accounts for pulls and pushes. A Harbor restore needs the database, the registry blob volume and the matching Git-managed secrets. The recovery Flux overlay holds the Harbor stage until the volumes have been recovered.

Verify the split DNS and client TLS from the workstation. The first request returns `Pong`, the second returns HTTP 401 and a Bearer challenge, and the final connection fails during the TLS handshake.

```sh
getent ahostsv4 harbor.ops.example.invalid
curl --fail --tlsv1.3 --curves X25519MLKEM768 https://harbor.ops.example.invalid/api/v2.0/ping
curl --head --tlsv1.3 --curves X25519MLKEM768 https://harbor.ops.example.invalid/v2/
curl --tlsv1.3 --curves X25519 https://harbor.ops.example.invalid/api/v2.0/ping
```

## Private projects

| Project | Repositories | Access |
| --- | --- | --- |
| `sroster` | `sroster/api`, `sroster/web` | Managed declaratively by `tofu/harbor` (`tofu-controller`). Pull credentials (`sroster-pull`) flow via ESO to `sroster` and `flux-system`; push credentials (`sroster-push`) flow via ESO to `argo` for in-cluster BuildKit builds. |

The empty default `library` project is private.

## Publish an image

Application images are built and pushed in-cluster by Argo Workflows (`WorkflowTemplate/sroster-build`) using rootless BuildKit and the ESO-synced `argo-harbor-push` Secret. Flux Image Automation scans Harbor and commits digest-pinned image updates back to `infra-private`.

## Rotate project access

Robot accounts are managed by `tofu/harbor` (`Terraform/harbor`) and projected into consumer namespaces via External Secrets Operator (`ClusterSecretStore/tofu-outputs`). Rotating a robot secret in OpenTofu propagates automatically to `sroster`, `flux-system`, and `argo` on the next ESO refresh interval.

Harbor stores project and grant information in PostgreSQL and stores manifests and image layers in the registry volume. Recover both and reapply the token-signing and runtime secrets from SOPS. [Protected volume recovery](../velero/schedules/README.md#recover-harbor)
