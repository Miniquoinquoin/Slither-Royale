# Slither-Royale

Battle royale de serpents, jouable dans le navigateur. 16 serpents sur une carte circulaire qui rétrécit : toucher un autre serpent élimine, le dernier en vie gagne.
Les places libres sont tenues par des bots, pour qu'une partie compte toujours 16 serpents.
Projet Django + Channels (WebSocket), moteur de jeu en Python/NumPy, rendu PixiJS.

Jouer en ligne : <https://slither-royal.h.minet.net/home/>

## Lancer

Prérequis : [Docker](https://docs.docker.com/get-docker/) avec Docker Compose.

```sh
git clone https://github.com/Miniquoinquoin/Slither-Royale.git
cd Slither-Royale
./run.sh
```

Ouvrir <http://localhost:8080>. Compte administrateur : `admin` / `projetinfo1A`.

Aucun `.env` n'est nécessaire : les valeurs par défaut sont dans `docker-compose.yml`. Si un `.env` existe à la racine, Docker Compose le lit aussi.

## Arrêter, réinitialiser

```sh
docker compose down
docker compose down -v
```

`down -v` règle aussi les erreurs de connexion à la base (`password authentication failed for user "slither"`, `role "slither" does not exist`) : le volume PostgreSQL a été créé avec d'autres identifiants, il est recréé au prochain lancement.

## Tester

```sh
pip install -e ".[dev]"
ruff check .
pytest
```

Les tests portent sur le moteur (`core/`) : pas besoin de base de données. La CI GitHub lance les mêmes commandes sur chaque pull request.

## Lancer sans Docker

Prérequis : Python 3.12, Node 22, PostgreSQL.

```sh
psql -U postgres -c "CREATE USER slither PASSWORD 'slither_dev';"
psql -U postgres -c "CREATE DATABASE slither OWNER slither;"

cp .env.example .env
pip install -e ".[dev]"

cd client/slither-client && npm ci && npm run build && cd ../..

python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

## Architecture

```mermaid
flowchart LR
    browser["Navigateur<br/>client PixiJS"]
    caddy["caddy<br/>statiques, médias"]
    web["web : Daphne<br/>Django + Channels"]
    core["core/<br/>moteur NumPy"]
    db[("db : PostgreSQL")]

    browser -->|"HTTP + WebSocket :8080"| caddy
    caddy -->|"reverse_proxy :8000"| web
    web -->|"step(actions)"| core
    web --> db
```

Au lancement, le conteneur `web` applique les migrations, lance `collectstatic` et crée le compte `admin` ([`docker/entrypoint.sh`](docker/entrypoint.sh)).

| Dossier | Rôle |
| --- | --- |
| `core/` | Moteur de jeu : déplacement, collisions, zone, fin de partie. NumPy uniquement, ignore Django et le réseau. |
| `game/` | App Django : lobby, page de jeu, boucle de partie (`match.py`), WebSocket `/ws/game/` et `/ws/lobby/` |
| `accounts/` | App Django : inscription, connexion |
| `server/` | Projet Django : réglages, URLs, ASGI |
| `templates/` | Gabarits communs : base, accueil, 404, 500 |
| `client/slither-client/` | Rendu de la partie en PixiJS (TypeScript, Vite) |
| `docker/` | Caddyfile et script d'entrée du conteneur |
| `tests/` | Tests pytest du moteur |

## Graphe des modèles

Exigé par le cahier des charges. Pas encore généré : `django-extensions` et Graphviz ne sont pas installés. Pour le produire :

```sh
pip install django-extensions pydot   # plus Graphviz sur la machine
# ajouter "django_extensions" à INSTALLED_APPS dans server/settings.py
python manage.py graph_models -a -g -o models.png
```

## Cahier des charges

Choix techniques, fonctionnalités et planning : [`CAHIER_DES_CHARGES.md`](CAHIER_DES_CHARGES.md).
