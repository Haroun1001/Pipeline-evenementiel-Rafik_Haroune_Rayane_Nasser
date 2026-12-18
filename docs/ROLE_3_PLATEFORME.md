# Rôle 3 : Ingénieur Plateforme (l'infrastructure)

**Ta mission :** faire tourner toute la plateforme : Floci, l'initialisation AWS, les réseaux, les volumes, les secrets, puis le déploiement sur Docker Swarm.

**Tu livres :** `infra/init/`, `compose.yml` (pour développer) et `stack.yml` (pour Swarm).
**Tu t'appuies sur :** `docs/CONTRAT.md` (noms, ports, secrets, réseaux, volumes).

**Tu es le goulot d'étranglement de l'équipe.** L'API et le Worker ne peuvent rien tester sans toi. Livre très vite une première version minimale (Floci + init), puis améliore.

Le dépôt contient déjà un `compose.yml` et un `stack.yml` de départ : complète-les, ne repars pas de zéro. Vérifie dedans le nom exact de l'image Floci et son fonctionnement.

## Étape 1 (priorité absolue) : Floci + init, dans `compose.yml`

Objectif : `docker compose up` démarre Floci, puis l'init crée les ressources, puis les autres services peuvent démarrer.

### Script d'init (`infra/init/init.sh`)

Il doit pouvoir être relancé sans erreur (idempotent).

```bash
#!/bin/sh
set -e
export AWS_ACCESS_KEY_ID="$(cat /run/secrets/aws_access_key_id 2>/dev/null || echo "$AWS_ACCESS_KEY_ID")"
export AWS_SECRET_ACCESS_KEY="$(cat /run/secrets/aws_secret_access_key 2>/dev/null || echo "$AWS_SECRET_ACCESS_KEY")"
EP="--endpoint-url ${AWS_ENDPOINT_URL:-http://floci:4566}"

# attendre que Floci réponde
for i in $(seq 1 30); do
  aws $EP s3 ls >/dev/null 2>&1 && break
  sleep 2
done

aws $EP s3 mb s3://uploads 2>/dev/null || true

aws $EP sqs create-queue --queue-name jobs-dlq >/dev/null
DLQ_URL=$(aws $EP sqs get-queue-url --queue-name jobs-dlq --query QueueUrl --output text)
DLQ_ARN=$(aws $EP sqs get-queue-attributes --queue-url "$DLQ_URL" \
  --attribute-names QueueArn --query Attributes.QueueArn --output text)

aws $EP sqs create-queue --queue-name jobs --attributes "{
  \"VisibilityTimeout\": \"60\",
  \"RedrivePolicy\": \"{\\\"deadLetterTargetArn\\\":\\\"$DLQ_ARN\\\",\\\"maxReceiveCount\\\":\\\"3\\\"}\"
}" >/dev/null

aws $EP dynamodb create-table --table-name results \
  --attribute-definitions AttributeName=job_id,AttributeType=S \
  --key-schema AttributeName=job_id,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST 2>/dev/null || true

echo "init terminée"
```

Dockerfile de l'init : une image avec l'AWS CLI (par exemple `amazon/aws-cli` avec `--entrypoint sh`, ou une image Alpine où tu installes `aws-cli`), le script copié dedans. Ce service s'exécute une fois puis s'arrête.

### Dans `compose.yml`

Ordre de démarrage : `floci` → `init` (condition `service_completed_successfully`) → `api` et `worker`. Utilise `depends_on` avec des conditions et des `healthcheck`.

## Étape 2 : le reste de la plateforme

- **Réseaux** : `front` et `back`. API sur les deux ; Worker, Floci, init sur `back` ; Grafana et Portainer sur `front` ; Prometheus sur les deux.
- **Volumes nommés** : `floci-data`, `prometheus-data`, `grafana-data`, `portainer-data`.
- **Healthchecks** : API sur `/healthz`, Worker sur `/metrics` (port 9100), Floci sur son endpoint. Les images slim n'ont pas `curl` : teste avec `python -c "import urllib.request; ..."`.
- **Sécurité des conteneurs** (API et Worker) :
  ```yaml
  user: "10001"
  read_only: true
  tmpfs:
    - /tmp
  cap_drop:
    - ALL
  ```
  Si un service refuse de démarrer en lecture seule, trouve ce qu'il écrit et ajoute un `tmpfs`, plutôt que de retirer `read_only`.
- **Secrets** : `aws_access_key_id` et `aws_secret_access_key`, montés dans l'API, le Worker et l'init. Jamais de secret en clair dans `compose.yml`, `stack.yml` ou les logs.

## Étape 3 : Docker Swarm (`stack.yml`, séquence 3)

### Mise en place

```bash
docker swarm init
docker network create --driver overlay front
docker network create --driver overlay back
printf 'test' | docker secret create aws_access_key_id -
printf 'test' | docker secret create aws_secret_access_key -
docker stack deploy -c stack.yml pipeline
```

(Les valeurs `test` conviennent pour Floci, mais ce sont des exemples : mets celles qui sont prévues dans le dépôt.)

Si les réseaux et secrets sont déclarés dans `stack.yml`, adapte pour ne pas les créer deux fois.

### Ce que `stack.yml` doit contenir

- Images depuis le registre local : `localhost:5000/api:<tag>` et `localhost:5000/worker:<tag>` (le registre est monté par CI & Ops dans `swarm-up.sh`).
- `deploy.replicas: 2` pour l'API et le Worker.
- Rolling update sans coupure :
  ```yaml
  deploy:
    replicas: 2
    update_config:
      parallelism: 1
      delay: 10s
      order: start-first
      failure_action: rollback
    rollback_config:
      parallelism: 1
    restart_policy:
      condition: on-failure
  ```
- Les mêmes healthchecks, volumes, réseaux et secrets que `compose.yml`.
- Prometheus : pour voir les 2 réplicas, utilise la découverte DNS (`tasks.api`, `tasks.worker`). Ça se règle avec CI & Ops, qui écrit `prometheus.yml`.

### Démonstration à préparer

```bash
docker service ls
docker service ps pipeline_api
docker service update --image localhost:5000/api:v2 pipeline_api   # rolling update
docker service rollback pipeline_api                               # rollback
```

Prépare un rolling update **pendant des dépôts en continu** (pour prouver l'absence de coupure) et un rollback après une mauvaise image.

## Définition de « terminé »

- [ ] **Version 1 (à livrer en premier)** : `docker compose up` démarre Floci et l'init, les ressources existent.
- [ ] Tous les services sont `healthy` avec `docker compose up`.
- [ ] Les réseaux, volumes et secrets respectent le contrat.
- [ ] API et Worker en non-root, lecture seule.
- [ ] `docker stack deploy` fonctionne avec 2 réplicas.
- [ ] Rolling update et rollback démontrés.

## Tu dépends de

- **API et Worker** : leurs Dockerfiles et leurs ports pour compléter `compose.yml`. En attendant, avance sur Floci et l'init, qui ne dépendent de personne.

## Qui dépend de toi

- **API et Worker** : Floci et l'init pour tester (livre-les en premier).
- **CI & Ops** : le `compose.yml` fonctionnel pour l'e2e, et le `stack.yml` pour `swarm-up.sh`.

## Règles d'équipe

Une branche par tâche (`infra/init`, `infra/swarm`...), une PR relue par au moins un autre membre, jamais de push direct sur `main`.
