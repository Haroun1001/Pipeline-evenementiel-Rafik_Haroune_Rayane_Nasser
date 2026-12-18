# Rôle 4 : Ingénieur CI & Ops (la chaîne de livraison et la supervision)

**Mission :** que chaque changement soit vérifié automatiquement, que les images soient publiées, et que l'équipe voie ce qui se passe quand la plateforme tourne.

**Tu travailles dans :** `.github/workflows/`, `observability/`, `scripts/swarm-up.sh`, `scripts/swarm-down.sh` (propriété du rôle CI & Ops dans `CODEOWNERS`).
**Référence :** `docs/CONTRAT.md`.

Le dépôt contient déjà : `ci.yml` avec les jobs `changes`, `lint`, `unit-tests` et `ci-ok`, des workflows d'hygiène des PR, `tests/e2e.sh`, un dashboard Grafana, deux fichiers Prometheus et `scripts/swarm-up.sh`. **Tu complètes les `TODO(ops)`, tu ne réécris pas ces fichiers.**

## Partie A : compléter `.github/workflows/ci.yml`

Le commentaire `TODO(ops)` dans le fichier décrit chaque job. Ajoute-les **un par un** (une PR par job, vérifie le vert dans l'onglet Actions) :

1. **`build`** : matrice `[api, worker]`, `docker/build-push-action` avec cache GHA, export de l'image en tarball (`outputs: type=docker,dest=...`) puis `upload-artifact`.
2. **`scan`** : Trivy sur chaque tarball (`aquasecurity/trivy-action`, **version épinglée**), rapport SARIF publié dans l'onglet Security, puis un scan **bloquant** (`severity: CRITICAL`, `ignore-unfixed: true`, `exit-code: 1`).
3. **`e2e`** : `docker compose up -d --build --wait`, `tests/e2e.sh`, `docker compose logs` si échec, `docker compose down -v`.
4. **`push`** : uniquement sur `main` et les tags `v*`, après `e2e`. Image `ghcr.io/<owner>/<repo>/api` et `/worker`, tags `sha-<court>` et `latest` (semver sur tag `v*`) via `docker/metadata-action`. Le job a besoin de `permissions: packages: write`.

**Important :** ajoute chaque nouveau job dans les `needs` du job `ci-ok`. C'est `ci-ok` (et lui seul) que tu rendras obligatoire dans la protection de `main`.

Le script `./scripts/check.sh ops` vérifie que `ci.yml` contient les jobs `lint, unit-tests, build, scan, e2e, push`, que Trivy est bloquant, que l'e2e utilise `docker compose` et `tests/e2e.sh`, et que le push GHCR se fait depuis `main`. **Les lignes en commentaire ne comptent pas** : retire les `TODO` au moment d'écrire les vrais jobs.

Pense à faire valider tes workflows avec `actionlint` (le script de vérification le fait).

## Partie B : Prometheus

Fichiers : `observability/prometheus/prometheus.yml` (compose) et `prometheus.swarm.yml` (Swarm). Ajoute dans chacun deux jobs :

```yaml
  - job_name: api
    metrics_path: /metrics
    dns_sd_configs:
      - names: ["tasks.api"]   # en compose : "api" ; type A découvre aussi les replicas
        type: A
        port: 8000
  - job_name: worker
    dns_sd_configs:
      - names: ["tasks.worker"]  # en compose : "worker"
        type: A
        port: 9100
```

En compose le nom DNS est celui du service (`api`, `worker`) ; en Swarm, `tasks.api` et `tasks.worker` renvoient tous les replicas.

## Partie C : Grafana

Le dashboard `observability/grafana/dashboards/pipeline.json` existe déjà, avec un seul panneau. **Il faut au moins 4 panneaux.** Utilise les noms de métriques du contrat :

- dépôts par seconde : `sum(rate(uploads_total[1m]))` (déjà présent) ;
- jobs traités et en échec : `sum(rate(jobs_processed_total[1m]))`, `sum(rate(jobs_failed_total[1m]))` ;
- durée de traitement p95 : `histogram_quantile(0.95, sum(rate(job_processing_seconds_bucket[5m])) by (le))` ;
- requêtes API par code : `sum(rate(http_requests_total[1m])) by (code)` ;
- cibles actives : `up`.

**Les titres des panneaux et du dashboard sans accents** (contrainte du proxy Codespaces) : vérifie avec `python3 scripts/grafana-titles.py`.

La source de données (uid `prometheus`) est déjà provisionnée.

## Partie D : scripts de déploiement

`scripts/swarm-up.sh` existe déjà : lis-le et complète-le avec la Plateforme (registre local, build, push, `docker stack deploy`). Portainer est dans le `stack.yml` de la Plateforme.

## Comment vérifier

```bash
docker compose up -d --build --wait
./scripts/check.sh ops
```

## Définition de « terminé »

- [ ] CI verte sur `main` : lint, unit-tests, build, scan, e2e, push GHCR.
- [ ] `ci-ok` est obligatoire dans la protection de `main` (Settings > Rules > Rulesets > Require status checks).
- [ ] Prometheus voit l'API et le Worker (cibles UP) ; Grafana affiche un dashboard avec au moins 4 panneaux.
- [ ] `./scripts/check.sh ops` : toutes les cases vertes.
- [ ] `swarm-up.sh` déploie la stack de zéro.

## Dépendances

- **Tu peux commencer tout de suite** : Prometheus et Grafana (configuration seule), et les jobs `build` et `scan` dès que les Dockerfiles existent.
- **Il te faut l'API et le Worker** (code et métriques) pour que l'e2e et Grafana soient utiles.
- **Il te faut le `compose.yml` de la Plateforme** (Floci + init) pour que l'e2e passe.
- Toute l'équipe dépend de ta CI. Quand tu as terminé, **aide la Plateforme** (le rôle le plus chargé).

## Règles du dépôt (vérifiées automatiquement sur chaque PR)

- Une branche par tâche, **PR depuis le dépôt de l'équipe** (pas de fork), relue par au moins un autre membre.
- Commits : `type(scope): message` avec `type` dans `feat|fix|docs|test|refactor|chore|ci|perf` et `scope` dans `api|worker|infra|ci|ops|docs|team`. Exemples : `ci(ci): add build and scan jobs`, `feat(ops): add prometheus targets`.
- La description de la PR contient `Closes #<numéro d'issue>`. Crée une issue pour ta tâche avant de coder.
