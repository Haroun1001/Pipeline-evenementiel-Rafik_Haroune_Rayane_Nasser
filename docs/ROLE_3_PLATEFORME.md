# Rôle 3 : Ingénieur Plateforme (l'infrastructure)

**Mission :** faire tourner toute la plateforme : Floci, l'initialisation AWS, les réseaux, les volumes, les secrets, puis le déploiement sur Docker Swarm.

**Tu travailles dans :** `infra/`, `compose.yml`, `stack.yml` (propriété du rôle Plateforme dans `CODEOWNERS`).
**Référence :** `docs/CONTRAT.md`.

**Tu es le goulot d'étranglement de l'équipe : l'API et le Worker ne peuvent rien tester pour de vrai sans toi.** Livre en premier le script d'init, puis le reste.

Le dépôt contient déjà un `compose.yml` et un `stack.yml` avec des `TODO(infra)` : **tu les remplis, tu ne repars pas de zéro.** Floci (`floci/floci`), l'init (`amazon/aws-cli`), Prometheus et Grafana y sont déjà déclarés.

## Étape 1 (priorité) : `infra/init/init-aws.sh`

Le script doit être **idempotent** (relançable sans erreur). Il a trois `TODO(infra)` :

1. **Bucket** : `aws s3api head-bucket --bucket "$BUCKET_NAME" || aws s3api create-bucket --bucket "$BUCKET_NAME"`.
2. **DLQ et queue** : crée `jobs-dlq`, récupère son ARN (`get-queue-attributes --attribute-names QueueArn`), crée `jobs`, puis applique avec `set-queue-attributes` une `RedrivePolicy` `{"deadLetterTargetArn": "<ARN>", "maxReceiveCount": "3"}` (en JSON, dans une chaîne).
3. **Table** : `describe-table`, et si elle n'existe pas, `create-table --table-name "$TABLE_NAME"` avec la clé `job_id` (S), `--billing-mode PAY_PER_REQUEST`, puis `aws dynamodb wait table-exists`.

Test : `docker compose up -d --build` puis `docker compose logs init`, et deux fois de suite (sans erreur).

## Étape 2 : `compose.yml` (développement)

- **Durcissement** : remplis l'ancre `x-hardening` (`user: "10001"`, `cap_drop: [ALL]`, `read_only: true`, `tmpfs: [/tmp]`, `security_opt: [no-new-privileges:true]`) et fusionne-la dans `api` et `worker` (déjà `<<: *hardening`). Si un service refuse de démarrer en lecture seule, trouve ce qu'il écrit et ajoute un `tmpfs`, plutôt que de retirer `read_only`.
- **Réseaux** `front` et `back` : API sur les deux, Worker sur `back` seulement, Floci sur `back` seulement.
- **Volumes nommés** : `floci-data`, `prometheus-data`, `grafana-data` (et `portainer-data` en Swarm). Active la persistance de Floci (`FLOCI_STORAGE_MODE`, `FLOCI_STORAGE_PERSISTENT_PATH`) et monte `floci-data`.
- **Healthchecks** pour `api` (`/healthz`) et `worker` (`/metrics` sur 9100). Les images slim n'ont pas `curl` : teste avec `python -c "import urllib.request; urllib.request.urlopen(...)"`.

## Étape 3 : `stack.yml` (Swarm, séquence 3)

- **Secrets** : `aws_access_key_id` et `aws_secret_access_key`, montés dans l'API, le Worker **et l'init** (l'init en a besoin, `TODO(infra)` dans le fichier). Aucun secret en clair dans les fichiers.
- Durcissement et **2 replicas** pour l'API et le Worker (SQS répartit les messages).
- **Rolling update sans coupure** :
  ```yaml
  deploy:
    replicas: 2
    update_config: {parallelism: 1, delay: 10s, order: start-first, failure_action: rollback}
    rollback_config: {parallelism: 1}
    restart_policy: {condition: on-failure}
  ```
- Portainer (port 9000, volume `portainer-data`, réseau `front`), Prometheus sur les deux réseaux. Prometheus utilise `observability/prometheus/prometheus.swarm.yml` (écrit par CI & Ops, avec `tasks.api` / `tasks.worker`).

```bash
./scripts/swarm-up.sh     # écrit par le rôle CI & Ops : registre local, build, push, déploiement
docker service ls
docker service update --image localhost:5000/pipeline-api:<nouveau-tag> pipeline_api   # rolling update
docker service rollback pipeline_api                                                    # rollback
```

Prépare une démonstration de **rolling update pendant des dépôts en continu** (`scripts/load.sh` existe pour ça) et d'un **rollback** après une mauvaise image.

## Comment vérifier

```bash
docker compose up -d --build --wait
./scripts/check.sh infra
```

## Définition de « terminé »

- [ ] `./scripts/check.sh infra` : toutes les cases vertes (bucket, queue, DLQ à 3, table, durcissement, volumes, réseaux).
- [ ] L'init est relançable sans erreur.
- [ ] `docker compose up` : tous les services `healthy`.
- [ ] `docker stack deploy` fonctionne avec 2 replicas, secrets et volumes.
- [ ] Rolling update et rollback démontrés.

## Dépendances

- **Aucune au début** : Floci et l'init ne dépendent de personne. Commence par là.
- **API et Worker** : leurs Dockerfiles pour que `docker compose up --build` fonctionne.
- **Qui dépend de toi** : API et Worker (Floci + init pour tester), CI & Ops (`compose.yml` pour l'e2e, `stack.yml` pour `swarm-up.sh`).

## Règles du dépôt (vérifiées automatiquement sur chaque PR)

- Une branche par tâche, **PR depuis le dépôt de l'équipe** (pas de fork), relue par au moins un autre membre.
- Commits : `type(scope): message` avec `type` dans `feat|fix|docs|test|refactor|chore|ci|perf` et `scope` dans `api|worker|infra|ci|ops|docs|team`. Exemple : `feat(infra): create bucket queue and table in init`.
- La description de la PR contient `Closes #<numéro d'issue>`. Crée une issue pour ta tâche avant de coder.
