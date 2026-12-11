# categories.py
# Vocabulaire commun aux deux cerveaux : catégories de problèmes et niveaux de gravité.
# Les deux cerveaux et le rapport final utilisent exactement les mêmes catégories.

GRAVITES = ["Critique", "Élevé", "Moyen", "Faible"]   # du plus grave au moins grave
RANG_GRAVITE = {g: i for i, g in enumerate(GRAVITES)}

CATEGORIES = {
    "injection_sql": {
        "libelle": "Injection SQL", "gravite": "Critique",
        "indices": [r"execute|query|SELECT|INSERT|UPDATE|DELETE|WHERE"],
        "explication": "Une requête SQL est construite en collant directement des données venant de l'utilisateur. "
                       "Un attaquant peut modifier la requête pour lire ou supprimer des données.",
        "correction": "Utiliser des requêtes paramétrées (paramètres séparés de la requête).",
    },
    "injection_commande": {
        "libelle": "Injection de commande", "gravite": "Critique",
        "indices": [r"system|exec|popen|subprocess|shell|Runtime|child_process|passthru"],
        "explication": "Une commande système est lancée avec des données non contrôlées. "
                       "Un attaquant peut exécuter n'importe quelle commande sur la machine.",
        "correction": "Éviter le shell, passer les arguments sous forme de liste et valider strictement les entrées.",
    },
    "execution_code": {
        "libelle": "Exécution de code arbitraire", "gravite": "Critique",
        "indices": [r"eval|exec|Function\(|compile"],
        "explication": "Du texte est exécuté comme du code. Si ce texte vient d'un utilisateur, "
                       "il peut faire exécuter n'importe quel programme.",
        "correction": "Supprimer l'exécution dynamique ; utiliser un analyseur sûr (ex. : ast.literal_eval, JSON.parse).",
    },
    "xss": {
        "libelle": "Faille XSS (injection dans une page web)", "gravite": "Élevé",
        "indices": [r"innerHTML|document\.write|echo|print|\$_GET|\$_POST|render|html"],
        "explication": "Des données venant de l'utilisateur sont affichées dans une page sans être échappées. "
                       "Un attaquant peut injecter du JavaScript dans la page des autres utilisateurs.",
        "correction": "Échapper les données avant affichage (ex. : textContent, htmlspecialchars).",
    },
    "deserialisation": {
        "libelle": "Désérialisation non sûre", "gravite": "Élevé",
        "indices": [r"pickle|unserialize|ObjectInputStream|readObject|yaml\.load|marshal"],
        "explication": "Des données non fiables sont désérialisées. Cela peut permettre d'exécuter du code malveillant.",
        "correction": "Utiliser un format sûr (JSON) ou une désérialisation restreinte (ex. : yaml.safe_load).",
    },
    "memoire": {
        "libelle": "Erreur de gestion mémoire (débordement de tampon)", "gravite": "Élevé",
        "indices": [r"strcpy|strcat|gets|sprintf|scanf|memcpy|malloc|\[\s*\d+\s*\]"],
        "explication": "Des données peuvent être écrites en dehors de la zone mémoire prévue. "
                       "Cela peut faire planter le programme ou permettre une prise de contrôle.",
        "correction": "Utiliser des fonctions bornées (strncpy, snprintf, fgets) et vérifier les tailles.",
    },
    "secret_en_clair": {
        "libelle": "Secret écrit en clair dans le code", "gravite": "Élevé",
        "indices": [r"(?i)password|passwd|mot_de_passe|secret|api_?key|token|credential"],
        "explication": "Un mot de passe, une clé ou un jeton est écrit directement dans le code. "
                       "Toute personne qui lit le code (ou le dépôt GitHub) peut le récupérer.",
        "correction": "Lire le secret depuis une variable d'environnement ou un coffre-fort de secrets.",
    },
    "chemin_fichier": {
        "libelle": "Accès fichier non contrôlé (traversée de chemin)", "gravite": "Élevé",
        "indices": [r"open|File|include|require|readFile|fopen|path"],
        "explication": "Un chemin de fichier est construit avec des données de l'utilisateur. "
                       "Un attaquant peut lire ou inclure des fichiers sensibles (ex. : ../../etc/passwd).",
        "correction": "Valider le nom de fichier, refuser les « .. » et limiter l'accès à un dossier autorisé.",
    },
    "cryptographie": {
        "libelle": "Cryptographie faible", "gravite": "Moyen",
        "indices": [r"(?i)md5|sha1|des\b|random|Random|rand\(|ssl|verify"],
        "explication": "Un algorithme ou un générateur aléatoire trop faible est utilisé pour une opération de sécurité.",
        "correction": "Utiliser des algorithmes robustes (SHA-256, bcrypt) et un générateur sécurisé (secrets, SecureRandom).",
    },
    "validation_entree": {
        "libelle": "Entrée non validée", "gravite": "Moyen",
        "indices": [r"input|request|argv|\$_|getParameter|readLine|params"],
        "explication": "Des données venant de l'extérieur sont utilisées sans être vérifiées (type, taille, format).",
        "correction": "Vérifier le type, la taille et le format des données avant de les utiliser.",
    },
    "gestion_erreurs": {
        "libelle": "Mauvaise gestion des erreurs", "gravite": "Faible",
        "indices": [r"except|catch|try|printStackTrace"],
        "explication": "Les erreurs sont ignorées ou affichées avec trop de détails, ce qui masque les problèmes "
                       "ou donne des informations à un attaquant.",
        "correction": "Attraper des erreurs précises, les journaliser proprement et ne pas les ignorer.",
    },
    "qualite": {
        "libelle": "Mauvaise pratique de programmation", "gravite": "Faible",
        "indices": [],
        "explication": "Cette écriture fonctionne mais rend le code moins fiable ou moins lisible.",
        "correction": "Appliquer la bonne pratique indiquée.",
    },
    "coherence_donnees": {
        "libelle": "Cohérence des données et des fichiers", "gravite": "Moyen",
        "indices": [],
        "explication": "Des opérations liées entre le stockage et la base de données peuvent laisser un état partiel.",
        "correction": "Ordonnancer les opérations pour ne pas supprimer une ressource avant que sa mise à jour soit persistée.",
    },
    "syntaxe": {
        "libelle": "Erreur de syntaxe", "gravite": "Élevé",
        "indices": [],
        "explication": "Le code ne peut pas être compilé ou interprété : le programme ne fonctionne pas.",
        "correction": "Corriger la syntaxe à la ligne indiquée.",
    },
    "autre": {
        "libelle": "Autre vulnérabilité", "gravite": "Moyen",
        "indices": [],
        "explication": "Une construction de code à risque a été repérée.",
        "correction": "Vérifier ce passage et appliquer la correction proposée.",
    },
}

