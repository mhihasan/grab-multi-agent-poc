# 08 — Runbook: From Zero to Working PoC

Step-by-step. Should take 10-15 minutes on first run (most of which is Docker image builds).

## 0. Prerequisites Check

```bash
docker version             # any recent version
kind version               # >= 0.20
kubectl version --client   # >= 1.28
python3 --version          # >= 3.11 (only needed for local dev outside k8s)
```

You'll also need an OpenAI API key. Store it as an env var on your laptop:
```bash
export OPENAI_API_KEY=sk-...
```

## 1. Clone / scaffold the repo

Layout you should end up with (matches docs/00-master.md):
```
grab-multi-agent-poc/
├── docs/                       (already created)
├── shared/contracts.py         (from docs/06)
├── docker/Dockerfile.base      (from docs/07)
├── requirements-base.txt       (from docs/07)
├── services/
│   ├── orchestrator/
│   │   ├── Dockerfile
│   │   ├── requirements.txt
│   │   └── app/main.py
│   ├── classifier/
│   │   └── ...same structure...
│   ├── enhancement_agent/
│   │   ├── Dockerfile
│   │   ├── requirements.txt
│   │   ├── prompts/system.txt
│   │   └── app/main.py
│   ├── data_agent/             (same as above)
│   ├── code_search_agent/      (same)
│   ├── oncall_agent/           (same)
│   └── summarizer/             (same)
├── k8s/
│   ├── kind-config.yaml
│   ├── secrets.yaml
│   ├── redis.yaml
│   ├── postgres.yaml
│   ├── orchestrator.yaml
│   ├── classifier.yaml
│   ├── enhancement-agent.yaml
│   ├── data-agent.yaml
│   ├── code-search-agent.yaml
│   ├── oncall-agent.yaml
│   └── summarizer.yaml
└── Makefile
```

## 2. Inject your OpenAI key

```bash
sed -i.bak "s/REPLACE_ME/$OPENAI_API_KEY/" k8s/secrets.yaml
```

Or, the safer "no-secret-in-git" form:
```bash
kubectl create secret generic openai-secret \
        --from-literal=OPENAI_API_KEY=$OPENAI_API_KEY \
        --dry-run=client -o yaml > k8s/secrets.yaml
```

## 3. Bring everything up

```bash
make up
```

This runs:
1. `kind create cluster --config k8s/kind-config.yaml`
2. `docker build` the base image
3. `docker build` each of the 7 services
4. `kind load docker-image` for each
5. `kubectl apply -f k8s/*.yaml` in dependency order

Expected wall time: **5-10 minutes** on first run, **1-2 minutes** on rebuilds.

## 4. Wait for pods

```bash
kubectl get pods -w
```

Expected steady-state:
```
NAME                                 READY   STATUS    RESTARTS
classifier-xxxxx                     1/1     Running   0
code-search-agent-xxxxx              1/1     Running   0
data-agent-xxxxx                     1/1     Running   0
enhancement-agent-xxxxx              1/1     Running   0
oncall-agent-xxxxx                   1/1     Running   0
orchestrator-xxxxx                   1/1     Running   0
postgres-xxxxx                       1/1     Running   0
redis-xxxxx                          1/1     Running   0
summarizer-xxxxx                     1/1     Running   0
```

If anything is `CrashLoopBackOff`, jump to troubleshooting below.

## 5. Smoke-test each service

```bash
for svc in orchestrator classifier enhancement-agent data-agent \
           code-search-agent oncall-agent summarizer; do
  kubectl exec deploy/orchestrator -- \
    curl -s http://$svc:8000/health && echo " ← $svc"
done
```

Each should print `{"status":"ok"}`.

## 6. Hit the orchestrator

### Investigation track
```bash
curl -sS http://localhost:30080/chat \
     -H 'Content-Type: application/json' \
     -d '{"question":"Why are there no rows in bookings_fact for today?"}' \
     | jq
```

Expected response (the exact text varies — it's an LLM):
```json
{
  "session_id": "f6b1...",
  "track": "investigation",
  "agents_used": ["data_agent", "code_search_agent", "oncall_agent", "summarizer"],
  "final_answer": "The bookings_fact table is empty for today because ... ",
  "is_reviewed": false
}
```

### Enhancement track
```bash
curl -sS http://localhost:30080/chat \
     -H 'Content-Type: application/json' \
     -d '{"question":"Add a discount_pct column to the orders table"}' \
     | jq
```

Expected:
```json
{
  "session_id": "...",
  "track": "enhancement",
  "agents_used": ["enhancement_agent"],
  "final_answer": "Schema impact ... Generated DDL ... Merge request ...",
  "is_reviewed": false
}
```

## 7. Inspect what was stored

### Run record in Postgres
```bash
kubectl exec deploy/postgres -- psql -U app -d app \
  -c "SELECT session_id, track, agents_used, is_reviewed FROM runs;"
```

### Session state in Redis
```bash
kubectl exec deploy/redis -- redis-cli KEYS "*"
kubectl exec deploy/redis -- redis-cli GET "session:<paste-session-id>"
```

(LangGraph also writes its own checkpoints under different keys.)

## 8. Watch the chain in real time

In separate terminals:
```bash
kubectl logs -l app=orchestrator      --tail=200 -f
kubectl logs -l app=classifier        --tail=200 -f
kubectl logs -l app=data-agent        --tail=200 -f
kubectl logs -l app=code-search-agent --tail=200 -f
kubectl logs -l app=oncall-agent      --tail=200 -f
kubectl logs -l app=summarizer        --tail=200 -f
```

Send a `/chat` request and watch the logs light up in sequence.

## 9. Iterating

You'll rebuild services as you tweak prompts. The fast loop:

```bash
# Edit services/data_agent/prompts/system.txt
make images load
kubectl rollout restart deploy/data-agent
```

For an even faster prompt-only loop (no rebuild), mount prompts via ConfigMap — left as an exercise.

## 10. Tear down

```bash
make destroy
```

Or partial:
```bash
kubectl delete -f k8s/
kind delete cluster --name grab-poc
```

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Pod `ImagePullBackOff` | image not loaded into kind | `make load` |
| Orchestrator returns 500 with "Classifier returned invalid JSON" | OpenAI model wrapped JSON in prose | Confirm `response_format={"type":"json_object"}` is set; bump model to gpt-4o |
| Orchestrator timeouts when calling agent | agent crash or wrong URL | `kubectl get svc`; check `env:` in orchestrator manifest |
| Postgres connection refused | postgres pod not ready when orchestrator starts | `kubectl rollout restart deploy/orchestrator` after postgres is `Running` |
| OpenAI 401 | secret not set or wrong key | `kubectl get secret openai-secret -o yaml` then base64-decode |
| Container OOM-killed | base image with extras | Bump pod memory `resources.limits.memory: 512Mi` |

## What "done" looks like

- Both example `curl` calls in step 6 return a 200 with a sensible-looking `final_answer`.
- The Postgres `runs` table has rows for each call.
- You can read the orchestrator log and see the sequential HTTP calls to each agent.
- You can swap a prompt, rebuild one image, and see the chain produce different output.

At that point you've reproduced the *shape* of Grab's system end to end — and you can start replacing stubs with real integrations one agent at a time.
