# 📝 Rendu de l'équipe

> Chaque section est rédigée par le(s) titulaire(s) du rôle, **dans une PR relue par un autre
> membre**. Réponses courtes et précises : 3 à 6 lignes, avec une commande ou un extrait de
> code quand c'est utile. Le post-mortem est rédigé ensemble.

**Équipe** : … · **Dépôt** : … · **Release** : `v1.0.0`

---

## 1. Rôle API — @…

**Q1.** Pourquoi `POST /upload` renvoie-t-il `202 Accepted` et pas `200 OK` ? Que doit faire le client ensuite ?

> …

**Q2.** Dans quel ordre l'API écrit-elle dans S3, DynamoDB et SQS ? Que se passerait-il si on envoyait le message SQS **avant** d'écrire `PENDING` ?

> …

**Q3.** Comment l'API obtient-elle ses identifiants AWS en compose, puis en Swarm ? Pourquoi garder un « repli » sur les variables d'environnement ?

> …

**Q4.** Comparez `docker history` de votre image avant / après le multi-stage. Qu'est-ce qui a disparu de l'image finale, et pourquoi la taille ne baisse-t-elle pas autant qu'espéré ?

> …

## 2. Rôle Worker — @…

**Q1.** Que se passe-t-il si le worker plante **entre** `receive_message` et `delete_message` ? Le fichier est-il perdu ? Peut-il être traité deux fois ?

> …

**Q2.** Quelle différence faites-vous entre une erreur « définitive » (→ `FAILED`) et une erreur « passagère » (→ retry puis DLQ) ? Donnez un exemple de chaque.

> …

**Q3.** Pourquoi un long polling (`WaitTimeSeconds=10`) plutôt qu'une boucle `receive_message` + `sleep(1)` ?

> …

**Q4.** Avec 2 replicas du worker en Swarm, comment SQS évite-t-il qu'un même message soit traité par les deux en même temps ? Montrez-le avec une requête PromQL.

> …

## 3. Rôle Plateforme — @glic0z

**Q1.** Pourquoi le worker n'est-il **pas** sur le réseau `front` ? Quel risque concret cela évite-t-il ?

> Le worker n'a besoin de parler qu'à Floci : il n'a rien à exposer. `front` est le réseau partagé avec ce qui est atteignable par les utilisateurs (API, Grafana, Prometheus). Si l'un de ces services est compromis (faille Grafana, mot de passe `admin` par défaut…), il ne peut ni joindre `worker:9100` (métriques sans authentification), ni atteindre Floci, qui contient les fichiers et les identifiants AWS : c'est du cloisonnement (moindre privilège réseau), qui limite le déplacement latéral. Vérifié :
> ```text
> $ docker run --rm --network pipeline_front curlimages/curl -m 3 http://worker:9100/metrics   # exit 6 : nom non résolu
> $ docker run --rm --network pipeline_back  curlimages/curl -m 3 http://worker:9100/metrics   # 200
> ```

**Q2.** Named volume ou bind mount : lequel avez-vous utilisé pour quoi, et pourquoi ?

> **Named volumes** pour les données produites par les conteneurs : `floci-data` (S3/SQS/DynamoDB, `FLOCI_STORAGE_MODE=persistent`), `prometheus-data`, `grafana-data`. Docker les gère (droits, emplacement), ils survivent à `docker compose down` et ne dépendent d'aucun chemin de l'hôte. **Bind mounts `:ro`** pour la configuration versionnée dans Git (`infra/init`, `observability/…`) : on la modifie dans le dépôt et le conteneur la voit aussitôt, sans pouvoir l'écrire. En Swarm, ces bind mounts deviennent des `configs`, car le chemin de l'hôte n'existe pas forcément sur le nœud qui exécute la tâche. Constaté : un job uploadé est toujours `DONE` après `down` puis `up` ; Grafana redémarre en 11 s au lieu de 203 s (migrations conservées dans `grafana-data`).

**Q3.** Pourquoi `docker stack deploy` a-t-il besoin d'une registry, alors que `docker compose` non ?

> `docker compose` construit l'image (`build:`) sur le daemon qui va aussi lancer le conteneur : l'image est déjà là. `docker stack deploy` ignore `build:` : le manager planifie des tâches sur **n'importe quel nœud** du Swarm, et chaque nœud doit pouvoir **tirer** l'image par son nom (résolu en digest au déploiement). Il faut donc une registry accessible par tous les nœuds : en local, `registry:3` sur `localhost:5000`, alimentée par `docker compose build && docker compose push` (fait par `scripts/swarm-up.sh`). Sinon : `No such image: localhost:5000/...`.

**Q4.** Les Docker secrets n'existent qu'en mode Swarm. Où se trouve le secret dans le conteneur, et en quoi est-ce mieux qu'une variable d'environnement ?

> Dans un fichier `/run/secrets/<nom>`, monté en **tmpfs** (mémoire, jamais écrit sur le disque du conteneur), en lecture seule, et seulement dans les services qui le déclarent (`api`, `worker`, `init`). Le code le lit à chaque création de client boto3 (`read_secret()` dans `aws()`), avec un repli sur la variable d'environnement en compose. Une variable d'environnement, elle, est visible dans `docker inspect`, dans `/proc/<pid>/environ`, transmise aux processus enfants et souvent recopiée dans les logs ou les rapports d'erreur. Le secret Swarm est chiffré dans le journal Raft et envoyé uniquement aux nœuds qui en ont besoin. Vérifié dans un conteneur de la stack :
> ```text
> $ docker exec <api> ls -l /run/secrets
> -r--r--r-- 1 root root 4 aws_access_key_id
> -r--r--r-- 1 root root 4 aws_secret_access_key
> $ docker exec <api> sh -c 'env | grep -c AWS_SECRET'
> 0
> ```

## 4. Rôle CI & Ops — @…

**Q1.** Pourquoi scanner l'image **avant** de la pousser sur GHCR, et pas après ?

> …

**Q2.** Pourquoi la protection de `main` exige-t-elle le job `ci-ok` plutôt que directement `e2e` ? (Indice : que vaut un job *sauté* pour GitHub ?)

> …

**Q3.** Pourquoi Prometheus utilise-t-il `tasks.api` en Swarm et pas `api` ?

> …

**Q4.** Collez une capture (ou la requête PromQL) du panel Grafana le plus utile pendant `./scripts/load.sh`, et expliquez ce qu'il montre.

> …

## 5. Questions d'équipe

**E1.** Décrivez le rolling update de l'API (version affichée par `/healthz` avant/après) et le rollback sur l'image cassée : commandes, durée, y a-t-il eu une coupure ?

> …

**E2.** Quelle modification du contrat (`docs/CONTRAT.md`) avez-vous dû négocier entre rôles ? Lien vers l'issue ou la PR.

> …

**E3.** Quelle review vous a fait trouver un vrai problème ? Lien vers le commentaire.

> …

**E4.** Si vous deviez passer de 1 à 3 nœuds Swarm, que faudrait-il changer (registry, volumes, Floci…) ?

> …

## 6. Post-mortem d'incident (séquence 4)

| | |
|---|---|
| Issue | #… |
| PR de correction | #… |
| Détecté à / résolu à | … / … |

**Résumé** (2 lignes, compréhensible par un non-technicien) :

> …

**Chronologie** :

| Heure | Événement |
|---|---|
| | |

**Cause racine** (les « 5 pourquoi ») :

> …

**Ce qui a bien marché / ce qui a mal marché** :

> …

**Actions pour que ça ne se reproduise pas** (avec un responsable chacune) :

- [ ] …
