# Rôle 1 : Développeur API (le guichet de dépôt)

**Mission :** recevoir le fichier de l'étudiant, répondre tout de suite avec un `job_id`, et laisser le travail lourd au Worker.

**Tu travailles dans :** `api/` (propriété du rôle API dans `CODEOWNERS`) et `api/tests/`.
**Référence :** `docs/CONTRAT.md`. Ne change rien aux noms ou formats sans PR.

Le dépôt contient déjà un squelette : `api/app.py` (config, secrets, client boto3 `aws()`, `to_json()`), un Dockerfile et un test. **Tu ne repars pas de zéro : tu remplis les `TODO(api)`.**

## Étapes

1. **Lis `api/app.py` en entier** et repère les `TODO(api)` (`grep -n "TODO(api)" api/app.py`).
2. **Métriques** (contrat) : `uploads_total` (Counter), `http_requests_total` avec labels `route` et `code` (Counter), `upload_bytes` (Histogram, buckets de 100 octets à 10 Mo). Compte chaque requête dans un hook `@app.after_request` (`route = request.url_rule.rule`, ou `"unknown"`).
3. **`GET /healthz`** : `head_bucket` sur le bucket. Succès : `200 {"status": "ok", "version": APP_VERSION}`. Échec : `503 {"status": "error"}`.
4. **`POST /upload`**, dans cet ordre :
   1. `put_object` du fichier dans S3, clé `<job_id>/<filename>` ;
   2. `put_item` dans DynamoDB : `job_id`, `status: "PENDING"`, `filename`, `submitted_at` ;
   3. `send_message` dans SQS avec le message JSON du contrat ;
   4. incrémenter `uploads_total`, observer la taille dans `upload_bytes` ;
   5. répondre `202 {"job_id": ...}`.
   Fichier absent ou vide : `400`. Trop gros : `413` (déjà limité à 10 Mo par `MAX_CONTENT_LENGTH`).
5. **`GET /status/<job_id>`** : `get_item`, puis `to_json()` (existant) pour convertir les `Decimal`. Inconnu : `404`.
6. **Dockerfile** : transformer en **build multi-stage**, non-root, petite image (le `TODO(api)` du Dockerfile détaille). Le conteneur doit tourner en lecture seule : n'écris nulle part sauf `/tmp`.
7. **Tests** (`api/tests/test_app.py`) : ajoute des tests avec des mocks pour `/upload` (202, 400), `/status` (200, 404), `/healthz`.

## Comment vérifier

```bash
ruff check api && pytest -q api/tests        # en local
docker compose up -d --build                 # la stack complète (il faut Floci et l'init de la Plateforme)
./scripts/check.sh api                       # auto-évaluation du rôle
```

## Définition de « terminé »

- [ ] `./scripts/check.sh api` : toutes les cases vertes.
- [ ] `curl -F file=@tests/fixtures/sample.txt http://localhost:8000/upload` renvoie `202`.
- [ ] Image multi-stage, non-root, en lecture seule.
- [ ] `ruff` et `pytest` passent.

## Dépendances

- **Tu as besoin de la Plateforme** (Floci + init : bucket, queue, table) pour tester pour de vrai. Avant ça, avance avec des mocks.
- **Le Worker** n'attend de toi que le format du message SQS (contrat).
- **CI & Ops** utilisera ton Dockerfile et tes tests, et ton `/metrics` pour Grafana.

## Règles du dépôt (vérifiées automatiquement sur chaque PR)

- Une branche par tâche, **PR depuis le dépôt de l'équipe** (pas de fork), relue par au moins un autre membre.
- Commits : `type(scope): message` avec `type` dans `feat|fix|docs|test|refactor|chore|ci|perf` et `scope` dans `api|worker|infra|ci|ops|docs|team`. Exemple : `feat(api): add upload route`.
- La description de la PR contient `Closes #<numéro d'issue>`. Crée une issue pour ta tâche avant de coder.
