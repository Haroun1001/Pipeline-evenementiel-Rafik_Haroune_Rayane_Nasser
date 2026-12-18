# Rôle 1 : Développeur API (le guichet de dépôt)

**Ta mission :** recevoir le fichier de l'étudiant, répondre tout de suite avec un `job_id`, et laisser le travail lourd au Worker.

**Tu livres :** `api/` (code, Dockerfile, dépendances) et les tests dans `tests/`.
**Tu t'appuies sur :** `docs/CONTRAT.md` (noms, formats, routes). Ne change rien sans PR.

## Ce que fait l'API, dans l'ordre

1. Reçoit `POST /upload` (champ `file`).
2. Génère un `job_id` (UUID v4) et nettoie le nom de fichier.
3. Dépose le fichier dans S3 : clé `<job_id>/<nom>`.
4. Crée l'item DynamoDB `results` avec `status = PENDING`.
5. Publie le message JSON dans la queue SQS `jobs`.
6. Répond `202` avec `{"job_id": "...", "status": "PENDING"}`.

L'ordre compte : l'item PENDING doit exister **avant** le message SQS, sinon le Worker peut finir avant que l'item soit créé.

## Étapes

### 1. Dépendances (`api/requirements.txt`)

```
flask
gunicorn
boto3
prometheus-client
```

### 2. Lecture des secrets et de la config

```python
import os

def read_secret(name):
    path = f"/run/secrets/{name}"
    if os.path.exists(path):
        with open(path) as f:
            return f.read().strip()
    value = os.environ.get(name.upper())
    if value is None:
        raise SystemExit(f"secret manquant : {name}")
    return value

ENDPOINT = os.environ.get("AWS_ENDPOINT_URL", "http://floci:4566")
REGION = os.environ.get("AWS_DEFAULT_REGION", "us-east-1")
BUCKET = os.environ.get("S3_BUCKET", "uploads")
QUEUE_NAME = os.environ.get("SQS_QUEUE_NAME", "jobs")
TABLE_NAME = os.environ.get("DDB_TABLE", "results")
```

Ne jamais afficher un secret dans les logs.

### 3. Clients AWS (vers Floci)

```python
import boto3

creds = dict(
    endpoint_url=ENDPOINT,
    region_name=REGION,
    aws_access_key_id=read_secret("aws_access_key_id"),
    aws_secret_access_key=read_secret("aws_secret_access_key"),
)
s3 = boto3.client("s3", **creds)
sqs = boto3.client("sqs", **creds)
table = boto3.resource("dynamodb", **creds).Table(TABLE_NAME)
queue_url = sqs.get_queue_url(QueueName=QUEUE_NAME)["QueueUrl"]
```

Attention : si `get_queue_url` échoue au démarrage (Floci pas prêt, init pas passé), l'API plante. Fais une petite boucle de réessai (5 essais, 2 s d'écart) plutôt que de planter tout de suite.

### 4. Les routes (`api/app.py`)

```python
import json, re, uuid
from datetime import datetime, timezone
from flask import Flask, jsonify, request

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024  # 10 Mo

@app.post("/upload")
def upload():
    f = request.files.get("file")
    if f is None or f.filename == "":
        return jsonify(error="fichier absent"), 400
    data = f.read()
    if not data:
        return jsonify(error="fichier vide"), 400

    job_id = str(uuid.uuid4())
    filename = re.sub(r"[^A-Za-z0-9._-]", "_", f.filename)
    key = f"{job_id}/{filename}"
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    s3.put_object(Bucket=BUCKET, Key=key, Body=data)
    table.put_item(Item={
        "job_id": job_id, "status": "PENDING", "filename": filename,
        "s3_key": key, "submitted_at": now,
    })
    sqs.send_message(QueueUrl=queue_url, MessageBody=json.dumps({
        "job_id": job_id, "bucket": BUCKET, "key": key,
        "filename": filename, "size": len(data), "submitted_at": now,
    }))
    return jsonify(job_id=job_id, status="PENDING"), 202

@app.get("/status/<job_id>")
def status(job_id):
    item = table.get_item(Key={"job_id": job_id}).get("Item")
    if item is None:
        return jsonify(error="job inconnu"), 404
    # DynamoDB renvoie des Decimal : on les convertit pour le JSON
    item = {k: (int(v) if hasattr(v, "as_integer_ratio") else v) for k, v in item.items()}
    return jsonify(item), 200

@app.get("/healthz")
def healthz():
    return jsonify(status="ok"), 200

@app.errorhandler(413)
def too_large(_):
    return jsonify(error="fichier trop gros (10 Mo max)"), 413
```

### 5. Métriques (`GET /metrics`)

Utilise `prometheus_client` avec les noms du contrat : `api_uploads_total{status}` (compteur) et `api_request_duration_seconds{route}` (histogramme). Incrémente `accepted` ou `rejected` dans `/upload`, et sers `generate_latest()` sur `/metrics`.

### 6. Dockerfile (`api/Dockerfile`)

```dockerfile
FROM python:3.12-slim
RUN useradd --uid 10001 --no-create-home appuser
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
USER 10001
EXPOSE 8000
CMD ["gunicorn", "-b", "0.0.0.0:8000", "-w", "2", "app:app"]
```

L'image doit marcher en **lecture seule** (la Plateforme met `read_only: true`) : n'écris nulle part, sauf dans `/tmp`.

### 7. Tests (`tests/test_api.py`)

Avec `pytest` et `unittest.mock` (remplace `s3`, `sqs`, `table` par des mocks). Teste au minimum :
- upload valide : `202`, un `job_id`, un appel à S3, DynamoDB et SQS dans cet ordre ;
- upload sans fichier : `400` ;
- upload vide : `400` ;
- status connu : `200` ; status inconnu : `404` ;
- `/healthz` : `200`.

Lance-les avec `ruff check api tests` puis `pytest`.

## Définition de « terminé »

- [ ] `docker compose up` : l'API est `healthy`.
- [ ] Un `curl -F file=@test.txt http://localhost:8000/upload` renvoie 202 et un `job_id`.
- [ ] `GET /status/<job_id>` passe de PENDING à DONE (quand le Worker est là).
- [ ] L'image tourne en non-root et en lecture seule.
- [ ] `ruff` et les tests passent.

## Tu dépends de

- **Plateforme** : Floci et le conteneur d'init (bucket, queue, table) pour tester en local.
- **Worker** : uniquement le format du message SQS, déjà fixé dans le contrat.

## Qui dépend de toi

- **CI & Ops** : ton Dockerfile et tes tests pour le build, Trivy et l'e2e ; ton `/metrics` pour Prometheus.

## Règles d'équipe

Une branche par tâche (`api/upload`, `api/status`...), une PR relue par au moins un autre membre, jamais de push direct sur `main`.
