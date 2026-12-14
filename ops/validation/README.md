# Validation sources

`ops/validation/vendors.json` records each vendored installation
manifest's source and local SHA-256. Both schema refresh and offline validation
check local hashes. The installation manifests are upstream release bytes;
KubeVirt's desired CR is the documented local customization. Image, privilege,
RBAC and resource changes are expressed through local Kustomize configuration.

| Local infrastructure file | Upstream source | Source SHA-256 | Local SHA-256 |
| --- | --- | --- | --- |
| `metallb/install/vendor/install.yaml` | [metallb-native.yaml](https://raw.githubusercontent.com/metallb/metallb/v0.16.1/config/manifests/metallb-native.yaml) | `bf25feebb7582ca7df845efd52ffbc2960d6cbf4cfc972f47fded9f788b67f0b` | `bf25feebb7582ca7df845efd52ffbc2960d6cbf4cfc972f47fded9f788b67f0b` |
| `multus/vendor/multus.yaml` | [multus-daemonset-thick.yml](https://raw.githubusercontent.com/k8snetworkplumbingwg/multus-cni/v4.3.1/deployments/multus-daemonset-thick.yml) | `24fb29530b760d28126bba76bd91fac8fd74100b53d9fc65943c223e3a82be30` | `24fb29530b760d28126bba76bd91fac8fd74100b53d9fc65943c223e3a82be30` |
| `kubevirt/vendor/operator.yaml` | [kubevirt-operator.yaml](https://github.com/kubevirt/kubevirt/releases/download/v1.9.0/kubevirt-operator.yaml) | `f11307caafc3c23ffedf9887d8beb5a4419e2694da242fa68f63d1ec820de2e0` | `f11307caafc3c23ffedf9887d8beb5a4419e2694da242fa68f63d1ec820de2e0` |
| `kubevirt/kubevirt.yaml` | [kubevirt-cr.yaml](https://github.com/kubevirt/kubevirt/releases/download/v1.9.0/kubevirt-cr.yaml) | `43106136dbce3312bdbfdeae612aacafc6c12da518d233f90645b4685d84a2af` | `c47d09494887ac735dc95ba164a459b6408df855201ecc48c331adc9f9d4f22d` |

MetalLB uses the official v0.16.1 native release manifest. Kustomize overrides
its image references with verified multi-platform image-index digests:

- `quay.io/metallb/controller:v0.16.1@sha256:f51ab515de9ccd20dc3dccb093e48df8adddac019326c456f449e55ba91b6420`
- `quay.io/metallb/speaker:v0.16.1@sha256:16561e96531e1852d5c229ad7fae6e994dcfa983ff7f4de6b6208b34a4e2ddbc`

Multus v4.3.1-thick is also digest-pinned in its Kustomization. Cilium 1.20.2
uses the official OCI chart pinned by manifest digest and 22 matching upstream
CRDs. Each CRD source URL and checksum is recorded in `vendors.json`. Cilium
bootstrap and Flux use identical values; see
[ARCHITECTURE.md](../../docs/ARCHITECTURE.md). KubeVirt uses its versioned
1.9.0 API Swagger;
the single UniFi guest uses a restored raw disk in a filesystem PVC.

The rendered chart archives and their dependencies are recorded in
`ops/validation/sources.json`. OCI sources use manifest digests;
Git sources use commits. The public chart cache contains source archives and
derived offline charts, without decrypted values or rendered Secrets.

| Helm release | Immutable reference | Chart archive SHA-256 |
| --- | --- | --- |
| `kube-system/cilium` | `sha256:a7c12d330dd96bfcda3bf057b24be8f36566c34868265f930f776dff6f42d838` | `b2afd87b7f75f875f92a14559f14f59b7babbb479d968e3fd625a20bf30ec20e` |
| `identity/pocket-id` | `sha256:04498d0b917a3ac1ff656edd3c558ae8c9fb18d30e5c0421aa10b32594745cb2` | `c7cbb5341ce2398b0cbda356f8f5a665fbdcc4ad5d19164c148e589401f0e0f4` |
| `identity/zitadel` | `b05bb603b2ffd0b3284a4b37bad613871bfed94a` | `40b605788f0edf39e987d8328314a697c1bb7449b5f113ae94df4d7f6e3f1c14` |
| `netbird-routing/netbird-operator` | `41d995671f55d790a4f4e1c37da8c9e41a36abee` | `a7e1523a5ad37f6383afbb8b3edc2b63dacd16e21e25810f8f4d2a4d8388dbbe` |
| `cert-manager/cert-manager` | `sha256:ab80a572c7c1ee61b7a4bae5612cec82c054aff1c9992f3a306056900a693da7` | `9d3f40c2cb8af416ce5c0aa225d38d53dde106ad9a1ab41f0563f13ec65f8936` |
| `envoy-gateway-system/envoy-gateway` | `sha256:cfb34ff4266c87a394cd6be5c13607a2dd47083aef771368302eaeaa99c4a0a9` | `4bb4e46f4d13d234b0ce785bee691c821b39ebd6884d80bdd69205bea9939d71` |
| `cnpg-system/barman-cloud` | `b111f4a8eddc6c66bd61524e3bf0ec06387b78ab` | `4288c4fd3dab2776164591c2983424e9050373b37fb18ad97be83dd86a23852b` |
| `cnpg-system/cloudnative-pg` | `d1b5ad60cee2d9432a9cc05627b42a8d8dc7bbae` | `3018d417ca9ed4a55ac703cafcad5eb220e014b33ab6e11a9403301172912227` |
| `services-observability/fluent-bit-collector` | `sha256:123bfa44d8402367138b3ba39d16e74c5fead51a68daad8082388618115aba92` | `27ade6f7f57a414d0c3166ceeb4d8f5094630a917a6f5e6eb7de14903015753e` |
| `services-observability/kube-prometheus-stack` | `sha256:db4805aa51d6566e6b628d71a6445be8a81ecd49701b99928c1a4cffc4132c1a` | `0998b3fae8660cd9ea224caa1c7c4b5d2040d5a02c64e3cdfd3f48d184b50117` |
| `services-observability/loki` | `sha256:7b785f8096f1eb03499d958280d65c634d6ecb5d9942a14d5302d7517d4c9fc4` | `066756e9541507b665da700f3cf489cb990a9fab17b735845a60138a8e5c35fc` |
| `rook-ceph/ceph-csi-drivers` | `29a66b683aa8873001c729b7b120e18604cdb445` | `83741558073367e05dad5594bd8daeafef728fe14dca83c84ce2ba10824ba9ad` |
| `rook-ceph/rook-ceph` | `sha256:df8ebccb66165ff92aedf035cac9cd07eda9a44b92cb8f7f7570a7d7b5f19d84` | `95bd3966bcf36b383b88e1996132642057e8fe4bc133b9681092c4ddec4dd0b2` |
| `harbor/harbor` | `1.19.5` | `ee2a33740216ef8bd79f994b6b81fbedf0c64480ff40bb146f83475beffa9eb0` |
| `velero/velero`, `velero/velero-v2` | `12.1.0` | `cd23589ad1b2d25cdd3220f6866b3f6f4c5683c4c09494e76a14700b33f81f83` |

The snapshot controller and three v1 snapshot CRDs are vendored
from `kubernetes-csi/external-snapshotter` v8.5.0 under the Rook stage. Their five
source files and the controller's immutable image digest are recorded in
`vendors.json`; Kustomize places the controller in `kube-system`. RBD's CSI
`snapshotPolicy` is `volumeSnapshot`. Offline validation requires
the CRDs, controller and enabled RBD snapshot policy when snapshot classes exist.
The CSI sidecar alone does not supply the cluster controller.

The schema bundle incorporates official Kubernetes 1.36.4 OpenAPI, the exact
charts' CRDs, the vendored snapshot CRDs and KubeVirt's versioned API. Offline
validation runs `kubeconform -strict` against these pinned schemas alongside
Flux/domain invariant checks. Its immutable source references and hashes are
recorded alongside chart provenance.

ZITADEL's external values-schema reference is localized in a derived chart.
Source: commit `817113f21a2643311cbc3e992bb44ffe1c416c54` of
`yannh/kubernetes-json-schema`, SHA-256
`428559f7d50d8624ce29ea144ba079309a025168e8bb7714e954dcb80d50cd9a`.
Dependency archives are unchanged; upstream/derived schema hashes and the
external schema source are recorded in `sources.json`. Helm schema validation
stays enabled. Refresh and validation commands are in the repository
[README](../../README.md#local-validation).
