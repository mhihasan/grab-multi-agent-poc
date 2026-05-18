# 07 — Infrastructure

Everything needed to run the system locally on `kind`.

## Cluster Topology

A single-node `kind` cluster (one Docker container hosting the entire k8s control plane + workloads). All 9 components (orchestrator + classifier + 5 agents + redis + postgres) run as `Deployment`s in the `default` namespace, with `ClusterIP` `Service`s for DNS.

```
namespace: default

deployments:
  orchestrator           (1 replica)
  classifier             (1 replica)
  enhancement-agent      (1 replica)
  data-agent             (1 replica)
  code-search-agent      (1 replica)
  oncall-agent           (1 replica)
  summarizer             (1 replica)
  redis                  (1 replica, ephemeral)
  postgres               (1 replica, ephemeral)

secrets:
  openai-secret          (OPENAI_API_KEY)

configmaps:
  postgres-init          (the CREATE TABLE for runs)

services:
  <one ClusterIP per deployment, all on port 8000 (or DB port)>
```

## `kind` Cluster Config

`k8s/kind-config.yaml`
```yaml
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
name: grab-poc
nodes:
  - role: control-plane
    extraPortMappings:
      - containerPort: 30080
        hostPort: 30080
        protocol: TCP
```

Create with:
```bash
kind create cluster --config k8s/kind-config.yaml
```

## Orchestrator Exposure: NodePort

We expose only the orchestrator. NodePort 30080 → container 8000.

`k8s/orchestrator.yaml` (Service excerpt)
```yaml
apiVersion: v1
kind: Service
metadata:
  name: orchestrator
spec:
  type: NodePort
  selector: { app: orchestrator }
  ports:
    - port: 8000
      targetPort: 8000
      nodePort: 30080
```

Reach it from your laptop:
```bash
curl http://localhost:30080/chat -H 'Content-Type: application/json' \
     -d '{"question":"why is bookings empty today?"}'
```

## Base Image Strategy

Two Dockerfiles total:

### `docker/Dockerfile.base`
Shared base for all 7 Python services.

```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY shared/ /app/shared/
COPY requirements-base.txt /app/
RUN pip install --no-cache-dir -r requirements-base.txt
```

`requirements-base.txt`
```
fastapi==0.115.0
uvicorn[standard]==0.30.6
pydantic==2.9.2
```

### Per-service Dockerfiles
Each service has a 5-line Dockerfile that builds on the base.

`services/orchestrator/Dockerfile`
```dockerfile
FROM local/poc-base:dev
COPY services/orchestrator/app/ /app/
COPY services/orchestrator/requirements.txt /app/req.txt
RUN pip install --no-cache-dir -r /app/req.txt
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
```

Same shape for the others. Agents additionally copy their `prompts/` directory.

## Loading Images Into `kind`

`kind` doesn't see your local Docker daemon's images by default. After building:

```bash
kind load docker-image local/orchestrator:dev      --name grab-poc
kind load docker-image local/classifier:dev        --name grab-poc
kind load docker-image local/enhancement-agent:dev --name grab-poc
kind load docker-image local/data-agent:dev        --name grab-poc
kind load docker-image local/code-search-agent:dev --name grab-poc
kind load docker-image local/oncall-agent:dev      --name grab-poc
kind load docker-image local/summarizer:dev        --name grab-poc
```

(No need to load `redis:7` or `postgres:16` — `kind` pulls those from Docker Hub on first use.)

## Kubernetes Manifests

### Secret

`k8s/secrets.yaml`
```yaml
apiVersion: v1
kind: Secret
metadata:
  name: openai-secret
type: Opaque
stringData:
  OPENAI_API_KEY: "REPLACE_ME"
```

> **Don't commit this with a real key.** The runbook covers safe injection.

### Redis

`k8s/redis.yaml`
```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: redis
spec:
  replicas: 1
  selector: { matchLabels: { app: redis } }
  template:
    metadata: { labels: { app: redis } }
    spec:
      containers:
        - name: redis
          image: redis:7-alpine
          ports: [{ containerPort: 6379 }]
---
apiVersion: v1
kind: Service
metadata:
  name: redis
spec:
  selector: { app: redis }
  ports: [{ port: 6379, targetPort: 6379 }]
```

### Postgres

`k8s/postgres.yaml`
```yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: postgres-init
data:
  init.sql: |
    CREATE TABLE IF NOT EXISTS runs (
      session_id   UUID PRIMARY KEY,
      question     TEXT NOT NULL,
      track        TEXT NOT NULL,
      agents_used  TEXT[] NOT NULL,
      final_answer TEXT NOT NULL,
      is_reviewed  BOOLEAN NOT NULL DEFAULT FALSE,
      created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: postgres
spec:
  replicas: 1
  selector: { matchLabels: { app: postgres } }
  template:
    metadata: { labels: { app: postgres } }
    spec:
      containers:
        - name: postgres
          image: postgres:16-alpine
          env:
            - { name: POSTGRES_USER,     value: app }
            - { name: POSTGRES_PASSWORD, value: app }
            - { name: POSTGRES_DB,       value: app }
          ports: [{ containerPort: 5432 }]
          volumeMounts:
            - { name: init, mountPath: /docker-entrypoint-initdb.d }
      volumes:
        - name: init
          configMap: { name: postgres-init }
---
apiVersion: v1
kind: Service
metadata:
  name: postgres
spec:
  selector: { app: postgres }
  ports: [{ port: 5432, targetPort: 5432 }]
```

