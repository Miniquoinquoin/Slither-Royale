# `rl/` — IA entraînée par renforcement (Lot 2)

Les places libres d'une partie sont occupées par des serpents pilotés par une
politique entraînée avec PPO (Stable-Baselines3), d'abord contre les bots scriptés,
puis en self-play. Le serveur exécute la politique en NumPy pur : ni PyTorch ni
Stable-Baselines3 dans l'image Docker.

```mermaid
flowchart LR
    core["core.Game<br/>tick(actions)"] --> obs["observation.py<br/>encode() → [16, 62]"]
    obs --> bots["bots.py<br/>ScriptedBot"]
    obs --> env["env.py<br/>SlitherEnv (Gymnasium)"]
    env --> train["train.py<br/>PPO + self-play"]
    train --> export["export.py<br/>.zip → .npz"]
    export --> policy["policy.py<br/>NumpyPolicy"]
    policy --> match["game/match.py<br/>slots libres"]
    bots --> match
```

## Fichiers

| Fichier | Rôle | Dépendances |
| --- | --- | --- |
| `observation.py` | Encodage des observations, décodage des actions | NumPy |
| `bots.py` | Bots scriptés : éviter les obstacles, rester dans la zone | NumPy |
| `policy.py` | Inférence NumPy de la politique, choix du bot pour le serveur | NumPy |
| `evaluate.py` | Parties complètes contre les bots scriptés : taux de victoire, rang | NumPy |
| `env.py` | Environnement Gymnasium, récompenses, pool d'adversaires | Gymnasium |
| `train.py` | Entraînement PPO, self-play, évaluation, checkpoints | SB3, PyTorch |
| `export.py` | Export des poids de l'acteur en `.npz` | SB3, PyTorch |
| `models/policy.npz` | Politique utilisée par le jeu | - |

Seuls les trois premiers fichiers (+ `models/`) servent au serveur.

## Modélisation

**Action** — `Discrete(3)` : tourner à droite, tout droit, tourner à gauche
(`±max_turn_rate`), comme prévu par le cahier des charges.

**Observation** — 62 flottants, égocentriques (repère du serpent : x devant,
y à gauche), donc indépendants de la position et du cap absolus :

- 16 rayons « corps » : proximité du corps ennemi le plus proche dans chaque
  direction (portée 24 unités), avec la même distance de contact que le moteur ;
- 16 rayons « mur » : proximité du bord de la zone ;
- les 4 têtes ennemies les plus proches : position, cap relatif, distance ;
- zone : distance au bord, direction du centre, rayon, rétrécissement en cours,
  part de serpents vivants.

**Récompense** (`env.Rewards`) :

| Événement | Récompense |
| --- | --- |
| Chaque tick survécu | +0.002 |
| Un ennemi meurt pendant qu'on est en vie | +0.1 |
| On tue un ennemi (sa tête touche notre corps) | +1 |
| On meurt | -1 |
| Dernier survivant | +3 |

**Self-play** — l'agent contrôle un serpent tiré au hasard, les 15 autres sont
des adversaires. Pendant les `--selfplay-start` premiers steps, ce sont tous des
bots scriptés. Ensuite, chaque adversaire a une probabilité `--selfplay-prob`
d'être une ancienne version de la politique (snapshot sauvé toutes les
`--snapshot-every` steps) : la dernière une fois sur deux, une plus ancienne sinon,
pour ne pas oublier comment battre les anciennes stratégies.

## Installer

```bash
pip install -e ".[rl]"
# PyTorch CPU suffit (le réseau est petit, c'est la simulation qui coûte) :
pip install torch --index-url https://download.pytorch.org/whl/cpu
```

## Entraîner

```bash
python -m rl.train --timesteps 10_000_000            # nom de run auto
python -m rl.train --run-name v2 --n-envs 8 --n-epochs 10 --timesteps 20_000_000
python -m rl.train --run-name v2b --resume rl/runs/v2/final.zip --timesteps 5_000_000
tensorboard --logdir rl/runs
```

Vocabulaire PPO : chaque *update* collecte `n_envs × n_steps` transitions
(12 × 1024 ≈ 12k par défaut), puis fait `--n-epochs` passes (*epochs*) dessus en
minibatchs de `--batch-size`. `--timesteps` est le nombre total de transitions.
`python -m rl.train --help` liste tous les hyperparamètres.

Courbes utiles dans TensorBoard :

- `eval/win_rate`, `eval/mean_rank` : 1 politique contre 15 bots scriptés
  (niveau d'un bot scripté : 6.25 % de victoires, rang moyen 8.5) ;
- `episode/*` : statistiques des parties d'entraînement (les adversaires
  deviennent plus forts en self-play, donc ces chiffres peuvent baisser) ;
- `rollout/ep_rew_mean`, `train/entropy_loss`, `train/approx_kl`.

Sur Google Colab : `rl/train_colab.ipynb`.

## Évaluer

```bash
python -m rl.evaluate                                     # bots scriptés seuls
python -m rl.evaluate --policy rl/runs/v1/best.npz --games 100
python -m rl.evaluate --policy rl/models/policy.npz --n-policy 8   # 8 IA vs 8 bots
```

## Mettre la politique dans le jeu

```bash
cp rl/runs/<run>/best.npz rl/models/policy.npz
```

`game/match.py` charge `rl/models/policy.npz` au début de chaque partie et pilote
tous les serpents sans joueur humain. Pendant les 15 premiers ticks
(`policy.OPENING_TICKS`), les bots jouent l'ouverture scriptée (s'écarter vers un
côté tiré au hasard) : les serpents naissent face au centre, et une même politique
déterministe pour tous provoquait parfois un carambolage au centre dès le début.

Variables d'environnement :

- `BOT_MODE=scripted` : forcer les bots scriptés ;
- `BOT_POLICY=/chemin/vers/poids.npz` : utiliser d'autres poids.

Sans fichier de poids, le serveur se rabat sur les bots scriptés.

## Modèle livré

`models/policy.npz` : snapshot à 2M steps du run `v1` (PPO, 12 envs, 2M steps
contre les bots scriptés puis début du self-play), entraîné avec l'ancienne
physique (carte de rayon 60, virage max 0.12 rad/tick). Avec la physique actuelle
(rayon 80, virage 0.2), contre 15 bots scriptés : 17 % de victoires et rang
moyen 4.8, contre 6.25 % et 8.5 pour un bot scripté.

Un réentraînement sur la physique actuelle devrait l'améliorer :

```bash
python -m rl.train --run-name v2 --timesteps 4_000_000 --selfplay-start 0 \
    --resume rl/runs/v1/checkpoints/ppo_1999992_steps.zip
```
