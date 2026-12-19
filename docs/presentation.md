# Support technique pour la présentation

## Cheminement actuel

CodeLens AI prend du code collé, un fichier ou une Pull Request, identifie le langage, découpe le source, exécute
les règles et le modèle localement, vérifie la syntaxe avec les outils disponibles, fusionne les résultats et produit
un rapport.

## Questions-réponses possibles

**Question : Est-ce une application basée sur une API d'IA générative ?**  
Réponse : Non. Elle utilise des règles locales, un modèle scikit-learn sérialisé et des outils de syntaxe locaux.
Elle ne contacte pas une API d'IA externe.

**Question : Quels sont les deux moteurs ?**  
Réponse : les règles statiques et le modèle scikit-learn. Ils sont complétés par un vérificateur syntaxique; les trois
sorties sont consolidées dans `fusion.py`.

**Question : Pourquoi les prédictions du modèle ne sont-elles pas toutes affichées comme des preuves ?**  
Réponse : le modèle donne une piste probabiliste. L'application exige une confiance minimale de 60 % et distingue
une prédiction sans localisation précise d'une règle confirmée.

**Question : Le code soumis est-il exécuté ?**  
Réponse : Non. Les parseurs vérifient la grammaire ou la compilation, mais le code utilisateur n'est pas lancé.

**Question : Comment les résultats sont-ils fusionnés ?**  
Réponse : les règles sont ajoutées directement. Les prédictions du modèle sont dédupliquées si une règle trouve déjà
la même catégorie dans le même bloc. Les constats sont ensuite enrichis, triés et transformés en rapport.

**Question : Quelle est la limite d'analyse directe ?**  
Réponse : 5 000 lignes par fichier, avec découpage en blocs d'environ 300 lignes.

**Question : Que se passe-t-il pour une grande Pull Request ?**  
Réponse : l'interface peut récupérer jusqu'à 3 000 fichiers et analyser jusqu'à 500 fichiers pris en charge. Les
fichiers supprimés, générés, minifiés, trop gros ou non pris en charge sont indiqués séparément. Le mode GitHub Actions
dispose également d'une limite de 500 fichiers après la modification du client.

**Question : Où sont conservées les conversations ?**  
Réponse : temporairement dans l'état serveur Streamlit pour les invités; dans `public.user_conversations` sur
Supabase pour les comptes Auth0. Les accès de compte sont filtrés par propriétaire et soumis à la RLS. L'ancienne
SQLite locale est conservée mais n'est pas utilisée par l'interface.

**Question : Comment les conversations invitées sont-elles transférées ?**  
Réponse : l'application chiffre un ticket de transfert dans un coffre SQLite local à l'aide de la clé Fernet
configurée côté serveur, puis importe les conversations après l'authentification. Ce parcours doit être vérifié
de bout en bout dans l'environnement de publication avant d'ouvrir le service au public.

**Question : Peut-on publier automatiquement un commentaire GitHub ?**  
Réponse : pas dans l'état actuel. L'application affiche les résultats sans publier de commentaire. Le workflow GitHub
Actions écrit le rapport dans les logs.

**Question : Quels langages sont pris en charge ?**  
Réponse : Python, JavaScript, Java, PHP, C et C++.

**Question : Peut-on exporter les rapports ?**  
Réponse : oui. L'interface produit un PDF individuel pour une analyse directe ou un PDF consolidé pour une PR,
avec la couverture, les fichiers, les constats et les corrections proposées. Le workflow GitHub Actions affiche
également un rapport Markdown dans ses logs.

**Question : Quelle est la qualité vérifiée du modèle ?**  
Réponse : seuls les résultats d'entraînement historiques sont disponibles dans
`modele/resultats_entrainement.txt`. Ils ne doivent pas être présentés comme une validation runtime récente du projet.

## Limites vérifiées

- Le modèle du dépôt a été essayé sur les mêmes extraits avec scikit-learn 1.9.1 et 1.10.0 : les classes,
  prédictions et probabilités observées sont identiques sur ces quatre cas de vérification.
- La dépendance reste épinglée à 1.9.1. Le chargeur n'accepte qu'une transition testée, 1.9.1 vers 1.10.0.
- Aucun test end-to-end public du navigateur n'a encore été enregistré.
- Les fichiers invités ne persistent que pendant la durée de la session serveur.
- Le transfert invité nécessite une clé Fernet serveur et son parcours complet reste à valider avant publication.
- Les fichiers soumis sont limités à 5 MiB côté upload Streamlit et 5 000 lignes côté analyse.
- Les fichiers bruts GitHub sont limités à 2 Mio.
- Les quotas CPU et mémoire ne sont pas isolés par utilisateur.
- Les jetons GitHub restent des secrets d'environnement ou Streamlit; ils ne sont pas enregistrés dans le dépôt.
- Aucun test automatique du code soumis, contrôleur de performance ni mesure de couverture n'est lancé.
- Les corrections ne sont pas appliquées automatiquement.

## Améliorations restantes prioritaires

1. Valider dans le navigateur le transfert réel d'une conversation invitée vers un compte Auth0.
2. Vérifier les URL de redirection Auth0, les secrets gérés et les outils de syntaxe de l'environnement cible.
3. Introduire des limites de taux, de mémoire et de concurrence adaptées à l'hébergement retenu.
4. Prévoir une supervision technique qui n'enregistre pas le code soumis.
5. Valider indépendamment les prédictions du modèle sur un corpus de vulnérabilités vérifié.
6. Définir les sauvegardes et la durée de conservation des données Supabase.
7. Maintenir `docs/architecture-actuelle.svg` aligné avec l'architecture.
