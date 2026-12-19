# CodeLens AI

Application Streamlit de revue de code multilangage pour Python, JavaScript, Java, PHP, C et C++.
Elle combine des règles locales, le classifieur entraîné du projet et une vérification syntaxique
disponible localement. Les constats sont fusionnés dans un rapport détaillé sans API d'IA externe.

## Fonctionnalités
- Collage de code ou importation de fichier avec détection automatique du langage.
- Utilisation sans compte avec historique temporaire isolé à la session invitée.
- Espace personnel Auth0 avec conversations stockées séparément dans PostgreSQL Supabase.
- Modification d'un code déjà envoyé avec conservation des versions.
- Renommage, épinglage et suppression confirmée des conversations.
- Analyse interactive des Pull Requests GitHub : métadonnées, fichiers modifiés, diff et revue des fichiers pris en charge.
- Export PDF consolidé d'une PR : couverture, fichiers, constats et corrections proposées.
- Analyse locale automatique des Pull Requests via GitHub Actions ; le rapport apparaît dans les logs
  et aucun commentaire n'est publié.
- Export PDF des rapports.
- Preuves liées au fichier et aux lignes source; corrections copiables quand elles sont déductibles,
  et diagnostics de compilation distingués des erreurs de syntaxe.
- Analyse statique : aucun programme soumis n'est exécuté par l'agent.
- Des vérifications de syntaxe supplémentaires utilisent les outils disponibles dans l'environnement
  (Node.js, Java, PHP, GCC ou G++); sans eux, les autres contrôles restent disponibles.

## Documentation technique
- [Dossier complet de soutenance : architecture, parcours, moteur, données et schémas](docs/soutenance/README.md)
- [Architecture réelle](docs/architecture.md)
- [Arborescence complète](docs/arborescence.md)
- [Moteur d'analyse](docs/moteur-analyse.md)
- [Support de présentation](docs/presentation.md)
- [Parcours utilisateur](docs/parcours-utilisateur.md)
- [Questions-réponses de soutenance](docs/questions-reponses-soutenance.md)
- [Préparation au déploiement public](docs/deploiement.md)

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

## Authentification Auth0 et stockage
La connexion est facultative : l'accueil propose l'accès invité et le parcours Auth0 de connexion
ou de création de compte. Aucun mot de passe utilisateur n'est stocké par CodeLens AI.

Pour configurer Auth0 :

1. Créez vous-même un compte sur [Auth0](https://auth0.com/) et une application de type
   **Regular Web Application**.
2. Dans les réglages de cette application, ajoutez `http://localhost:8501/oauth2callback` aux
   **Allowed Callback URLs**, et `http://localhost:8501` aux **Allowed Logout URLs** et
   **Allowed Web Origins**.
3. Récupérez le **Domain**, le **Client ID** et le **Client Secret** dans les réglages Auth0.
   L'URL OIDC à configurer est `https://<Domain>/.well-known/openid-configuration`.
4. Dans PowerShell, copiez le modèle avec
   `Copy-Item .streamlit\secrets.toml.example .streamlit\secrets.toml`, puis remplacez les valeurs
   d'exemple par celles de votre application Auth0. Générez `cookie_secret` avec une valeur
   aléatoire forte, par exemple `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
5. Activez le parcours d'inscription dans Auth0 si les nouveaux comptes sont souhaités.
6. Pour activer l'espace personnel, créez un projet Supabase et configurez son URL de projet et sa
   clé publishable dans la section `[supabase]` de `.streamlit/secrets.toml` (voir le modèle).
   Configurez Auth0 comme fournisseur d'identité tiers dans Supabase afin que les jetons Auth0
   transmis par l'application soient vérifiés. La migration
   `supabase/migrations/20261219010000_user_conversations.sql` doit être appliquée au projet
   Supabase avant utilisation; l'application ne crée pas automatiquement la table.
7. Pour transférer l'historique invité au compte, générez une clé Fernet localement avec
   `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode('ascii'))"`
   et inscrivez-la dans `guest_transfer.fernet_key`. Ne partagez pas cette clé. Elle est
   nécessaire au transfert des conversations invitées. Si des conversations invitées existent
   sans cette clé, le transfert et la poursuite vers Auth0 sont refusés pour éviter une perte
   silencieuse; le mode invité reste disponible.
8. Installez les dépendances avec la commande de la section Installation, puis lancez Streamlit.

L'espace invité est gardé en mémoire dans la session serveur et disparaît à sa fin. Le stockage
de compte utilise l'API Supabase avec son URL et sa clé publishable; si cette configuration est
absente ou si Supabase est indisponible, l'application conserve temporairement l'historique de
la session et affiche un avertissement. L'ancienne SQLite locale n'est pas utilisée par l'interface.

Le fichier `.streamlit/secrets.toml` est exclu de Git. Ne partagez jamais son contenu et ne
commitez pas de Client Secret. Pour un futur hébergement, il faudra enregistrer les URL de
callback, de déconnexion et d'origine du domaine public exact; aucun déploiement n'est effectué ici.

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
sans publier de commentaire. Pour protéger les ressources locales, l'interface peut récupérer jusqu'à 3 000
fichiers de PR et analyser jusqu'à 500 fichiers pris en charge; les autres fichiers sont indiqués comme non
analysés ou hors limite.

Le workflow `.github/workflows/review.yml` analyse les PR avec le même pipeline local. Il dispose uniquement
de permissions de lecture et affiche le résultat dans les logs GitHub Actions ; aucun commentaire,
commit ou changement du dépôt n'est publié automatiquement.
