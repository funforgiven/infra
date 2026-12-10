# Harbor OpenTofu Configuration

Declaratively manages private Harbor projects, project-scoped robot accounts, and artifact retention policies via in-cluster `flux-iac/tofu-controller` (`tofu-system`).

## Managed resources

- `harbor_project.sroster`: Private `sroster` project with automatic Trivy vulnerability scanning on push.
- `harbor_robot_account.sroster_pull`: Pull-only robot for `sroster` cluster workloads; exported via `writeOutputsToSecret` and distributed into `sroster/sroster-registry` by in-cluster External Secrets Operator.
- `harbor_robot_account.sroster_push`: Pull/push robot scoped to `sroster` for in-cluster CI builds.
- `harbor_retention_policy.sroster`: Daily retention keeping the 15 most recently pushed tagged artifacts per repository.
