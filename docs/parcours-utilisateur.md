# Parcours utilisateur

## Analyse directe

1. Ouvrir CodeLens AI. Le chat invité est accessible sans compte; l'utilisateur peut aussi se connecter avec Auth0.
2. Coller un extrait de code ou importer un fichier pris en charge.
3. Le langage est détecté depuis l'extension ou le contenu. Si le texte ressemble à du code mais reste ambigu,
   l'interface propose de choisir le langage. Une question en prose ne déclenche pas ce choix.
4. Le pipeline applique les règles statiques, le modèle local et les vérifications syntaxiques disponibles.
   Le code soumis n'est jamais exécuté.
5. Consulter le résumé, les constats et les preuves; ajuster au besoin les axes affichés. Un filtre masque des
   constats sans les supprimer et l'interface le signale.
6. Exporter le rapport individuel en PDF. Les corrections restent des propositions et ne modifient pas le code.

Les conversations invitées vivent dans l'état temporaire de la session serveur. Les comptes Auth0 utilisent
Supabase et sa politique RLS. Le transfert d'un historique invité nécessite le coffre chiffré et la clé Fernet
configurée côté serveur; ce parcours doit être confirmé dans le navigateur avant une publication publique.

## Analyse d'une Pull Request GitHub

1. Choisir l'analyse de Pull Request et saisir une URL GitHub ou `owner/repo#numero`.
2. L'application lit les métadonnées, les diffs et les fichiers disponibles en lecture seule.
3. Les fichiers pris en charge passent par le pipeline d'analyse directe. Les fichiers ignorés, indisponibles ou
   hors limite apparaissent avec leur raison; le bilan indique si la couverture est partielle.
4. Examiner les résultats par fichier ou télécharger le PDF consolidé de la PR, qui réunit la couverture,
   les fichiers, les constats et les corrections proposées.

L'interface ne publie ni commentaire ni modification sur GitHub. Les limites locales sont de 3 000 fichiers
récupérés et 500 fichiers pris en charge analysés par PR.