### Orchestrator

`k8s/orchestrator.yaml`
```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: orchestrator
spec:
  replicas: 1
  selector: { matchLabels: { app: orchestrator } }
  template:
    metadata: { labels: { app: orchestrator } }
    spec:
      containers:
        - name: orchestrator
          image: local/orchestrator:dev
          imagePullPolicy: IfNotPresent
          ports: [{ containerPort: 8000 }]
          env:
            - { name: CLASSIFIER_URL,         value: "http://classifier:8000" }
            - { name: ENHANCEMENT_AGENT_URL,  value: "http://enhancement-agent:8000" }
            - { name: DATA_AGENT_URL,         value: "http://data-agent:8000" }
            - { name: CODE_SEARCH_AGENT_URL,  value: "http://code-search-agent:8000" }
            - { name: ONCALL_AGENT_URL,       value: "http://oncall-agent:8000" }
            - { name: SUMMARIZER_URL,         value: "http://summarizer:8000" }
            - { name: REDIS_URL,              value: "redis://redis:6379/0" }
            - { name: POSTGRES_DSN,           value: "postgresql://app:app@postgres:5432/app" }
---
apiVersion: v1
kind: Service
metadata:
  name: orchestrator
spec:
  type: NodePort
  selector: { app: orchestrator }
  ports:
    - port: 8000
      targetPort: 8000
      nodePort: 30080
```

### Classifier (template for all OpenAI-using services)

`k8s/classifier.yaml`
```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: classifier
spec:
  replicas: 1
  selector: { matchLabels: { app: classifier } }
  template:
    metadata: { labels: { app: classifier } }
    spec:
      containers:
        - name: classifier
          image: local/classifier:dev
          imagePullPolicy: IfNotPresent
          ports: [{ containerPort: 8000 }]
          env:
            - name: OPENAI_API_KEY
              valueFrom:
                secretKeyRef: { name: openai-secret, key: OPENAI_API_KEY }
            - { name: OPENAI_MODEL, value: "gpt-4o-mini" }
---
apiVersion: v1
kind: Service
metadata:
  name: classifier
spec:
  selector: { app: classifier }
  ports: [{ port: 8000, targetPort: 8000 }]
```

The 5 agent manifests look identical to `classifier.yaml` except for `name`, `app:` labels, and image — see the repo for full copies.

## The Makefile (one-command spin-up)

`Makefile` (at repo root)
```makefile
CLUSTER := grab-poc
SERVICES := orchestrator classifier enhancement-agent data-agent \
            code-search-agent oncall-agent summarizer

.PHONY: cluster base images load apply destroy logs

cluster:
	kind create cluster --config k8s/kind-config.yaml

base:
	docker build -t local/poc-base:dev -f docker/Dockerfile.base .

images: base
	@for svc in $(SERVICES); do \
	  echo "Building $$svc..."; \
	  docker build -t local/$$svc:dev -f services/$${svc//-/_}/Dockerfile .; \
	done

load:
	@for svc in $(SERVICES); do \
	  kind load docker-image local/$$svc:dev --name $(CLUSTER); \
	done

apply:
	kubectl apply -f k8s/secrets.yaml
	kubectl apply -f k8s/redis.yaml
	kubectl apply -f k8s/postgres.yaml
	@for svc in $(SERVICES); do \
	  kubectl apply -f k8s/$$svc.yaml; \
	done

up: cluster images load apply
	@echo "PoC up. Wait ~30s for pods, then: curl localhost:30080/chat ..."

destroy:
	kind delete cluster --name $(CLUSTER)

logs:
	kubectl logs -l app=orchestrator --tail=200 -f
```

## Why these choices

| Decision | Rationale |
|---|---|
| `kind` not minikube | Faster, runs in Docker, simpler image loading |
| NodePort over Ingress | Ingress requires an ingress controller install; NodePort = one line |
| Ephemeral Redis/Postgres (no PVCs) | Wiping the cluster wipes state — fine for MVP, removes one moving part |
| Same Service port (8000) everywhere | One thing to remember; DNS names disambiguate |
| Secret only for `OPENAI_API_KEY` | Everything else is non-sensitive config; plain env vars |
| `imagePullPolicy: IfNotPresent` | Forces k8s to use locally-loaded images, not pull from a registry |
