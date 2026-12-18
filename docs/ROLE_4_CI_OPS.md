# Rôle 4 : Ingénieur CI & Ops (la chaîne de livraison et la supervision)

**Ta mission :** que chaque changement soit vérifié automatiquement, que les images soient publiées, et que l'équipe voie ce qui se passe quand la plateforme tourne.

**Tu livres :** `.github/workflows/`, `observability/` (Prometheus, Grafana), `scripts/swarm-up.sh`, `tests/e2e`.
**Tu t'appuies sur :** `docs/CONTRAT.md` (ports, métriques, noms d'images).

Le dépôt contient déjà `ruff.toml` et `.yamllint.yml` : utilise-les pour le lint.

## Partie A : la CI (GitHub Actions)

Un workflow `.github/workflows/ci.yml` déclenché sur les PR et sur `main`, avec ces étapes dans l'ordre : **lint → tests → build → scan Trivy → e2e → push GHCR**.

```yaml
name: CI
on:
  pull_request:
  push:
    branches: [main]

permissions:
  contents: read
  packages: write

jobs:
  lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: pip install ruff yamllint
      - run: ruff check api worker tests
      - run: yamllint compose.yml stack.yml .github

  test:
    needs: lint
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: pip install -r api/requirements.txt -r worker/requirements.txt pytest
      - run: pytest tests

  build-scan:
    needs: test
    runs-on: ubuntu-latest
    strategy:
      matrix:
        service: [api, worker]
    steps:
      - uses: actions/checkout@v4
      - run: docker build -t ${{ matrix.service }}:ci ./${{ matrix.service }}
      - uses: aquasecurity/trivy-action@master
        with:
          image-ref: ${{ matrix.service }}:ci
          severity: CRITICAL,HIGH
          exit-code: "1"
          ignore-unfixed: true

  e2e:
    needs: build-scan
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: docker compose up -d --build --wait
      - run: bash tests/e2e.sh
      - if: failure()
        run: docker compose logs
      - if: always()
        run: docker compose down -v

  push:
    needs: e2e
    if: github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: docker/login-action@v3
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}
      - run: |
          REPO=$(echo "ghcr.io/${{ github.repository }}" | tr '[:upper:]' '[:lower:]')
          for s in api worker; do
            docker build -t $REPO/$s:${{ github.sha }} -t $REPO/$s:latest ./$s
            docker push --all-tags $REPO/$s
          done
```

À vérifier : la version et le fonctionnement de `aquasecurity/trivy-action` (consulte sa page GitHub, les versions évoluent). Les noms de jobs seront aussi ceux des « status checks » que tu rendras obligatoires.

### Le test e2e (`tests/e2e.sh`)

Il prouve que toute la chaîne marche : dépôt, traitement, résultat.

```bash
#!/bin/bash
set -e
echo "contenu de test pour le pipeline" > /tmp/e2e.txt
JOB=$(curl -sf -F file=@/tmp/e2e.txt http://localhost:8000/upload | python3 -c "import sys,json; print(json.load(sys.stdin)['job_id'])")
for i in $(seq 1 30); do
  STATUS=$(curl -sf http://localhost:8000/status/$JOB | python3 -c "import sys,json; print(json.load(sys.stdin)['status'])")
  [ "$STATUS" = "DONE" ] && echo "OK : $JOB" && exit 0
  sleep 2
done
echo "ECHEC : statut final $STATUS" && exit 1
```

Vérifie aussi que le SHA-256 renvoyé correspond à `sha256sum /tmp/e2e.txt`.

### Quand la CI est verte (séquence 2)

Dans la protection de `main` (Settings > Rules > Rulesets), ajoute **Require status checks to pass** avec les jobs `lint`, `test`, `build-scan` et `e2e`.

## Partie B : l'observabilité (`observability/`)

### Prometheus (`observability/prometheus.yml`)

```yaml
global:
  scrape_interval: 10s

scrape_configs:
  - job_name: api
    dns_sd_configs:
      - names: ["tasks.api"]
        type: A
        port: 8000
  - job_name: worker
    dns_sd_configs:
      - names: ["tasks.worker"]
        type: A
        port: 9100
```

`tasks.<service>` renvoie l'adresse de **chaque réplica** sous Swarm. En `docker compose` simple, utilise plutôt `static_configs` avec `api:8000` et `worker:9100`. Prépare les deux variantes.

### Grafana

Mets en place le provisioning dans `observability/grafana/` : une source de données Prometheus (`http://prometheus:9090`) et un tableau de bord chargé automatiquement. Pour le pic de la date limite, affiche au minimum :

- dépôts acceptés par seconde : `rate(api_uploads_total[1m])` ;
- jobs terminés et en échec : `rate(worker_jobs_processed_total[1m])` par `result` ;
- durée de traitement p95 : `histogram_quantile(0.95, rate(worker_job_duration_seconds_bucket[5m]))` ;
- durée des requêtes API p95 ;
- nombre de cibles Prometheus actives (`up`).

### Portainer

Un service dans la stack, port 9000, volume `portainer-data`. Avec la Plateforme, vérifie l'accès au socket Docker et pense à la sécurité (réseau `front` uniquement).

## Partie C : le déploiement (`scripts/swarm-up.sh`)

Script manuel pour l'atelier : lance un registre local, construit, pousse, déploie.

```bash
#!/bin/bash
set -e
TAG=${1:-latest}
docker info --format '{{.Swarm.LocalNodeState}}' | grep -q active || docker swarm init
docker ps --format '{{.Names}}' | grep -q '^registry$' || \
  docker run -d --restart=always -p 5000:5000 --name registry registry:2
for s in api worker; do
  docker build -t localhost:5000/$s:$TAG ./$s
  docker push localhost:5000/$s:$TAG
done
TAG=$TAG docker stack deploy -c stack.yml pipeline
```

À adapter avec la Plateforme : la variable de tag doit être utilisée dans `stack.yml` (`localhost:5000/api:${TAG}`).

## Partie D : tous les 4 ensemble

Tu prépares aussi la séquence 5 : tag `v1.0.0`, release GitHub, images publiées sur GHCR, démo de 3 minutes. Pour l'incident (séquence 4), le tableau de bord Grafana est ton meilleur outil de diagnostic.

## Définition de « terminé »

- [ ] CI verte sur `main` : lint, tests, build, Trivy, e2e, push GHCR.
- [ ] Les status checks sont obligatoires dans la protection de `main`.
- [ ] Prometheus voit l'API et le Worker (2 réplicas chacun) ; Grafana affiche le tableau de bord.
- [ ] Portainer accessible.
- [ ] `swarm-up.sh` déploie la stack de zéro.
- [ ] Release `v1.0.0` avec les images sur GHCR.

## Tu dépends de

- **API et Worker** : leurs Dockerfiles et tests pour build, Trivy et e2e ; leurs `/metrics` pour Prometheus.
- **Plateforme** : `compose.yml` fonctionnel pour l'e2e, `stack.yml` pour `swarm-up.sh`.

## Qui dépend de toi

- **Toute l'équipe** : la CI qui valide chaque PR. **Plateforme** : la config Prometheus pour la stack.

## Pour commencer sans attendre les autres

Fais d'abord le lint (`ruff`, `yamllint`), le squelette du workflow et la config Prometheus/Grafana. Aucun de ces éléments ne demande le code de l'API ou du Worker. Ensuite, aide la Plateforme, qui est la plus chargée.

## Règles d'équipe

Une branche par tâche (`ci/lint`, `ops/grafana`...), une PR relue par au moins un autre membre, jamais de push direct sur `main`.
