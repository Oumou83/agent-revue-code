# Agent de revue de code GitHub (Groupe 9)
 
Agent IA qui analyse automatiquement chaque pull request pour :
- détecter les failles de sécurité ;
- proposer des optimisations ;
- vérifier les tests.
 
## Approche hybride : deux cerveaux
1. **Cerveau n°1 – notre modèle entraîné** : un classifieur Scikit-learn (TF-IDF + Régression logistique ou Random Forest),
   entraîné sur le dataset `CyberNative/Code_Vulnerability_Security_DPO` (exemples Python),
   qui donne la probabilité qu'un fichier contienne une faille.
2. **Cerveau n°2 – un LLM pré-entraîné via API** : Gemini, qui explique les problèmes,
   propose des corrections, des optimisations et un avis sur les tests, en tenant compte du verdict du cerveau n°1.
 
## Fonctionnement
1. Un développeur ouvre une pull request.
2. GitHub Actions lance l'agent automatiquement et exécute les tests.
3. Notre modèle analyse chaque fichier Python modifié.
4. Gemini reçoit le code, les résultats des tests et le verdict du modèle.
5. L'agent publie la revue complète en commentaire sur la pull request.
 
## Structure
- `entrainement/entrainer_modele.py` : entraînement et évaluation du modèle de détection
- `modele/` : modèle entraîné et résultats de l'évaluation
- `agent/detecteur.py` : cerveau n°1 (notre modèle)
- `agent/llm_reviewer.py` : cerveau n°2 (Gemini)
- `agent/prompts.py` : consigne donnée à Gemini
- `agent/github_client.py` : communication avec GitHub
- `main.py` : programme principal
- `.github/workflows/review.yml` : déclenchement automatique
 
## Installation
1. Entraîner le modèle : `python entrainement/entrainer_modele.py`
2. Ajouter la clé Gemini dans Settings → Secrets and variables → Actions, sous le nom `GEMINI_API_KEY`.
3. Activer « Read and write permissions » dans Settings → Actions → General.
4. Ouvrir une pull request : l'agent commente automatiquement.
 
## Technologies
Python, Scikit-learn, Hugging Face Datasets, API GitHub, API Gemini, GitHub Actions, pytest.
 
## Auteurs
Groupe 9 – Oumou COULIBALY et Rokia DIAKITE.
