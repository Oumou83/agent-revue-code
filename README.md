# Agent de revue de code (Groupe 9) — version multilangage

Agent IA qui analyse du code (Python, JavaScript, Java, PHP, C, C++) pour détecter les failles de
sécurité, proposer des optimisations et vérifier les tests. Il produit **un rapport unique** avec,
pour chaque problème : la ligne, la gravité (Faible, Moyen, Élevé, Critique), l'explication et une
correction proposée. **Il ne modifie jamais le code.**

## Deux façons de l'utiliser
- **Interface web** (`app.py`) : coller du code ou importer un fichier, cliquer sur « Analyser ».
- **GitHub** (`main.py` + `.github/workflows/review.yml`) : analyse automatique de chaque pull request.

## Architecture
- **Cerveau n°1** (local) : analyse statique par règles (`agent/regles.py`) + modèle entraîné
  multilangage et multicatégorie (`agent/detecteur.py`, entraîné par `entrainement/entrainer_modele.py`).
- **Cerveau n°2** (LLM via API, `agent/llm_reviewer.py`) : vérifie les constats, explique, propose les
  corrections et traite les cas complexes.
- **Fusion** (`agent/fusion.py`) : un seul rapport, sans doublon ni fausse alerte.
- **Environnements isolés** (`conteneurs/`) : un conteneur Docker par langage pour vérifier la syntaxe
  et exécuter les tests (sans réseau, mémoire et temps limités).
- **Historique** (`agent/historique.py`, SQLite) et **export PDF** (`agent/rapport_pdf.py`).

## Installation rapide
1. `python -m pip install -r requirements.txt`
2. `python entrainement/entrainer_modele.py` (après `pip install -r entrainement/requirements-entrainement.txt`)
3. `python conteneurs/construire_images.py` (Docker Desktop doit être démarré)
4. Créer `.streamlit/secrets.toml` contenant `GEMINI_API_KEY = "votre-cle"`
5. `streamlit run app.py`

## Conventions de tests
| Langage | Fichier de test | Outil |
|---|---|---|
| Python | `test_xxx.py` | pytest |
| JavaScript | `xxx.test.js` | node --test |
| Java | `XxxTest.java` | JUnit 5 |
| PHP | `XxxTest.php` | PHPUnit 11 |
| C / C++ | `test_xxx.c` / `test_xxx.cpp` (inclut le code, affiche `[OK]` / `[ECHEC]`) | gcc / g++ |

Des exemples complets sont fournis dans `exemples/`.
