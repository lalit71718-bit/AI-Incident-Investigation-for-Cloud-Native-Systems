# Least privilege: what a telemetry collector would be allowed to do

**Status: a written definition only. It has not been applied to any cluster or tested.** AEGIS today holds no cluster or Kubernetes credentials at all: the harness reads a local OpenTelemetry Demo over HTTP, and no remediation action can reach a cluster. The one action that can be executed restarts a service of the isolated test shop on the same computer ([STAGE_3_REMEDIATION.md](STAGE_3_REMEDIATION.md)).

For a Kubernetes deployment, a collector would get its own service account that can read and nothing else:

```yaml
apiVersion: v1
kind: ServiceAccount
metadata: { name: aegis-collector, namespace: observed }
---
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata: { name: aegis-collector-read, namespace: observed }
rules:
  - apiGroups: [""]
    resources: ["pods", "pods/log", "events", "services"]
    verbs: ["get", "list", "watch"]
  - apiGroups: ["apps"]
    resources: ["deployments", "replicasets"]
    verbs: ["get", "list", "watch"]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata: { name: aegis-collector-read, namespace: observed }
subjects: [{ kind: ServiceAccount, name: aegis-collector, namespace: observed }]
roleRef: { apiGroup: rbac.authorization.k8s.io, kind: Role, name: aegis-collector-read }
```

Deliberately left out: `secrets` and `configmaps` (they often hold credentials), `pods/exec`, and every write verb (`create`, `update`, `patch`, `delete`). Metrics and traces would be read through the query APIs of Prometheus and Jaeger or Tempo with a read-only token. Executing remediation in a cluster would need a separate account, a separate safety case and is out of scope.
