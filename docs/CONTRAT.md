# Contrat d'interface v1

Source de vérité partagée par l'API, le Worker, la Plateforme et la CI & Ops.
Toute modification passe par une PR relue par les rôles concernés.

## Validation

- [ ] API
- [ ] Worker
- [ ] Plateforme
- [ ] CI & Ops

## Ressources AWS (Floci)

| Élément | Valeur |
|---|---|
| Endpoint (réseau Docker) | `http://floci:4566` |
| Région | `us-east-1` |
| Bucket S3 | `uploads` |
| Clé S3 d'un fichier | `<job_id>/<nom_fichier_nettoyé>` |
| Queue SQS | `jobs` |
| Dead-letter queue | `jobs-dlq` |
| `maxReceiveCount` | `3` |
| Visibility timeout | `60` secondes |
| Long polling | `20` secondes |
| Table DynamoDB | `results` (clé de partition : `job_id`, type S) |

Le `job_id` est un UUID v4 généré par l'API (ex. `3f2b8c1e-...`).
Le nom de fichier est nettoyé par l'API (caractères autorisés : lettres, chiffres, `.`, `_`, `-`).

## Message SQS (JSON publié par l'API)

```json
{
  "job_id": "3f2b8c1e-8d4a-4b8e-9a52-1c0f2f6d7a10",
  "bucket": "uploads",
  "key": "3f2b8c1e-8d4a-4b8e-9a52-1c0f2f6d7a10/rapport.pdf",
  "filename": "rapport.pdf",
  "size": 48213,
  "submitted_at": "2026-12-18T10:42:00Z"
}
```

Dates au format ISO 8601, en UTC.

## Item DynamoDB (`results`)

| Champ | Type | Description |
|---|---|---|
| `job_id` | S | Clé de partition |
| `status` | S | `PENDING`, `DONE` ou `FAILED` |
| `filename` | S | Nom d'origine nettoyé |
| `s3_key` | S | Clé S3 du fichier |
| `submitted_at` | S | Écrit par l'API |
| `finished_at` | S | Écrit par le Worker (DONE ou FAILED) |
| `lines` | N | Nombre de lignes (DONE uniquement) |
| `words` | N | Nombre de mots (DONE uniquement) |
| `bytes` | N | Nombre d'octets (DONE uniquement) |
| `sha256` | S | Empreinte hexadécimale en minuscules (DONE uniquement) |
| `error` | S | Raison de l'échec (FAILED uniquement) |

L'API crée l'item en `PENDING` **avant** de publier le message SQS.
Le Worker ne fait que le mettre à jour.

## API HTTP (port 8000)

| Route | Requête | Réponse |
|---|---|---|
| `POST /upload` | `multipart/form-data`, champ `file` | `202` `{"job_id": "...", "status": "PENDING"}` ; `400` si fichier absent ou vide ; `413` si > 10 Mo |
| `GET /status/<job_id>` | | `200` avec l'item DynamoDB en JSON ; `404` si `job_id` inconnu |
| `GET /healthz` | | `200` `{"status": "ok"}` |
| `GET /metrics` | | Format texte Prometheus |

Les erreurs sont renvoyées en JSON : `{"error": "message"}`.

## Gestion des erreurs du Worker

| Cas | Comportement |
|---|---|
| Succès | Écrit `DONE` avec `lines`, `words`, `bytes`, `sha256`, `finished_at`, puis supprime le message |
| Fichier S3 absent ou illisible | Écrit `FAILED` avec `error`, ne supprime pas le message. Après 3 réceptions, SQS l'envoie en `jobs-dlq` |
| Message illisible (JSON invalide, champ manquant) | Journalise l'erreur, ne supprime pas le message. Après 3 réceptions, SQS l'envoie en `jobs-dlq` |

Un fichier en échec ne doit jamais bloquer le traitement des autres messages.

## Métriques Prometheus

| Service | Port | Chemin |
|---|---|---|
| API | 8000 | `/metrics` |
| Worker | 9100 | `/metrics` |

| Métrique | Type | Labels | Service |
|---|---|---|---|
| `api_uploads_total` | counter | `status` (`accepted`, `rejected`) | API |
| `api_request_duration_seconds` | histogram | `route` | API |
| `worker_jobs_processed_total` | counter | `result` (`done`, `failed`) | Worker |
| `worker_job_duration_seconds` | histogram | | Worker |

## Configuration commune (variables d'environnement)

| Variable | Valeur par défaut |
|---|---|
| `AWS_ENDPOINT_URL` | `http://floci:4566` |
| `AWS_DEFAULT_REGION` | `us-east-1` |
| `S3_BUCKET` | `uploads` |
| `SQS_QUEUE_NAME` | `jobs` |
| `DDB_TABLE` | `results` |
| `SQS_WAIT_SECONDS` | `20` |
| `LOG_LEVEL` | `INFO` |

## Secrets (Docker Secrets)

| Secret | Contenu |
|---|---|
| `aws_access_key_id` | Identifiant AWS (valeur de test pour Floci) |
| `aws_secret_access_key` | Clé secrète AWS (valeur de test pour Floci) |

- Lecture : `/run/secrets/<nom_du_secret>`.
- Les services (API, Worker, init) lisent le fichier s'il existe, sinon la variable d'environnement du même nom en majuscules.
- Si aucune des deux n'existe, le service s'arrête avec un code de sortie non nul (échec rapide).
- Un secret n'est jamais écrit dans les logs.

## Services, réseaux et ports

| Service | Port | Réseau(x) | Réplicas |
|---|---|---|---|
| `api` | 8000 | front + back | 2 |
| `worker` | 9100 | back | 2 |
| `floci` | 4566 | back | 1 |
| `init` | | back | ponctuel |
| `prometheus` | 9090 | front + back | 1 |
| `grafana` | 3000 | front | 1 |
| `portainer` | 9000 | front | 1 |

Réseaux overlay : `front` et `back`.
Volumes : `floci-data`, `prometheus-data`, `grafana-data`, `portainer-data`.

## Images

| Image | Nom |
|---|---|
| GHCR | `ghcr.io/<proprietaire>/<depot>/api:<tag>` et `.../worker:<tag>` |
| Registre local (Swarm) | `localhost:5000/api:<tag>` et `localhost:5000/worker:<tag>` |

Les conteneurs tournent en non-root, avec un système de fichiers en lecture seule.