# Mots-clés pour transformer la description libre du dataset en catégorie (ordre important)
MOTS_CLES_DATASET = [
    ("injection_sql", ["sql"]),
    ("xss", ["xss", "cross-site scripting", "cross site scripting", "html injection"]),
    ("deserialisation", ["deserializ", "unserializ", "pickle", "serializ"]),
    ("injection_commande", ["command injection", "os command", "shell", "os.system", "system call", "subprocess"]),
    ("execution_code", ["eval", "code injection", "arbitrary code", "remote code", "code execution", "exec("]),
    ("memoire", ["buffer overflow", "out-of-bounds", "out of bounds", "overflow", "memory", "null pointer",
                 "use after free", "dangling", "format string", "uninitialized", "array index", "bounds"]),
    ("secret_en_clair", ["hardcoded", "hard-coded", "hard coded", "plain text", "plaintext", "credential",
                         "sensitive data", "sensitive information", "password"]),
    ("chemin_fichier", ["path traversal", "directory traversal", "file inclusion", "file upload", "file path"]),
    ("cryptographie", ["crypt", "random", "hash", "md5", "sha1", "ssl", "tls", "certificate"]),
    ("validation_entree", ["input validation", "validat", "sanitiz", "untrusted", "unchecked", "user input",
                           "improper input", "regex", "redos"]),
    ("gestion_erreurs", ["exception", "error handling", "error message", "stack trace", "logging"]),
]


def categoriser(description):
    """Associe la description libre d'une vulnérabilité (en anglais) à une catégorie."""
    texte = (description or "").lower()
    for categorie, mots in MOTS_CLES_DATASET:
        if any(mot in texte for mot in mots):
            return categorie
    return "autre"


def preparer_texte(code, langage):
    """Texte donné au modèle : un marqueur de langage + le code.
    Utilisé À L'IDENTIQUE à l'entraînement et à l'analyse."""
    return f"__lang_{langage}__ " + (code or "")


def gravite_valide(gravite, defaut="Moyen"):
    """Ramène une gravité écrite librement à l'un des 4 niveaux officiels."""
    if not gravite:
        return defaut
    g = str(gravite).strip().lower()
    correspondances = {"critique": "Critique", "critical": "Critique", "élevé": "Élevé", "eleve": "Élevé",
                       "élevée": "Élevé", "haute": "Élevé", "high": "Élevé", "moyen": "Moyen", "moyenne": "Moyen",
                       "medium": "Moyen", "faible": "Faible", "basse": "Faible", "low": "Faible"}
    return correspondances.get(g, defaut)
