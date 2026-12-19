# Questions-réponses de soutenance

## Présentation du projet

**Quel besoin CodeLens AI couvre-t-il ?**  
L'application aide à examiner du code source et des Pull Requests, puis présente des constats vérifiables avec leur
localisation, leur gravité et, lorsque c'est sûr, une correction proposée.

**Quels langages sont pris en charge ?**  
Python, JavaScript, Java, PHP, C et C++.

## Architecture et analyse

**Le projet utilise-t-il une API d'IA générative ?**  
Non. Il utilise des règles statiques, un classifieur scikit-learn local et des vérifications syntaxiques. Aucune API
d'IA externe n'est appelée par le pipeline.

**Le code utilisateur est-il exécuté ?**  
Non. Les vérifications analysent le source ou demandent à un outil local de parser/compiler le fichier; elles ne
lancent pas le programme soumis.

**Comment les constats sont-ils présentés ?**  
Le rapport réunit les signaux des règles, du modèle et de la syntaxe. Les règles peuvent fournir des preuves précises;
une prédiction du modèle reste une piste à vérifier et n'est pas une preuve d'exploitabilité.

**L'application exécute-t-elle les tests du dépôt ou mesure-t-elle la couverture ?**  
Non. L'analyse est statique; les tests et la couverture du code soumis ne sont pas évalués.

## Comptes, conversations et sécurité

**Le compte est-il obligatoire ?**  
Non. Le chat invité reste accessible sans compte. Les conversations invitées sont temporaires et isolées dans la
session serveur.

**Comment fonctionne la persistance des comptes ?**  
Auth0 authentifie l'utilisateur. L'application utilise les claims vérifiés `iss` et `sub` pour délimiter son
propriétaire Supabase; les conversations sont stockées dans `public.user_conversations` et protégées par RLS.

**Les conversations invitées peuvent-elles être transférées ?**  
Le parcours applicatif chiffre les conversations dans un coffre de transfert local au serveur, avec une clé Fernet
configurée côté serveur, puis les importe après connexion. Le transfert réel dans le navigateur reste à valider avant
une publication publique.

**Les secrets ou le code sont-ils publiés dans les rapports ?**  
Les secrets de configuration doivent être fournis par l'environnement d'exécution, jamais ajoutés au dépôt. Les
rapports masquent les valeurs détectées comme secrets; les exports ne doivent pas être partagés sans vérification.

## Pull Requests et déploiement

**L'analyse d'une PR modifie-t-elle GitHub ?**  
Non. L'application lit les informations et les sources accessibles; elle ne publie ni commentaire ni commit.

**Que contient l'export PDF d'une PR ?**  
Les métadonnées, le bilan de couverture, les fichiers analysés ou ignorés, les constats et les corrections proposées.
Les limites locales sont de 3 000 fichiers récupérés et 500 fichiers analysés.

**Le projet est-il prêt à être publié ?**  
Le stockage des comptes et la protection RLS sont en place; les contrôles RLS déjà réalisés ont été rapportés comme
réussis. Avant une ouverture publique, il reste notamment à confirmer le transfert invité dans le navigateur et à
valider les paramètres de l'environnement cible, les limites de charge et les sauvegardes. Aucun déploiement n'est
effectué par ce document.
