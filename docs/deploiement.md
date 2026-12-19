# Préparation à un déploiement public

Ce document décrit les adaptations nécessaires. Aucun déploiement n'a été effectué.

## Options possibles

Le projet peut être hébergé sur Azure App Service, une machine virtuelle, Streamlit Community Cloud ou une autre
plateforme Linux qui conserve un processus Python.

Les outils Node.js, Java, PHP, GCC et G++ doivent être inclus dans l'environnement si l'on souhaite préserver toutes
les vérifications syntaxiques disponibles.

## Étapes techniques

1. Préparer un environnement Python compatible avec scikit-learn 1.9.1.
2. Installer `requirements.txt` puis les outils de syntaxe voulus.
3. Copier `app.py`, `agent/`, `modele/`, `entrainement/` seulement si nécessaire et les ressources nécessaires.
4. Configurer `GITHUB_TOKEN` uniquement sur un secret géré par la plateforme.
5. Configurer l'URL de projet Supabase et la clé publishable dans `[supabase]`; ne pas utiliser une
   chaîne PostgreSQL directe ni une clé `service_role` dans l'application.
6. Vérifier que la migration versionnée de la table de conversations et ses politiques RLS sont déjà présentes
   dans le projet Supabase; ne pas relancer une migration déjà appliquée.
7. Fournir `[guest_transfer].fernet_key` si le transfert d'historique invité est activé; la générer
   avec `Fernet.generate_key()` et la conserver comme secret.
8. Lancer Streamlit avec l'interpréteur de l'image.
9. Mettre le service derrière HTTPS.
10. Ajouter une surveillance, des logs techniques sans code soumis, des limites de charge et une politique de redémarrage.

## Utilisateurs et historiques

L'interface web n'utilise plus l'ancienne base SQLite partagée. Les utilisateurs invités ont un historique
éphémère dans leur état serveur Streamlit; les utilisateurs Auth0 ont une nouvelle table Supabase protégée par RLS et filtrée
par le propriétaire dérivé des claims OIDC `iss` et `sub`. Les identifiants de conversation issus de l'URL
ne constituent jamais une preuve d'identité.

Avant l'exposition publique :

- vérifier dans le navigateur le transfert invité réel vers un compte Auth0; son implémentation est présente,
  mais son parcours complet n'a pas encore été confirmé;
- conserver le résultat des contrôles RLS déjà réalisés (11 contrôles réussis) et ne les répéter que si le schéma
  ou les politiques changent;
- valider les déconnexions, reconnexions, sessions simultanées et invités sur plusieurs instances;
- garantir des sauvegardes et une politique de suppression.

## Secrets GitHub

- ne jamais mettre le jeton dans Git ni dans une image ou un artefact de publication;
- utiliser les secrets Azure ou du fournisseur;
- limiter le jeton au droit de lecture des dépôts requis;
- ne jamais afficher les valeurs d'environnement dans l'interface;
- faire tourner les jetons régulièrement;
- préférer une application GitHub avec permissions minimales à un token personnel large.

## Ressources du serveur

- conserver la limite actuelle de 5 000 lignes par analyse;
- conserver ou réduire la taille du fichier uploadé;
- conserver la limite de 2 Mio pour les fichiers bruts GitHub;
- limiter le nombre de requêtes par utilisateur;
- imposer un nombre maximal de PR actives ou de analyses simultanées;
- prévoir une file de tâches si plusieurs analyses longues partent en parallèle;
- surveiller mémoire, CPU et taille des fichiers temporaires.

## Sécurité

- garder l'analyse uniquement statique;
- ne jamais appeler un interpréteur sur le code soumis;
- restreindre les téléchargements à `raw.githubusercontent.com`;
- valider les références GitHub;
- imposer des limites de taille aux téléchargements;
- nettoyer les fichiers temporaires utilisés par les outils de syntaxe;
- masquer les secrets dans les rapports;
- désactiver les journaux contenant le code soumis ou les exceptions détaillées;
- activer CSRF/XSRF et HTTPS côté plateforme;
- mettre à jour les dépendances et scanner l'image.

## Configuration serveur à confirmer

Avant publication, valider :

- les chemins persistants;
- le nombre d'instances;
- la taille mémoire;
- les outils de syntaxe disponibles;
- le temps d'attente;
- les limites Streamlit;
- les règles réseau sortantes;
- les secrets;
- les sauvegardes;
- les domaines autorisés;
- les règles d'authentification.
