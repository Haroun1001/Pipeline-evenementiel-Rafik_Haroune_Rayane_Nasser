# Rôle 2 : Développeur Worker (le contrôle des rapports)

**Ta mission :** prendre chaque dépôt dans la queue, contrôler le fichier (lignes, mots, octets, SHA-256) et écrire le résultat. Un fichier en échec ne doit jamais bloquer les autres.

**Tu livres :** `worker/` (code, Dockerfile, dépendances) et les tests dans `tests/`.
**Tu t'appuies sur :** `docs/CONTRAT.md` (format du message, champs DynamoDB, gestion d'erreurs).

## Ce que fait le Worker, dans l'ordre

1. Attend un message sur la queue `jobs` (long polling, 20 s).
2. Lit le JSON : `job_id`, `bucket`, `key`.
3. Télécharge le fichier depuis S3.
4. Calcule lignes, mots, octets et SHA-256.
5. Met à jour l'item DynamoDB : `status = DONE` + les résultats + `finished_at`.
6. Supprime le message de la queue.

Si quelque chose échoue (message illisible, fichier absent), il **ne supprime pas le message**. SQS le redonne, et après 3 réceptions il l'envoie tout seul dans `jobs-dlq`. C'est la Plateforme qui a configuré ça ; toi, tu n'as rien à coder pour la DLQ.

## Étapes

### 1. Dépendances (`worker/requirements.txt`)

```
boto3
prometheus-client
```

### 2. Config et secrets

Même fonction `read_secret` que l'API : lit `/run/secrets/<nom>`, sinon la variable d'environnement en majuscules, sinon le service s'arrête. Mêmes variables : `AWS_ENDPOINT_URL`, `AWS_DEFAULT_REGION`, `DDB_TABLE`, `SQS_QUEUE_NAME`, `SQS_WAIT_SECONDS`.

### 3. Le calcul (à isoler dans une fonction pure, facile à tester)

```python
import hashlib

def analyze(data: bytes) -> dict:
    text = data.decode("utf-8", errors="replace")
    return {
        "lines": len(text.splitlines()),
        "words": len(text.split()),
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }
```

Un fichier binaire ne doit pas faire planter le calcul : `errors="replace"` s'en charge.

### 4. La boucle principale (`worker/worker.py`)

```python
import json, signal, time
from datetime import datetime, timezone
from prometheus_client import Counter, Histogram, start_http_server

running = True
def stop(*_):
    global running
    running = False
signal.signal(signal.SIGTERM, stop)   # arrêt propre pendant un rolling update
signal.signal(signal.SIGINT, stop)

JOBS = Counter("worker_jobs_processed_total", "Jobs traités", ["result"])
DURATION = Histogram("worker_job_duration_seconds", "Durée d'un job")

def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def handle(msg):
    body = json.loads(msg["Body"])                      # peut lever : message illisible
    job_id, bucket, key = body["job_id"], body["bucket"], body["key"]
    start = time.time()
    try:
        data = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    except Exception as e:                              # fichier absent ou illisible
        table.update_item(
            Key={"job_id": job_id},
            UpdateExpression="SET #s = :s, #e = :e, finished_at = :t",
            ExpressionAttributeNames={"#s": "status", "#e": "error"},
            ExpressionAttributeValues={":s": "FAILED", ":e": str(e)[:200], ":t": now()},
        )
        JOBS.labels("failed").inc()
        raise                                           # le message n'est pas supprimé
    r = analyze(data)
    table.update_item(
        Key={"job_id": job_id},
        UpdateExpression="SET #s = :s, #l = :l, words = :w, #b = :b, sha256 = :h, finished_at = :t",
        ExpressionAttributeNames={"#s": "status", "#l": "lines", "#b": "bytes"},
        ExpressionAttributeValues={":s": "DONE", ":l": r["lines"], ":w": r["words"],
                                   ":b": r["bytes"], ":h": r["sha256"], ":t": now()},
    )
    JOBS.labels("done").inc()
    DURATION.observe(time.time() - start)

def main():
    start_http_server(9100)                             # /metrics
    while running:
        resp = sqs.receive_message(QueueUrl=queue_url, MaxNumberOfMessages=1,
                                   WaitTimeSeconds=WAIT)
        for msg in resp.get("Messages", []):
            try:
                handle(msg)
                sqs.delete_message(QueueUrl=queue_url, ReceiptHandle=msg["ReceiptHandle"])
            except Exception as e:
                print(f"échec message {msg.get('MessageId')}: {e}", flush=True)
```

Points d'attention :
- `status`, `lines`, `bytes` et `error` sont des mots réservés DynamoDB : il faut les passer par `ExpressionAttributeNames` (comme ci-dessus), sinon `update_item` échoue.
- Ne fais jamais planter la boucle sur un message : tout est dans le `try/except`.
- Pas d'écriture sur disque : l'image est en lecture seule.

### 5. Dockerfile (`worker/Dockerfile`)

```dockerfile
FROM python:3.12-slim
RUN useradd --uid 10001 --no-create-home appuser
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY worker.py .
USER 10001
EXPOSE 9100
CMD ["python", "worker.py"]
```

### 6. Healthcheck

Le Worker n'a pas de route `/healthz`. Pour la Plateforme, propose de tester `/metrics` sur le port 9100 (par exemple avec `python -c "import urllib.request; urllib.request.urlopen('http://localhost:9100/metrics')"`), car l'image slim n'a pas `curl`.

### 7. Tests (`tests/test_worker.py`)

- `analyze` sur un texte simple : vérifie lignes, mots, octets, et un SHA-256 connu ;
- `analyze` sur un fichier vide et sur des octets non UTF-8 : pas d'erreur ;
- `handle` avec des mocks : cas succès (DONE écrit), cas S3 absent (FAILED écrit, exception levée), cas JSON invalide (exception levée).

Lance `ruff check worker tests` puis `pytest`.

## Définition de « terminé »

- [ ] Le Worker consomme la queue en local avec Floci.
- [ ] Un fichier déposé via l'API passe à DONE avec les bons chiffres et le bon SHA-256 (compare avec `sha256sum`).
- [ ] Un message invalide finit en `jobs-dlq` après 3 réceptions, sans bloquer les autres.
- [ ] `/metrics` répond sur le port 9100.
- [ ] L'image tourne en non-root et en lecture seule.

## Tu dépends de

- **Plateforme** : Floci et l'init (bucket, queue avec sa DLQ, table).
- **API** : rien, sauf le format du message (déjà dans le contrat). Pour tester seul, envoie un message à la main avec `aws sqs send-message`.

## Qui dépend de toi

- **CI & Ops** : ton Dockerfile et tes tests ; ton `/metrics` pour Prometheus et Grafana.

## Règles d'équipe

Une branche par tâche (`worker/analyze`, `worker/dlq`...), une PR relue par au moins un autre membre, jamais de push direct sur `main`.
