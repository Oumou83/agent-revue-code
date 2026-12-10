# regles.py
# Cerveau n°1 — partie A : analyse statique par règles.
# Chaque règle reconnaît une construction dangereuse connue et indique la ligne exacte.
# Cette analyse ne lance JAMAIS le code : elle lit seulement le texte.

import re
from dataclasses import dataclass

from agent.categories import CATEGORIES
from agent.contrats import Constat
from agent.langages import LANGAGES

TOUS = ("python", "javascript", "java", "php", "c", "cpp")


@dataclass(frozen=True)
class Regle:
    identifiant: str
    langages: tuple
    motif: str
    categorie: str
    gravite: str
    titre: str
    correction: str


SECRET = r"""(?i)\b\w*(password|passwd|pwd|mot_de_passe|motdepasse|secret|api_?key|token)\w*\b["']?\s*(=|:)\s*["'][^"'\s]{3,}["']"""

REGLES = [
    # --- Communes à tous les langages ---
    Regle("SEC-001", TOUS, SECRET, "secret_en_clair", "Élevé", "Secret écrit en clair dans le code",
          "Lire la valeur depuis une variable d'environnement (ex. : os.getenv(\"MOT_DE_PASSE\"))."),

    # --- Python ---
    Regle("PY-001", ("python",), r"(?<![\w.])(eval|exec)\s*\(", "execution_code", "Critique",
          "Utilisation de eval()/exec()", "Utiliser ast.literal_eval() pour lire des valeurs, ou supprimer l'exécution dynamique."),
    Regle("PY-002", ("python",), r"\bos\.(system|popen)\s*\(", "injection_commande", "Critique",
          "Commande système lancée avec os.system()/os.popen()", "Utiliser subprocess.run([...], shell=False) avec une liste d'arguments validés."),
    Regle("PY-003", ("python",), r"\bsubprocess\.\w+\(.*shell\s*=\s*True", "injection_commande", "Critique",
          "subprocess avec shell=True", "Passer shell=False et une liste d'arguments."),
    Regle("PY-004", ("python",), r"\b(pickle|cPickle|marshal)\.loads?\s*\(", "deserialisation", "Élevé",
          "Désérialisation avec pickle", "Utiliser json.loads() pour des données venant de l'extérieur."),
    Regle("PY-005", ("python",), r"\byaml\.load\s*\((?![^)]*SafeLoader)", "deserialisation", "Élevé",
          "yaml.load() sans SafeLoader", "Utiliser yaml.safe_load()."),
    Regle("PY-006", ("python",), r"""\.execute\s*\(\s*(f["']|"[^"]*"\s*(%|\+|\.format)|'[^']*'\s*(%|\+|\.format))""", "injection_sql", "Critique",
          "Requête SQL construite par concaténation", "Utiliser une requête paramétrée : cursor.execute(\"... WHERE nom = %s\", (nom,))."),
    Regle("PY-007", ("python",), r"\bhashlib\.(md5|sha1)\s*\(", "cryptographie", "Moyen",
          "Algorithme de hachage faible (MD5/SHA-1)", "Utiliser hashlib.sha256() ou, pour des mots de passe, bcrypt/argon2."),
    Regle("PY-008", ("python",), r"\bverify\s*=\s*False", "cryptographie", "Élevé",
          "Vérification du certificat SSL désactivée", "Supprimer verify=False."),
    Regle("PY-009", ("python",), r"^\s*except\s*:", "gestion_erreurs", "Faible",
          "Bloc except sans type d'erreur", "Attraper une erreur précise (ex. : except ValueError:)."),
    Regle("PY-010", ("python",), r"\bdebug\s*=\s*True", "qualite", "Moyen",
          "Mode debug activé", "Désactiver le mode debug en production."),

    # --- JavaScript ---
    Regle("JS-001", ("javascript",), r"(?<![\w.])eval\s*\(|\bnew\s+Function\s*\(", "execution_code", "Critique",
          "Utilisation de eval()/new Function()", "Utiliser JSON.parse() ou une logique sans exécution dynamique."),
    Regle("JS-002", ("javascript",), r"\.innerHTML\s*=|\.outerHTML\s*=", "xss", "Élevé",
          "Insertion HTML avec innerHTML", "Utiliser textContent, ou échapper les données avant insertion."),
    Regle("JS-003", ("javascript",), r"\bdocument\.write\s*\(", "xss", "Moyen",
          "Utilisation de document.write()", "Créer les éléments avec createElement() et textContent."),
    Regle("JS-004", ("javascript",), r"\b(exec|execSync)\s*\(", "injection_commande", "Critique",
          "Commande système avec child_process.exec()", "Utiliser execFile()/spawn() avec une liste d'arguments validés."),
    Regle("JS-005", ("javascript",), r"""\.query\s*\(\s*(`[^`]*\$\{|"[^"]*"\s*\+|'[^']*'\s*\+)""", "injection_sql", "Critique",
          "Requête SQL construite par concaténation", "Utiliser des requêtes paramétrées (query(\"... WHERE id = ?\", [id]))."),
    Regle("JS-006", ("javascript",), r"[^=!]==[^=]|!=[^=]", "qualite", "Faible",
          "Comparaison avec == au lieu de ===", "Utiliser === et !== (comparaison stricte)."),

    # --- Java ---
    Regle("JV-001", ("java",), r"Runtime\.getRuntime\(\)\.exec\s*\(|new\s+ProcessBuilder\s*\(", "injection_commande", "Critique",
          "Commande système lancée depuis Java", "Valider strictement les arguments et ne jamais passer d'entrée utilisateur brute."),
    Regle("JV-002", ("java",), r"""\.(executeQuery|executeUpdate|execute)\s*\(\s*"[^"]*"\s*\+""", "injection_sql", "Critique",
          "Requête SQL construite par concaténation", "Utiliser PreparedStatement avec des paramètres « ? »."),
    Regle("JV-003", ("java",), r"\bObjectInputStream\b|\.readObject\s*\(", "deserialisation", "Élevé",
          "Désérialisation Java native", "Utiliser un format sûr (JSON) ou filtrer les classes autorisées."),
    Regle("JV-004", ("java",), r"""MessageDigest\.getInstance\(\s*"(MD5|SHA-?1)"\s*\)""", "cryptographie", "Moyen",
          "Algorithme de hachage faible (MD5/SHA-1)", "Utiliser SHA-256, ou BCrypt pour des mots de passe."),
    Regle("JV-005", ("java",), r"\bnew\s+Random\s*\(", "cryptographie", "Faible",
          "Générateur aléatoire non sécurisé", "Utiliser SecureRandom pour toute valeur de sécurité."),
    Regle("JV-006", ("java",), r"catch\s*\([^)]*\)\s*\{\s*\}", "gestion_erreurs", "Faible",
          "Exception ignorée (bloc catch vide)", "Traiter ou journaliser l'exception."),
    Regle("JV-007", ("java",), r"\.printStackTrace\s*\(\s*\)", "gestion_erreurs", "Faible",
          "Affichage de la pile d'erreurs", "Utiliser un logger au lieu de printStackTrace()."),

    # --- PHP ---
    Regle("PHP-001", ("php",), r"(?<![\w>])eval\s*\(", "execution_code", "Critique",
          "Utilisation de eval()", "Supprimer eval() et utiliser une logique explicite."),
    Regle("PHP-002", ("php",), r"\b(system|exec|shell_exec|passthru|popen|proc_open)\s*\(", "injection_commande", "Critique",
          "Commande système lancée depuis PHP", "Utiliser escapeshellarg() et valider strictement les entrées, ou éviter la commande."),
    Regle("PHP-003", ("php",), r"""(mysqli_query|->query|->exec)\s*\(.*(\.\s*\$|"[^"]*\$\w+)""", "injection_sql", "Critique",
          "Requête SQL construite avec une variable", "Utiliser PDO avec des requêtes préparées (prepare + execute)."),
    Regle("PHP-004", ("php",), r"\b(echo|print)\b[^;]*\$_(GET|POST|REQUEST|COOKIE)", "xss", "Élevé",
          "Affichage direct d'une donnée utilisateur", "Échapper avec htmlspecialchars($valeur, ENT_QUOTES, 'UTF-8')."),
    Regle("PHP-005", ("php",), r"\bunserialize\s*\(", "deserialisation", "Élevé",
          "Utilisation de unserialize()", "Utiliser json_decode() pour des données venant de l'extérieur."),
    Regle("PHP-006", ("php",), r"\b(include|require)(_once)?\s*\(?\s*\$", "chemin_fichier", "Critique",
          "Inclusion de fichier contrôlée par une variable", "Utiliser une liste blanche de fichiers autorisés."),
    Regle("PHP-007", ("php",), r"\b(md5|sha1)\s*\(", "cryptographie", "Moyen",
          "Hachage faible (md5/sha1)", "Utiliser password_hash() et password_verify() pour les mots de passe."),

    # --- C et C++ ---
    Regle("C-001", ("c", "cpp"), r"\bgets\s*\(", "memoire", "Critique",
          "Utilisation de gets()", "Utiliser fgets(tampon, sizeof(tampon), stdin)."),
    Regle("C-002", ("c", "cpp"), r"\b(strcpy|strcat|sprintf|vsprintf)\s*\(", "memoire", "Élevé",
          "Copie de chaîne sans limite de taille", "Utiliser strncpy/strncat/snprintf en précisant la taille du tampon."),
    Regle("C-003", ("c", "cpp"), r"""\bscanf\s*\(\s*"[^"]*%s""", "memoire", "Élevé",
          "scanf(\"%s\") sans limite de taille", "Préciser une largeur maximale (ex. : %49s) ou utiliser fgets()."),
    Regle("C-004", ("c", "cpp"), r"(?<![\w.])system\s*\(", "injection_commande", "Critique",
          "Commande système avec system()", "Éviter system() ; utiliser des fonctions dédiées et valider les entrées."),
    Regle("C-005", ("c", "cpp"), r"\bprintf\s*\(\s*[A-Za-z_]\w*\s*\)", "memoire", "Élevé",
          "Chaîne de format contrôlée par une variable", "Écrire printf(\"%s\", texte) au lieu de printf(texte)."),
    Regle("C-006", ("c", "cpp"), r"(?<![\w.])rand\s*\(\s*\)", "cryptographie", "Faible",
          "Générateur aléatoire non sécurisé (rand)", "Utiliser une source aléatoire sécurisée pour toute valeur de sécurité."),
]


def _est_commentaire(ligne, langage):
    texte = ligne.strip()
    debut = LANGAGES[langage].commentaire
    return texte.startswith(debut) or texte.startswith("/*") or texte.startswith("*")


def analyser_regles(code, langage) -> list[Constat]:
    """Applique les règles du langage à chaque ligne. Retourne une liste de constats."""
    regles = [r for r in REGLES if langage in r.langages]
    constats = []
    for numero, ligne in enumerate(code.splitlines(), start=1):
        if not ligne.strip() or _est_commentaire(ligne, langage):
            continue
        for regle in regles:
            if re.search(regle.motif, ligne):
                constats.append({
                    "source": "regle",
                    "regle": regle.identifiant,
                    "ligne": numero,
                    "categorie": regle.categorie,
                    "gravite": regle.gravite,
                    "titre": regle.titre,
                    "explication": CATEGORIES[regle.categorie]["explication"],
                    "correction": regle.correction,
                    "extrait": ligne.strip()[:200],
                })
    return constats
