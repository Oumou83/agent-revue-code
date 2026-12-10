# CodeLens AI

Application Streamlit de revue de code multilangage pour Python, JavaScript, Java, PHP, C et C++.
Elle combine des règles locales, le classifieur entraîné du projet et une vérification syntaxique
disponible localement. Les constats sont fusionnés dans un rapport détaillé sans API d'IA externe.

## Fonctionnalités
- Collage de code ou importation de fichier avec détection automatique du langage.
- Historique SQLite persistant avec titres descriptifs, dates d'activité et classement par période.
- Modification d'un code déjà envoyé avec conservation des versions.
- Renommage, épinglage et suppression confirmée des conversations.
- Analyse interactive des Pull Requests GitHub : métadonnées, fichiers modifiés, diff et revue des fichiers pris en charge.
- Analyse locale automatique des Pull Requests via GitHub Actions ; le rapport apparaît dans les logs
  et aucun commentaire n'est publié.
- Export PDF des rapports.
- Analyse statique : aucun programme soumis n'est exécuté par l'agent.
- Docker n'est pas nécessaire. Des vérifications de syntaxe supplémentaires utilisent les outils locaux
  disponibles (Node.js, Java, PHP, GCC ou G++); sans eux, l'analyse multilangage reste disponible.

## Installation
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python entrainement/entrainer_modele.py
streamlit run app.py
```

## Jeton GitHub (facultatif)
Dans `.streamlit/secrets.toml` :

```toml
GITHUB_TOKEN = "votre-token-github"
```

Les variables d'environnement `GITHUB_TOKEN` ou `GH_TOKEN` sont également prises en charge.
Le jeton est nécessaire pour accéder aux dépôts privés. Ne commitez jamais de jeton.

## Pull Requests
Dans l'application, choisissez **Analyser une Pull Request GitHub** et fournissez son URL ou une référence
`owner/repo#numero`. Le dépôt doit être accessible au moyen de `GITHUB_TOKEN` ou `GH_TOKEN` ; l'interface
affiche les informations de la PR, les diffs et les analyses, sans publier de commentaire.

Le workflow `.github/workflows/review.yml` analyse les PR avec le même pipeline local. Il dispose uniquement
de permissions de lecture et affiche le résultat dans les logs GitHub Actions ; aucun commentaire,
commit ou changement du dépôt n'est publié automatiquement.
