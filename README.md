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
- Preuves liées au fichier et aux lignes source; corrections copiables quand elles sont déductibles,
  et diagnostics de compilation distingués des erreurs de syntaxe.
- Analyse statique : aucun programme soumis n'est exécuté par l'agent.
- Docker n'est pas nécessaire. Des vérifications de syntaxe supplémentaires utilisent les outils locaux
  disponibles (Node.js, Java, PHP, GCC ou G++); sans eux, l'analyse multilangage reste disponible.

## Installation
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Lancez l'installation et Streamlit avec le même interpréteur `.venv\Scripts\python.exe`.
Pour réparer un environnement existant, réinstallez les dépendances avec
`.\.venv\Scripts\python.exe -m pip install -r requirements.txt`; un `pip` ou `streamlit`
global peut utiliser un autre scikit-learn que celui du modèle.

L'installation utilise le classifieur fourni et ne télécharge aucun dataset. N'exécutez pas
`entrainement/entrainer_modele.py` pour l'instant : sa source de données n'est pas validée comme
vérité terrain de vulnérabilité et le script n'est pas encore reproductible.

## Jeton GitHub (facultatif)
Dans `.streamlit/secrets.toml` :

```toml
GITHUB_TOKEN = "votre-token-github"
```

Les variables d'environnement `GITHUB_TOKEN` ou `GH_TOKEN` sont également prises en charge.
Le jeton est nécessaire pour accéder aux dépôts privés. Ne commitez jamais de jeton.

## Pull Requests
Dans l'application, choisissez **Analyser une Pull Request GitHub** et fournissez son URL ou une référence
`owner/repo#numero`. Les dépôts publics sont accessibles sans jeton; un jeton `GITHUB_TOKEN` ou `GH_TOKEN`
est nécessaire pour les dépôts privés. L'interface affiche les informations de la PR, les diffs et les analyses,
sans publier de commentaire. Pour protéger les ressources locales, l'analyse est limitée à 100 fichiers par PR;
les PR plus volumineuses sont signalées sans télécharger leur contenu.

Le workflow `.github/workflows/review.yml` analyse les PR avec le même pipeline local. Il dispose uniquement
de permissions de lecture et affiche le résultat dans les logs GitHub Actions ; aucun commentaire,
commit ou changement du dépôt n'est publié automatiquement.
