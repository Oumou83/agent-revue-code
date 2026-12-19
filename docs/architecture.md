# Architecture réelle de CodeLens AI

Ce document décrit l'état actuel du dépôt. Le schéma SVG à jour est disponible dans
[architecture-actuelle.svg](architecture-actuelle.svg).

## Vue globale

```mermaid
flowchart TD
    U[Utilisateur] --> ACC[Accueil]
    ACC -->|Invité| UI[Streamlit app.py]
    ACC -->|Connexion| AUTH0[Auth0 OIDC]
    AUTH0 -->|Claims vérifiés iss + sub| UI
    FH[Fichier importé] --> UI
    PR[Référence ou URL de Pull Request] --> UI

    UI --> P[pipeline.py]
    P --> L[langages.py + decoupage.py]
    P --> R[regles.py]
    P --> D[detecteur.py]
    D --> M[(detecteur_failles.joblib)]
    P --> S[syntaxe.py]
    S --> O[Outils locaux Node, Java, PHP, GCC ou G++]

    R --> F[fusion.py]
    D --> F
    S --> F
    F --> RR[Rapport structuré]

    RR --> TXT[rapport_texte.py]
    RR --> PDF[rapport_pdf.py]
    RR --> UI
    TXT --> MAIN[main.py / GitHub Actions]
    PDF --> UI

    UI --> CS[conversation_storage.py]
    CS -->|Invité : session serveur temporaire| MEM[(Session Streamlit)]
    CS -->|Compte : propriétaire dérivé de iss + sub| SB[API Supabase]
    SB -->|RLS| PG[(public.user_conversations)]
    LEGACY[(SQLite historique.db conservée, non utilisée par l'interface)]
    UI --> GC[github_client.py]
    GC --> GH[API GitHub]
    GC --> RAW[Fichiers bruts raw.githubusercontent.com]
    GR[github_review.py] --> GC
    UI --> GR
    GR --> P

    MAIN --> GC
    MAIN --> P
```

## Flux d'une analyse directe

1. `app.py` reçoit du code collé ou un fichier importé.
2. `pipeline.analyser()` vérifie que le code n'est pas vide et respecte la limite de 5 000 lignes.
3. `langages.py` identifie le langage par extension ou par indices syntaxiques.
4. `decoupage.py` découpe le fichier en blocs adaptés au langage.
5. `regles.py` applique les règles statiques à tout le source.
6. `detecteur.py` charge le modèle scikit-learn et produit une prédiction par bloc.
7. `fusion.dedoublonner()` conserve les règles lorsqu'elles portent sur la même catégorie dans le même bloc.
8. `syntaxe.py` vérifie Python avec `ast`; pour les autres langages, il utilise les outils locaux disponibles.
9. `fusion.construire_rapport()` transforme les constats en problèmes explicites, trie les gravités et construit
   le résumé, les preuves, les corrections et le verdict.
10. `app.py` affiche le résultat, l'enregistre dans l'espace invité temporaire ou dans PostgreSQL sous le
    propriétaire du compte, et propose l'export PDF. `main.py` utilise le format Markdown dans les logs GitHub Actions.

## Flux d'une Pull Request

1. `app.py` transmet une URL ou une référence `owner/repo#numero`.
2. `github_review.py` appelle `github_client.py`.
3. Le client récupère les métadonnées puis les fichiers modifiés.
4. Pour une petite PR, la pagination standard est utilisée.
5. Pour une PR plus importante, `github_review.py` peut récupérer jusqu'à 3 000 fichiers et analyser jusqu'à
   500 fichiers pris en charge.
6. Les dossiers générés, les fichiers supprimés, les fichiers minifiés et les types non pris en charge sont
   indiqués comme non analysés.
7. Chaque fichier candidat est téléchargé depuis `raw.githubusercontent.com`, puis passe par le même pipeline
   `pipeline.analyser()` que l'analyse directe.
8. Les rapports sont regroupés dans la vue globale de la PR et peuvent être exportés dans un PDF consolidé.
   Aucun commentaire ni aucune modification n'est publié sur GitHub.

## Composants principaux

| Composant | Responsabilité |
|---|---|
| `app.py` | Interface Streamlit, modes invité/compte, conversations, uploads, éditions, thème et PDF |
| `authentication.py` | Validation de l'état OIDC, dérivation du propriétaire et nettoyage du périmètre de session |
| `conversation_storage.py` | Historique invité par session, stockage Supabase et transfert invité chiffré |
| `pipeline.py` | Orchestration unique des quatre étapes d'analyse |
| `langages.py` | Langages, extensions, détection automatique |
| `decoupage.py` | Découpe du source en blocs avec positions réelles |
| `regles.py` | Détection statique déterministe et corrections spécifiques |
| `detecteur.py` | Chargement du modèle scikit-learn et prédiction par bloc |
| `syntaxe.py` | Vérification syntaxique sans exécuter le code soumis |
| `fusion.py` | Déduplication, enrichissement, classement, résumé et rapport |
| `historique.py` | Fonctions de titre, regroupement et dates; l'ancienne SQLite n'est plus utilisée par `app.py` |
| `github_client.py` | Appels HTTP GitHub et limites de lecture |
| `github_review.py` | Orchestration des analyses de Pull Requests |
| `rapport_texte.py` | Format Markdown |
| `rapport_pdf.py` | PDF individuel et PDF consolidé de Pull Request |
| `main.py` | Mode GitHub Actions sans publication de commentaire |

## Frontières importantes

- `pipeline.py` est partagé entre `app.py` et `main.py`.
- `fusion.py` ne décide pas des failles seul : il reçoit les constats des règles, du modèle et du vérificateur syntaxique.
- Aucun code soumis n'est exécuté.
- Le dépôt contient un seul modèle scikit-learn sérialisé; il ne s'agit pas d'un appel à une API d'IA externe.
- Le compte utilise les claims OIDC Auth0 vérifiés par Streamlit; l'identifiant de conversation dans l'URL ne sert
  jamais d'identité.
- Toutes les opérations Supabase de conversations filtrent par propriétaire et restent protégées par la RLS de la migration. Les invités n'utilisent que leur
  état serveur Streamlit temporaire, jamais un identifiant de session fourni par le navigateur.
- L'ancienne base SQLite reste intacte, mais l'interface web ne la lit ni ne l'écrit afin d'éviter l'exposition
  de son historique partagé.
- Le filtre par axes masque des constats à l'écran et dans les exports; le résumé et le verdict restent ceux
  de l'analyse complète et l'interface signale explicitement les constats masqués.
- Le stockage du compte exige `[supabase].url` et `[supabase].publishable_key` dans
  `.streamlit/secrets.toml`; Supabase Auth doit aussi être configuré pour vérifier les jetons Auth0.
  La table `public.user_conversations` est créée uniquement par la migration SQL, jamais au démarrage
  de l'application.
- Le transfert des conversations invitées exige `[guest_transfer].fernet_key`, une clé Fernet valide
  configurée localement; elle chiffre les données stockées temporairement dans le coffre de transfert.
