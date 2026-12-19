# Arborescence utile de CodeLens AI

Les environnements `.venv`, `.venv-1`, les dossiers `__pycache__`, `.pytest_cache` et les résultats temporaires
sont volontairement exclus.

```text
agent-revue-code/
├── app.py
├── main.py
├── README.md
├── requirements.txt
├── .gitignore
├── .github/
│   └── workflows/
│       └── review.yml
├── .streamlit/
│   ├── config.toml
│   └── secrets.toml.example
├── agent/
│   ├── __init__.py
│   ├── authentication.py
│   ├── categories.py
│   ├── contrats.py
│   ├── conversation_storage.py
│   ├── decoupage.py
│   ├── detecteur.py
│   ├── fusion.py
│   ├── github_client.py
│   ├── github_review.py
│   ├── historique.py
│   ├── langages.py
│   ├── pipeline.py
│   ├── rapport_pdf.py
│   ├── rapport_texte.py
│   ├── regles.py
│   └── syntaxe.py
├── donnees/
│   └── historique.db
├── docs/
│   ├── architecture-actuelle.svg
│   ├── architecture.md
│   ├── arborescence.md
│   ├── deploiement.md
│   ├── moteur-analyse.md
│   ├── parcours-utilisateur.md
│   ├── presentation.md
│   └── questions-reponses-soutenance.md
├── entrainement/
│   ├── entrainer_modele.py
│   ├── requirements-entrainement.txt
│   └── donnees_supplementaires/
│       └── exemples_equipe.jsonl
├── exemples/
│   ├── c/
│   ├── cpp/
│   ├── java/
│   ├── javascript/
│   ├── php/
│   └── python/
├── modele/
│   ├── detecteur_failles.joblib
│   ├── LISEZMOI.txt
│   └── resultats_entrainement.txt
├── supabase/
│   ├── migrations/
│   │   └── 20261219010000_user_conversations.sql
│   └── tests/
│       └── user_conversations_rls.test.sql
└── tests/
    ├── test_app_auth_flow.py
    ├── test_authentication.py
    ├── test_conversation_storage.py
    ├── test_improvements.py
    └── test_supabase_storage.py
```

## Rôle des fichiers Python importants

### Application

- `app.py` : interface Streamlit, saisie du code, gestion des échanges et de l'historique, affichage des rapports,
  formulaire GitHub, thèmes et exports.
- `main.py` : point d'entrée GitHub Actions; analyse les fichiers modifiés de la PR et écrit le rapport dans les logs.

### Analyse

- `agent/pipeline.py` : orchestre la détection, les règles, le modèle, la syntaxe et la construction du rapport.
- `agent/langages.py` : registre les six langages pris en charge, leur détection et la reconnaissance d'extraits
  de code plausibles.
- `agent/decoupage.py` : découpe les sources longues tout en conservant les positions réelles des lignes.
- `agent/regles.py` : moteur déterministe fondé sur des expressions régulières et des inspections structurées.
- `agent/detecteur.py` : charge le fichier Joblib, prépare les blocs et utilise scikit-learn.
- `agent/syntaxe.py` : parseurs locaux ou compilateurs; ne lance pas le code soumis.
- `agent/fusion.py` : dédoublonne les constats, en extrait les détails et produit le rapport final.
- `agent/categories.py` : catégories, gravités, indices de modèle et vocabulaire partagé.
- `agent/contrats.py` : types structurés des constats, problèmes, rapports et validations.

### Historique et GitHub

- `agent/historique.py` : titres automatiques, groupes d'activité et utilitaires SQLite historiques; le stockage
  courant de l'interface est géré par `conversation_storage.py`.
- `agent/github_client.py` : lecture sécurisée des métadonnées, fichiers modifiés et contenus bruts GitHub.
- `agent/github_review.py` : couvre une PR entière et évite les fichiers générés ou non analysables.

### Rapports

- `agent/rapport_texte.py` : produit Markdown avec preuves et corrections.
- `agent/rapport_pdf.py` : produit un PDF individuel ou un PDF consolidé de Pull Request avec ReportLab.

## Ressources et données

- `modele/detecteur_failles.joblib` : modèle scikit-learn sérialisé utilisé à l'exécution.
- `modele/resultats_entrainement.txt` : résultats issus d'un entraînement précédent. Ils ne remplacent pas une validation
  actuelle des prédictions sur ce dépôt.
- `entrainement/entrainer_modele.py` : script d'entraînement. La documentation recommande de ne pas le relancer
  sans validation du dataset comme vérité terrain.
- `entrainement/donnees_supplementaires/exemples_equipe.jsonl` : exemples supplémentaires fournis au projet.
- `donnees/historique.db` : données personnelles de conversations. Ce fichier ne doit pas être modifié ou supprimé.

## Documentation du modèle

- `modele/LISEZMOI.txt` : descriptif succinct du modèle, complété par les documents techniques du dépôt.
