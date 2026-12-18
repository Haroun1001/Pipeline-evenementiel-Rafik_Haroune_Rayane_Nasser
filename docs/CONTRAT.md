# 📜 Contrat d'interface — v1

> Source de vérité partagée par l'API, le worker, la plateforme et la CI.
> Toute modification ultérieure passe par une PR relue par les rôles concernés.
>
> Validé par : API ☑ · Worker ☑ · Plateforme ☑ · CI & Ops ☑

## Ressources AWS (Floci)

| Élément | Valeur |
|---|---|
| Endpoint (dans le réseau Docker) | `http://floci:4566` |
| Région | `us-east-1` |
| Bucket S3 | `uploads` |
| Queue SQS | `jobs` |
| Dead-letter queue | `jobs-dlq`, `maxReceiveCount=3` |
| Table DynamoDB | `results`, clé de partition `job_id` (S) |
| Clé S3 d'un fichier | `<job_id>/<nom_de_fichier>` (nom nettoyé avec `secure_filename`) |

Le `job_id` est un UUID v4 généré par l'API.

## Message SQS (JSON, publié par l'API)

```json
{
  "job_id": "3f2b8c1e-8d4a-4b8e-9a52-1c0f2f6d7a10",
  "bucket": "uploads",
  "key": "3f2b8c1e-8d4a-4b8e-9a52-1c0f2f6d7a10/rapport.pdf",
  "filename": "rapport.pdf",
  "submitted_at": "2026-12-18T10:42:00+00:00"
}
```

- Champs **obligatoires** pour le worker : `job_id`, `bucket`, `key`. Il ne doit pas exiger les autres
  (le script `scripts/check.sh worker` envoie un message sans `filename`).
- Dates au format ISO 8601, en UTC.

## Item DynamoDB (`results`)

| Attribut | Type | Écrit par | Remarque |
|---|---|---|---|
| `job_id` | S | API | clé de partition |
| `status` | S | API puis worker | `PENDING`, `DONE` ou `FAILED` |
| `filename` | S | API | nom nettoyé |
| `submitted_at` | S | API | |
| `processed_at` | S | worker | présent si `DONE` ou `FAILED` |
| `lines` | N | worker | `DONE` uniquement |
| `words` | N | worker | `DONE` uniquement |
| `bytes` | N | worker | `DONE` uniquement |
| `sha256` | S | worker | hexadécimal minuscule, `DONE` uniquement |
| `error` | S | worker | `FAILED` uniquement |

L'API écrit l'item `PENDING` **avant** de publier le message SQS.

## API HTTP (port 8000)

| Route | Requête | Réponses |
|---|---|---|
| `POST /upload` | `multipart/form-data`, champ `file` | `202` `{"job_id": "..."}` ; `400` `{"error": "..."}` si fichier absent ou vide ; `413` si > 10 Mo |
| `GET /status/<job_id>` | | `200` item DynamoDB en JSON (nombres en entiers) ; `404` `{"error": "..."}` si inconnu |
| `GET /healthz` | | `200` `{"status": "ok", "version": "<APP_VERSION>"}` ; `503` `{"status": "error"}` si Floci injoignable |
| `GET /metrics` | | format texte Prometheus |

## Gestion des erreurs du worker

| Cas | Décision |
|---|---|
| Succès | écrit l'item `DONE` (`lines`, `words`, `bytes`, `sha256`, `processed_at`), supprime le message |
| Fichier S3 absent (`NoSuchKey`) | écrit `FAILED` avec `error`, supprime le message (inutile de réessayer), compte dans `jobs_failed_total` |
| Message illisible (JSON invalide, champ manquant) ou autre exception | ne supprime pas le message, remet sa visibilité à 0 pour un nouvel essai ; après 3 réceptions SQS l'envoie dans `jobs-dlq` ; compte dans `jobs_failed_total` |

Le worker ne plante jamais à cause d'un message. Il lit la queue en long polling (`WaitTimeSeconds=10`, jusqu'à 5 messages).

## Métriques Prometheus

| Service | Port | Métriques |
|---|---|---|
| API | 8000 (`/metrics`) | `uploads_total` (Counter), `http_requests_total{route,code}` (Counter), `upload_bytes` (Histogram) |
| Worker | 9100 (`/metrics`) | `jobs_processed_total` (Counter), `jobs_failed_total` (Counter), `job_processing_seconds` (Histogram) |

## Configuration commune

| Variable | Défaut |
|---|---|
| `AWS_ENDPOINT_URL` | `http://floci:4566` |
| `AWS_DEFAULT_REGION` | `us-east-1` |
| `BUCKET_NAME` | `uploads` |
| `QUEUE_NAME` | `jobs` |
| `TABLE_NAME` | `results` |
| `METRICS_PORT` (worker) | `9100` |
| `SECRETS_DIR` | `/run/secrets` |
| `APP_VERSION` (API) | `dev` |

**Secrets** : `aws_access_key_id` et `aws_secret_access_key`, lus dans `/run/secrets/<nom>` ; s'ils n'existent pas, repli sur les variables d'environnement `AWS_ACCESS_KEY_ID` et `AWS_SECRET_ACCESS_KEY`. Un secret n'est jamais affiché dans les logs.

## Services, réseaux et ports

| Service | Port | Réseau(x) | Réplicas (Swarm) |
|---|---|---|---|
| `api` | 8000 | front + back | 2 |
| `worker` | 9100 | back | 2 |
| `floci` | 4566 | back | 1 |
| `init` | | back | ponctuel |
| `prometheus` | 9090 | front + back | 1 |
| `grafana` | 3000 | front | 1 |
| `portainer` | 9000 | front | 1 |

Volumes : `floci-data`, `prometheus-data`, `grafana-data`, `portainer-data`.

## Images

| Contexte | Nom |
|---|---|
| Compose et Swarm | `${REGISTRY:-localhost:5000}/pipeline-api:${TAG}` et `.../pipeline-worker:${TAG}` |
| GHCR | `ghcr.io/<proprietaire>/<depot>/api` et `.../worker` (tags `sha-<court>`, `latest`, semver sur tag `v*`) |
