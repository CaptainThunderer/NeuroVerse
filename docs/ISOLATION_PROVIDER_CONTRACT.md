# Isolation Provider Contract & Verification State Machine (M12.1)

**Status:** Foundational contract implemented on `v3-development`. **No trusted provider is enabled** (`TRUSTED_ISOLATION_PROVIDERS` remains empty). The Docker Desktop candidate has **not** been independently accepted.

## Core Principles
- Provider implementation is strictly separated from authorization and orchestration.
- Provider-reported capability flags are **never** equivalent to verified enforcement.
- Ordinary host subprocess execution, timeouts, environment filtering, and Windows Job Objects alone are **insufficient** as a complete sandbox boundary.
- Fake test providers can never enter `TRUSTED_ISOLATION_PROVIDERS` or enable execution.

## Lifecycle State Machine (`ProviderState`)

| From | Allowed Transitions |
| :--- | :--- |
| `unavailable` | `unverified` |
| `unverified` | `ready`, `rejected`, `unavailable` |
| `rejected` | `unverified`, `unavailable` |
| `ready` | `preparing`, `unverified`, `rejected`, `unavailable` |
| `preparing` | `running`, `terminating`, `failed`, `cancelled` |
| `running` | `terminating`, `completed`, `failed`, `timed_out`, `cancelled` |
| `terminating` | `completed`, `failed`, `timed_out`, `cancelled` |
| `completed` | `ready`, `unverified` |
| `failed` | `unverified`, `unavailable` |
| `timed_out` | `unverified`, `unavailable` |
| `cancelled` | `ready`, `unverified`, `unavailable` |

All transitions are validated centrally by `ProviderLifecycle.transition()` and recorded in an immutable audit history. Illegal transitions raise `InvalidTransitionError`.

## Capability Verification Semantics
Each mandatory capability is tracked independently via `CapabilityEvidence`:
`filesystem_isolation`, `read_only_repo_access`, `network_isolation`, `credential_isolation`, `process_isolation`, `cpu_limits`, `memory_limits`, `process_count_limits`, `bounded_output`, `process_tree_termination`, `trace_integrity`.

Verification statuses are explicitly distinguished:
`claimed`, `configured`, `inspected`, `actively_verified`, `verification_failed`, `not_performed`.

Only `actively_verified`, non-expired evidence matching the exact `provider_id` and `provider_version` satisfies a mandatory capability.

## Security Policy Rules (`evaluate_isolation_policy`)
A provider is rejected if any of the following hold:
- `privileged=True`
- `network_mode != "none"`
- `pid_mode != "private"`
- Non-empty `host_fs_mounts`
- `docker_socket_mounted=True`
- Non-empty `device_access`
- Non-empty `linux_capabilities`
- Unexpected `extra_env_keys` outside `allowed_env_keys`
- Missing/non-positive `cpu_limit`, `memory_limit_bytes`, or `pids_limit`
- `repo_mount_read_only=False`
- `process_tree_cleanup_enforced=False`

## Authorization Gate (`authorize_provider_execution`)
All four conditions must hold before execution may begin:
1. `authorized=True`
2. `provider_id in TRUSTED_ISOLATION_PROVIDERS`
3. `lifecycle.state is ProviderState.READY`
4. Non-expired, violation-free `VerificationReport` with all mandatory capabilities `actively_verified` and matching `provider_id`

## Trust Notes
- A running Docker daemon does **not** prove a safe sandbox configuration.
- Running a non-root process inside a container is **not** equivalent to a rootless container daemon.
- Read-only diagnostics (`inspect_host_isolation_environment()`) never install tools, enable features, start Docker Desktop, execute containers, or expose secrets.
