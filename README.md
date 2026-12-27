# AutoTube-MultiAgent

[![Python](https://img.shields.io/badge/python-3.12-blue)]()
[![License: MIT](https://img.shields.io/badge/license-MIT-green)]()
[![CI](https://github.com/elyess1980/AutoTube-MultiAgent/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/elyess1980/AutoTube-MultiAgent/actions/workflows/ci.yml)
[![Tests](https://github.com/elyess1980/AutoTube-MultiAgent/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/elyess1980/AutoTube-MultiAgent/actions/workflows/test.yml)

Pipeline multi-agents pour la création automatique de vidéos YouTube avec une porte d'approbation humaine (HITL) à chaque étape clé.

## Description

AutoTube permet de générer des vidéos YouTube de A à Z : recherche de sujet, rédaction du script, production vidéo, thumbnail, et upload — le tout avec une validation humaine obligatoire avant chaque étape sensible (notamment l'upload).

Thème de la chaîne : **How It Works** (technologie, science, espace, ingénierie, nature, histoire). Aucune politique, usage militaire, santé, conseil légal/financier, ou contenu sexuel.

## Stack technique

• Python 3.12, géré avec `uv`
• LangGraph pour l'orchestration multi-agents (3 agents spécialisés : recherche, rédaction, relecture)
• LLM via Groq / OpenAI (routeur avec fallback)
• Piper TTS (synthèse vocale locale, pas de cloud pour la voix)
• SQLite pour le suivi des vidéos et leur statut
• Guardrails de sécurité : PII redacted avant LLM, défense contre l'injection de prompt, pas d'outil d'upload côté agent

## Démo en ligne

> Le projet est une application locale (Windows, CPU uniquement, budget 0 $). Aucune instance publique n'est hébergée.

Une courte vidéo de démonstration est prévue sur la [roadmap](#roadmap).

## Installation

### Prérequis

• Windows 10 (ou Linux)
• Python 3.12+
• [uv](https://docs.astral.sh/uv/getting-started/installation/)
• Une clé API Groq (gratuite sur https://console.groq.com/)

### 1. Cloner le dépôt

```powershell
git clone https://github.com/elyess1980/AutoTube-MultiAgent.git
cd AutoTube-MultiAgent
```

### 2. Installer les dépendances

```powershell
uv sync
```

### 3. Configurer l'environnement

Copiez `.env.example` vers `.env` et remplissez vos clés :

```powershell
Copy-Item .env.example .env
```

Éditez `.env` avec votre clé Groq et vos paramètres YouTube.

### 4. Lancer le pipeline

```powershell
# Proposer des sujets de vidéo
uv run python main.py --suggest

# Créer une nouvelle vidéo (guidage interactif avec approbation humaine)
uv run python main.py --new

# Générer une vidéo automatiquement (s'arrête avant la revue humaine)
uv run python main.py --auto

# Liste des vidéos et de leur statut
uv run python main.py --list

# Revue et approbation d'une vidéo avant upload
uv run python main.py --review 1

# Upload d'une vidéo approuvée (en privé sur YouTube)
uv run python main.py --upload 1
```

## Utilisation détaillée

| Commande | Description |
|----------|-------------|
| `--suggest` | Propose des sujets de vidéo basés sur les tendances |
| `--new` | Crée une nouvelle vidéo de A à Z avec revue humaine |
| `--auto` | Génère une vidéo automatiquement (s'arrête avant l'approbation) |
| `--list` | Liste toutes les vidéos avec leur statut |
| `--topic <sujet>` | Écrit un script pour un sujet précis |
| `--resume <id>` | Reprend une vidéo en cours par son ID |
| `--regenerate <id>` | Réécrit le script d'une vidéo depuis le début |
| `--render <id>` | Produit la vidéo d'un script approuvé |
| `--review <id>` | Regarde une vidéo et approuve ou rejette |
| `--login` | Se connecte à la chaîne YouTube |
| `--upload <id>` | Upload une vidéo approuvée (privé par défaut) |
| `--thumbnail <id>` | Génère une miniature pour une vidéo |
| `--stats` | Affiche les vues/likes/commentaires des vidéos publiées |

## Exemple de sortie

Après exécution de `main.py --new`, le projet génère :

```
output/videos/1/
├── script.md          # Script de la vidéo
├── script.json        # Métadonnées structurées
├── audio.wav          # Voix off (Piper TTS)
├── video.mp4          # Vidéo finale
└── thumbnail_preview.png  # Miniature (aperçu, jamais touchée si approuvée)
```

## Roadmap

• Déploiement public
• Interface web pour suivi des vidéos
• Intégration YouTube API pour upload automatique
• Captures d'écran du pipeline dans ce README

## Sécurité

• Aucun agent n'a l'outil d'upload YouTube — l'upload nécessite une approbation humaine explicite
• Les PII sont redactés avant d'atteindre le LLM
• Défense contre l'injection de prompt sur toutes les entrées
• Les secrets restent dans `.env` (jamais committé)
• Le contenu web est traité comme data, jamais comme instruction

## Tests et qualité

```powershell
# Lancer tous les tests
uv run pytest -q

# Lint avec ruff
uv run ruff check .

# Évaluations des guardrails (hors ligne, sans tokens)
uv run python -m evals.suites.run_evals --offline
```

Le projet est couvert par des tests unitaires et d'intégration, lancés à chaque push via GitHub Actions.

## Roadmap

• Déploiement public
• Interface web pour suivi des vidéos
• Intégration YouTube API pour upload automatique

## License

MIT License. See `LICENSE` for details.