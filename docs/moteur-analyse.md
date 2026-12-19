# Moteur d'analyse de CodeLens AI

## Description exacte

CodeLens AI possède **deux mécanismes de détection complémentaires**, associés à un vérificateur de syntaxe :

1. des règles statiques déterministes;
2. un modèle scikit-learn entraîné;
3. une vérification syntaxique locale.

Le terme « deux moteurs » doit désigner les règles et le modèle. Le moteur ne repose pas sur une API d'IA externe
ni sur plusieurs modèles d'intelligence artificielle concurrents.

## Règles statiques

`agent/regles.py` définit des règles nommées, une liste de langages, une expression régulière, une catégorie,
une gravité et une recommandation.

Exemples :

- `PY-001` pour `eval()` ou `exec()` en Python;
- `JS-002` pour `innerHTML`;
- `JV-002` pour une requête Java construite par concaténation;
- `PHP-004` pour une sortie directe d'une donnée utilisateur;
- `C-002` pour `strcpy`, `strcat`, `sprintf` ou `vsprintf`.

Le module masque aussi les chaînes et commentaires dans certains contextes afin d'éviter les alertes sur du texte inerte.
Des inspections spécifiques ajoutent des constats métier, notamment pour les contrôles Laravel et les soldes Java.

Le moteur de règles fournit généralement :

- une ligne exacte;
- un extrait vérifiable;
- une catégorie;
- une gravité;
- une correction contextuelle lorsqu'elle peut être construite.

## Modèle scikit-learn

`agent/detecteur.py` charge `modele/detecteur_failles.joblib`.

Le modèle reçoit chaque bloc préparé par `decoupage.py`, avec un marqueur de langage. Il prédit une catégorie
ou `aucune`. Une prédiction n'est conservée que si sa confiance dépasse **0,60** et si la catégorie existe dans
`categories.py`.

La prédiction du modèle est plus générale que celle d'une règle :

- elle peut signaler une piste sans trouver d'opérateur exact;
- elle n'est conservée que comme information à vérifier si aucune preuve précise n'est disponible;
- elle ne doit pas être présentée comme une preuve d'exploitabilité;
- ses corrections ne sont produites que lorsqu'un remplacement sûr peut être déduit.

Le fichier `modele/resultats_entrainement.txt` indique des résultats d'entraînement historique, mais ils ne constituent
pas une validation automatique de chaque résultat produit actuellement.

Le modèle sérialisé avec scikit-learn 1.9.1 a été vérifié en inférence dans les environnements 1.9.1 et 1.10.0.
Le chargeur accepte cette paire précise et refuse les autres combinaisons non vérifiées. La dépendance projet reste
épinglée à 1.9.1 pour une installation reproductible.

## Fusion

`agent/fusion.py` remplit quatre responsabilités :

1. **Déduplication** : `dedoublonner()` garde les constats des règles pour une catégorie déjà trouvée dans le bloc
   couvert par une règle. Une prédiction du modèle pour la même catégorie est supprimée.
2. **Enrichissement** : `appliquer_verifications()` produit la cause, le risque, la solution et une correction.
3. **Ordonnancement** : les problèmes sont triés par gravité puis par ligne.
4. **Construction du rapport** : `construire_rapport()` calcule le résumé, le verdict, les points positifs, la structure
   du source et les métadonnées.

Le rôle de `fusion.py` est donc nécessaire. Il ne remplace aucun moteur et ne fait pas d'inférence supplémentaire.

## Vérification syntaxique

`agent/syntaxe.py` vérifie :

- Python avec l'arbre syntaxique standard `ast`;
- JavaScript avec `node --check`;
- Java avec `javac`;
- PHP avec `php -l`;
- C avec `gcc -fsyntax-only`;
- C++ avec `g++ -fsyntax-only`.

Pour Java, les diagnostics de symboles ou de dépendances peuvent être distingués d'une erreur de syntaxe réelle.
Les outils absents ne bloquent pas les règles ou le modèle.

## Preuves et limites

- Une règle donne une preuve précise lorsque l'expression correspond.
- Une prédiction du modèle peut être plus incertaine.
- Aucune ligne exacte n'est inventée quand le modèle ne localise pas un opérateur.
- Les secrets sont masqués dans les extraits.
- L'application ne démontre pas automatiquement qu'une faille est exploitable.
- Elle ne lance pas les tests du code soumis.
- Elle ne mesure pas la couverture.
- Elle ne fait pas d'analyse dynamique.
