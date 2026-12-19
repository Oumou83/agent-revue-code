# regles.py
# Cerveau n°1 — partie A : analyse statique par règles.
# Chaque règle reconnaît une construction dangereuse connue et indique la ligne exacte.
# Cette analyse ne lance JAMAIS le code : elle lit seulement le texte.

import re
from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import tempfile
import textwrap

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


def _positions_non_code(code, langage):
    """Marque commentaires et littéraux afin d'éviter les alertes sur du texte inerte."""
    ignorees = bytearray(len(code))
    index = 0
    etat = "code"
    delimiteur = ""
    while index < len(code):
        courant = code[index]
        suivant = code[index + 1] if index + 1 < len(code) else ""
        if etat == "code":
            if courant in ("'", '"', "`"):
                delimiteur = courant
                etat = "chaine"
                ignorees[index] = 1
                if langage == "python" and code.startswith(courant * 3, index):
                    delimiteur = courant * 3
                    ignorees[index:index + 3] = b"\x01" * 3
                    index += 2
            elif courant == "/" and suivant == "/":
                etat = "ligne"
                ignorees[index:index + 2] = b"\x01\x01"
                index += 1
            elif courant == "/" and suivant == "*":
                etat = "bloc"
                ignorees[index:index + 2] = b"\x01\x01"
                index += 1
            elif courant == "#" and langage in {"python", "php"}:
                etat = "ligne"
                ignorees[index] = 1
        elif etat == "chaine":
            ignorees[index] = 1
            if courant == "\\" and index + 1 < len(code):
                ignorees[index + 1] = 1
                index += 1
            elif code.startswith(delimiteur, index):
                ignorees[index:index + len(delimiteur)] = b"\x01" * len(delimiteur)
                index += len(delimiteur) - 1
                etat = "code"
        elif etat == "ligne":
            if courant in "\r\n":
                etat = "code"
            else:
                ignorees[index] = 1
        elif etat == "bloc":
            if courant == "*" and suivant == "/":
                ignorees[index:index + 2] = b"\x01\x01"
                index += 1
                etat = "code"
            else:
                ignorees[index] = 1
        index += 1
    return ignorees


def _detecter_retrait_decouvert_non_persistant(code, langage):
    """Repère un retrait accepté par découvert dont le solde calculé n'est pas enregistré."""
    if langage != "java" or not re.search(r"\bvoid\s+RetirerArgent\s*\(", code, re.IGNORECASE):
        return []
    code = code.replace("\r\n", "\n").replace("\r", "\n")

    condition_solde = re.search(
        r"\bif\s*\(\s*(?:super\.)?getSolde\s*\(\s*\)\s*<\s*(?P<montant>[A-Za-z_$]\w*)\s*\)",
        code,
    )
    if not condition_solde:
        return []
    montant = re.escape(condition_solde.group("montant"))
    if not re.search(
        rf"\bif\s*\(\s*getDecouvert\s*\(\s*\)\s*\+\s*(?:super\.)?getSolde\s*"
        rf"\(\s*\)\s*>=\s*{montant}\s*\)",
        code,
    ):
        return []
    condition_decouvert = re.search(
        rf"(?m)^(?P<indent>[ \t]*)(?P<condition>if\s*\(\s*getDecouvert\s*\(\s*\)\s*\+\s*"
        rf"(?:super\.)?getSolde\s*\(\s*\)\s*>=\s*{montant}\s*\)\s*\{{)[ \t]*$",
        code,
    )
    if not condition_decouvert:
        return []

    calcul = re.search(
        r"(?m)^[ \t]*(?P<ligne>double\s+[A-Za-z_$]\w*\s*=\s*super\.getSolde\s*"
        r"\(\s*\)\s*\+\s*getDecouvert\s*\(\s*\)\s*;)[ \t]*$",
        code,
    )
    if not calcul:
        return []

    suite = code[calcul.end():]
    fin_branche = re.search(r"}\s*else\s*{", suite)
    if not fin_branche:
        return []
    branche = suite[:fin_branche.start()]
    if re.search(r"\b(?:super\.)?setSolde\s*\(", branche):
        return []
    nom_local = re.search(r"\bdouble\s+([A-Za-z_$]\w*)\s*=", calcul.group("ligne")).group(1)
    if re.search(rf"\b{re.escape(nom_local)}\b", branche):
        return []

    ligne = code.count("\n", 0, calcul.start()) + 1
    affichage = re.search(r"(?m)^[ \t]*System\.out\.println\s*\(.*\)\s*;", branche)
    indentation = condition_decouvert.group("indent")
    indentation_interne = indentation + "    "
    correction = (
        f"{indentation}{condition_decouvert.group('condition').strip()}\n"
        f"{indentation_interne}double nouveauSolde = "
        f"super.getSolde() - {condition_solde.group('montant')};\n"
        f"{indentation_interne}super.setSolde(nouveauSolde);"
    )
    if affichage:
        correction += "\n" + indentation_interne + affichage.group(0).strip()
    correction += f"\n{indentation}}}"
    return [{
        "source": "regle",
        "regle": "JAVA-BIZ-001",
        "ligne": ligne,
        "categorie": "retrait_decouvert_non_persistant",
        "gravite": "Élevé",
        "titre": "Retrait accepté sans enregistrer le nouveau solde",
        "explication": (
            "La branche du découvert vérifie que le retrait est autorisé, puis calcule "
            "`super.getSolde() + getDecouvert()` dans une variable locale. Ce calcul ne soustrait pas "
            "le montant retiré et aucun appel à `setSolde()` n'enregistre le résultat dans cette branche. "
            "Le message de succès peut donc être affiché alors que le solde du compte reste inchangé."
        ),
        "correction": correction,
        "extrait": calcul.group("ligne").strip(),
        "partie_problematique": calcul.group("ligne").strip(),
    }]


def inspecter_controleur_ressource_laravel(code):
    """Relève les actions resource déclarées et celles dont le corps est vide."""
    classe = re.search(
        r"\bclass\s+(?P<nom>[A-Za-z_]\w*)\s+extends\s+(?:\\?[\w\\]*Controller)\b",
        code,
    )
    if not classe:
        return None

    actions = ("index", "create", "store", "show", "edit", "update", "destroy")
    noms = "|".join(actions)
    signature = re.compile(
        rf"(?m)^[ \t]*public\s+function\s+(?P<nom>{noms})\s*\([^)]*\)"
        r"(?:\s*:\s*[?\\\w|]+)?\s*\{"
    )
    vides = re.compile(
        rf"(?m)^[ \t]*public\s+function\s+(?P<nom>{noms})\s*\([^)]*\)"
        r"(?:\s*:\s*[?\\\w|]+)?\s*\{"
        r"(?P<corps>(?:[ \t]+|\r?\n|//[^\r\n]*|#[^\r\n]*|/\*[\s\S]*?\*/)*)\}"
    )
    declares = [
        {"nom": correspondance.group("nom"), "debut": correspondance.start(),
         "ligne": code.count("\n", 0, correspondance.start()) + 1}
        for correspondance in signature.finditer(code)
    ]
    vides_liste = [
        {"nom": correspondance.group("nom"), "debut": correspondance.start(),
         "fin": correspondance.end(),
         "ligne": code.count("\n", 0, correspondance.start()) + 1}
        for correspondance in vides.finditer(code)
    ]
    namespace = re.search(r"(?m)^\s*namespace\s+([^;]+);", code)
    if not declares:
        return None
    actions_request = re.findall(
        r"\b(?P<nom>store|update)\s*\(\s*Request\s+\$request\b", code)
    return {
        "classe": classe.group("nom"),
        "namespace": namespace.group(1) if namespace else "",
        "actions": declares,
        "vides": vides_liste,
        "request_importee": bool(re.search(
            r"(?m)^\s*use\s+Illuminate\\Http\\Request\s*;", code)),
        "actions_request": list(dict.fromkeys(actions_request)),
    }


def _masquer_commentaires_et_litteraux_php(code):
    """Masque commentaires et chaînes en gardant les offsets et fins de ligne."""
    resultat = list(code)
    index = 0
    etat = "code"
    while index < len(code):
        courant = code[index]
        suivant = code[index + 1] if index + 1 < len(code) else ""
        if etat == "code":
            if courant in ("'", '"', "`"):
                etat = courant
                resultat[index] = " "
            elif courant == "/" and suivant == "/":
                etat = "line_comment"
                resultat[index:index + 2] = [" ", " "]
                index += 1
            elif courant == "/" and suivant == "*":
                etat = "block_comment"
                resultat[index:index + 2] = [" ", " "]
                index += 1
            elif courant == "#":
                etat = "line_comment"
                resultat[index] = " "
        elif etat in ("'", '"', "`"):
            if courant != "\n" and courant != "\r":
                resultat[index] = " "
            if courant == "\\" and index + 1 < len(code):
                if code[index + 1] not in "\r\n":
                    resultat[index + 1] = " "
                index += 1
            elif courant == etat:
                etat = "code"
        elif etat == "line_comment":
            if courant in "\r\n":
                etat = "code"
            else:
                resultat[index] = " "
        elif etat == "block_comment":
            if courant == "*" and suivant == "/":
                resultat[index:index + 2] = [" ", " "]
                index += 1
                etat = "code"
            elif courant not in "\r\n":
                resultat[index] = " "
        index += 1
    return "".join(resultat)


def _methodes_php(code, noms):
    """Retourne des méthodes PHP bornées par accolades sans compter celles des commentaires."""
    masque = _masquer_commentaires_et_litteraux_php(code)
    motif = re.compile(
        r"(?m)^[ \t]*(?:(?:public|protected|private)\s+)?"
        r"(?:(?:static|final)\s+)*function\s+(?:&\s*)?"
        r"(?P<nom>" + "|".join(map(re.escape, noms)) + r")\s*\("
    )
    methodes = []
    for correspondance in motif.finditer(masque):
        ouverture = masque.find("{", correspondance.end())
        point_virgule = masque.find(";", correspondance.end())
        if ouverture < 0 or 0 <= point_virgule < ouverture:
            continue
        profondeur = 0
        fermeture = None
        for index in range(ouverture, len(masque)):
            if masque[index] == "{":
                profondeur += 1
            elif masque[index] == "}":
                profondeur -= 1
                if profondeur == 0:
                    fermeture = index + 1
                    break
        if fermeture is None:
            continue
        debut = correspondance.start()
        methodes.append({
            "nom": correspondance.group("nom"),
            "debut": debut,
            "ouverture": ouverture,
            "fin": fermeture,
            "ligne_debut": code.count("\n", 0, debut) + 1,
            "ligne_fin": code.count("\n", 0, fermeture) + 1,
            "code": code[debut:fermeture],
            "masque": masque[debut:fermeture],
        })
    return methodes


def _valider_correction_php(correction, methode):
    """Valide la structure d'une méthode générée sans exécuter son contenu."""
    signature = methode["code"][:methode["ouverture"] - methode["debut"] + 1].rstrip()
    if not correction.lstrip().startswith(signature.lstrip()):
        return False, "La signature générée ne correspond pas à la méthode source."
    variables_parametres = re.findall(r"\$[A-Za-z_]\w*", signature)
    if any(variable not in correction for variable in variables_parametres):
        return False, "Un paramètre PHP de la signature source a disparu."
    if not correction.rstrip().endswith("}"):
        return False, "La méthode générée semble tronquée."

    masque = _masquer_commentaires_et_litteraux_php(correction)
    fermetures = {")": "(", "]": "[", "}": "{"}
    pile = []
    for caractere in masque:
        if caractere in "([{":
            pile.append(caractere)
        elif caractere in fermetures:
            if not pile or pile.pop() != fermetures[caractere]:
                return False, "Les délimiteurs PHP générés ne sont pas équilibrés."
    if pile:
        return False, "Les délimiteurs PHP générés ne sont pas équilibrés."

    php = shutil.which("php")
    if php is None:
        return True, (
            "php -l n'est pas disponible : la structure a été vérifiée, "
            "mais la syntaxe PHP n'a pas pu être confirmée par le parseur PHP."
        )

    with tempfile.TemporaryDirectory(prefix="codelens-php-lint-") as dossier:
        fichier = Path(dossier) / "correction.php"
        fichier.write_text(
            "<?php\nclass __CodeLensGeneratedCorrection {\n"
            + correction + "\n}\n",
            encoding="utf-8",
        )
        try:
            resultat = subprocess.run(
                [php, "-l", str(fichier)],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return False, "La vérification de syntaxe PHP a dépassé le délai autorisé."
        except OSError as erreur:
            return False, f"Impossible de lancer php -l : {erreur}"
        if resultat.returncode:
            return False, "La correction générée a échoué à php -l."
    return True, ""


def _correction_update_fichier_php(code, methode):
    """Réordonne l'update à partir des champs et de la redirection visibles dans la méthode."""
    if not re.search(
        r"(?m)^\s*use\s+Illuminate\\Support\\Facades\\Storage\s*;", code
    ):
        return "", ""
    validation = re.search(
        r"\$validated\s*=\s*\$request->validate\(\[(?P<regles>[\s\S]*?)\]\);",
        methode["code"],
    )
    redirection = re.search(
        r"return\s+redirect\(\)->route\([\s\S]*?;", methode["code"]
    )
    signature = methode["code"][:methode["ouverture"] - methode["debut"] + 1].rstrip()
    if not validation or not redirection or not signature:
        return "", ""
    regles = textwrap.dedent(validation.group("regles")).strip()
    retour = textwrap.dedent(redirection.group(0)).strip()
    indentation = re.match(r"[ \t]*", methode["code"]).group(0)
    interieur = indentation + "    "
    lignes = [
        signature,
        f"{interieur}$depense = Depense::findOrFail($id);",
        f"{interieur}$validated = $request->validate([",
        *[interieur + "    " + ligne if ligne else "" for ligne in regles.splitlines()],
        f"{interieur}]);",
        f"{interieur}$ancienFichier = $depense->fichier_pdf;",
        f"{interieur}$nouveauFichier = null;",
        f"{interieur}if ($request->hasFile('fichier_pdf')) {{",
        f"{interieur}    $nouveauFichier = $request->file('fichier_pdf')",
        f"{interieur}        ->store('depenses_pdfs', 'public');",
        f"{interieur}    if (!$nouveauFichier) {{",
        f"{interieur}        throw new \\RuntimeException(",
        f"{interieur}            'Le nouveau fichier n’a pas pu être enregistré.');",
        f"{interieur}    }}",
        f"{interieur}    $validated['fichier_pdf'] = $nouveauFichier;",
        f"{interieur}}}",
        "",
        f"{interieur}try {{",
        f"{interieur}    if (!$depense->update($validated)) {{",
        f"{interieur}        throw new \\RuntimeException(",
        f"{interieur}            'La mise à jour de la dépense a échoué.');",
        f"{interieur}    }}",
        f"{interieur}}} catch (\\Throwable $erreur) {{",
        f"{interieur}    if ($nouveauFichier) {{",
        f"{interieur}        try {{",
        f"{interieur}            if (Storage::disk('public')->exists($nouveauFichier)",
        f"{interieur}                && !Storage::disk('public')->delete($nouveauFichier)) {{",
        f"{interieur}                report(new \\RuntimeException(",
        f"{interieur}                    'Le nouveau fichier temporaire n’a pas pu être nettoyé.'));",
        f"{interieur}            }}",
        f"{interieur}        }} catch (\\Throwable $erreurNettoyage) {{",
        f"{interieur}            report($erreurNettoyage);",
        f"{interieur}        }}",
        f"{interieur}    }}",
        f"{interieur}    throw $erreur;",
        f"{interieur}}}",
        "",
        f"{interieur}if ($nouveauFichier && $ancienFichier",
        f"{interieur}    && $nouveauFichier !== $ancienFichier) {{",
        f"{interieur}    try {{",
        f"{interieur}        if (Storage::disk('public')->exists($ancienFichier)",
        f"{interieur}            && !Storage::disk('public')->delete($ancienFichier)) {{",
        f"{interieur}            throw new \\RuntimeException(",
        f"{interieur}                'La mise à jour est enregistrée, mais l’ancienne pièce jointe n’a pas pu être supprimée.');",
        f"{interieur}        }}",
        f"{interieur}    }} catch (\\Throwable $erreurNettoyage) {{",
        f"{interieur}        throw new \\RuntimeException(",
        f"{interieur}            'La mise à jour est enregistrée, mais le nettoyage de l’ancienne pièce jointe a échoué; elle peut rester orpheline.',",
        f"{interieur}            0,",
        f"{interieur}            $erreurNettoyage",
        f"{interieur}        );",
        f"{interieur}    }}",
        f"{interieur}}}",
        "",
        *[interieur + ligne if ligne else "" for ligne in retour.splitlines()],
        indentation + "}",
    ]
    correction = "\n".join(lignes)
    valide, validation_note = _valider_correction_php(correction, methode)
    return (correction if valide else "", validation_note)


def _correction_destroy_fichier_php(methode):
    """Supprime la ligne métier avant le fichier et signale un échec du stockage."""
    match_delete = re.search(
        r"\$depense->delete\s*\(\s*\)\s*;", methode["code"]
    )
    match_redirection = re.search(
        r"return\s+redirect\(\)->route\([\s\S]*?;", methode["code"]
    )
    if not match_delete or not match_redirection:
        return "", ""
    signature = methode["code"][:methode["ouverture"] - methode["debut"] + 1].rstrip()
    if not signature:
        return "", ""
    indentation = re.match(r"[ \t]*", methode["code"]).group(0)
    interieur = indentation + "    "
    retour = textwrap.dedent(match_redirection.group(0)).strip()
    lignes = [
        signature,
        f"{interieur}$depense = Depense::findOrFail($id);",
        f"{interieur}$fichier = $depense->fichier_pdf;",
        f"{interieur}if (!$depense->delete()) {{",
        f"{interieur}    throw new \\RuntimeException(",
        f"{interieur}        'La dépense n’a pas pu être supprimée; le fichier a été conservé.');",
        f"{interieur}}}",
        "",
        f"{interieur}try {{",
        f"{interieur}    if ($fichier && Storage::disk('public')->exists($fichier)",
        f"{interieur}        && !Storage::disk('public')->delete($fichier)) {{",
        f"{interieur}        throw new \\RuntimeException(",
        f"{interieur}            'La dépense est supprimée en base, mais la pièce jointe n’a pas pu être supprimée.');",
        f"{interieur}    }}",
        f"{interieur}}} catch (\\Throwable $erreur) {{",
        f"{interieur}    throw new \\RuntimeException(",
        f"{interieur}        'La dépense est supprimée en base, mais le nettoyage du fichier a échoué; il peut rester orphelin.',",
        f"{interieur}        0,",
        f"{interieur}        $erreur",
        f"{interieur}    );",
        f"{interieur}}}",
        "",
        *[interieur + ligne if ligne else "" for ligne in retour.splitlines()],
        indentation + "}",
    ]
    correction = "\n".join(lignes)
    valide, validation_note = _valider_correction_php(correction, methode)
    return (correction if valide else "", validation_note)


def _detecter_ordre_fichier_laravel(code, langage):
    if langage != "php":
        return []
    classe = re.search(r"\bclass\s+(?P<nom>[A-Za-z_]\w*)", code)
    if not classe or not re.search(
        r"(?m)^\s*use\s+App\\Models\\Depense\s*;", code
    ):
        return []

    constats = []
    for methode in _methodes_php(code, ("update", "destroy")):
        bloc = methode["code"]
        masque = methode["masque"]
        suppression_fichier = re.search(
            r"Storage\s*::\s*disk\s*\([^)]*\)"
            r"\s*->\s*delete\s*\(\s*\$depense->fichier_pdf\s*\)",
            masque,
        )
        if not suppression_fichier:
            continue
        suppression_ligne = bloc.splitlines()
        index_ligne = masque.count("\n", 0, suppression_fichier.start())
        if index_ligne >= len(suppression_ligne):
            continue
        preuve = suppression_ligne[index_ligne].strip()
        if methode["nom"] == "update":
            upload = re.search(r"->\s*store\s*\(", masque)
            persistence = re.search(
                r"\$depense\s*->\s*(?:update|save)\s*\(", masque
            )
            if not upload or not persistence or not (
                suppression_fichier.start() < upload.start() < persistence.start()
            ):
                continue
            correction, correction_note = _correction_update_fichier_php(code, methode)
            titre = "Ancienne pièce jointe supprimée avant la sauvegarde du remplacement"
            explication = (
                "Dans `update()`, le contrôleur efface d’abord le fichier déjà référencé, puis "
                "enregistre le nouveau fichier et met à jour la ligne `Depense`. L’opération de stockage "
                "et la modification SQL ne sont pas atomiques; l’ordre actuel détruit l’ancienne pièce "
                "jointe avant de savoir si le remplacement et l’écriture en base aboutiront."
            )
            cause = (
                "L’appel `Storage::disk('public')->delete(...)` précède le nouvel `store(...)` et "
                "`$depense->update($validated)` dans la même méthode."
            )
            risque = (
                "Si l’enregistrement du nouveau fichier ou la mise à jour en base échoue après la "
                "suppression, la dépense peut continuer à référencer un fichier absent. Le code n’établit "
                "pas que cet échec se produit, mais l’ordre permet cette perte de pièce jointe."
            )
            solution = (
                "Conserver l’ancien chemin, vérifier l’enregistrement du nouveau fichier et l’écriture SQL, "
                "puis supprimer l’ancien seulement après la réussite SQL. Si SQL échoue, tenter de nettoyer "
                "le nouveau fichier et journaliser un échec de nettoyage; si la suppression de l’ancien échoue "
                "après SQL, signaler que la mise à jour est déjà persistée et que l’ancien fichier peut rester "
                "orphelin. Ces opérations sur stockage et base ne sont pas atomiques."
            )
        else:
            suppression_ligne_db = re.search(r"\$depense\s*->\s*delete\s*\(\s*\)", masque)
            if not suppression_ligne_db or suppression_fichier.start() > suppression_ligne_db.start():
                continue
            correction, correction_note = _correction_destroy_fichier_php(methode)
            titre = "Pièce jointe supprimée avant la suppression de la dépense en base"
            explication = (
                "Dans `destroy()`, le fichier public est supprimé avant l’appel `$depense->delete()`. "
                "Le stockage et la base de données étant deux ressources distinctes, la suppression "
                "du fichier ne peut pas être annulée automatiquement si l’opération SQL échoue."
            )
            cause = (
                "Le chemin est effacé par `Storage` avant que la suppression du modèle soit tentée."
            )
            risque = (
                "Si la suppression de la ligne échoue, l’enregistrement de dépense peut rester présent "
                "alors que sa pièce jointe a disparu. Le code ne prouve pas qu’une erreur SQL survient, "
                "mais la séquence rend cet état partiel possible."
            )
            solution = (
                "Mémoriser le chemin et vérifier la suppression SQL avant d’effacer le fichier. Si SQL échoue, "
                "conserver la pièce jointe; si SQL réussit mais que le stockage échoue, signaler que la dépense "
                "est déjà supprimée et que le fichier peut rester orphelin. Les deux opérations ne sont pas "
                "atomiques."
            )
        constats.append({
            "source": "regle",
            "regle": "PHP-LARAVEL-FILE-LIFECYCLE-001",
            "ligne": code.count("\n", 0, methode["debut"] + suppression_fichier.start()) + 1,
            "ligne_debut": methode["ligne_debut"],
            "ligne_fin": methode["ligne_fin"],
            "categorie": "coherence_donnees",
            "gravite": "Moyen",
            "titre": titre,
            "explication": explication,
            "cause": cause,
            "risque": risque,
            "correction": correction,
            "solution": solution,
            "correction_note": correction_note,
            "extrait": bloc,
            "partie_problematique": preuve,
            "methode": methode["nom"],
        })
    return constats


def _detecter_controleur_ressource_laravel_incomplet(code, langage):
    if langage != "php":
        return []
    analyse = inspecter_controleur_ressource_laravel(code)
    if not analyse:
        return []
    vides = analyse["vides"]
    actions = analyse["actions"]
    if len(vides) < 3 or len(vides) / len(actions) < 0.6:
        return []

    intentions = {
        "index": "lister les ressources",
        "create": "afficher le formulaire de création",
        "store": "valider et enregistrer une nouvelle ressource",
        "show": "charger et afficher une ressource",
        "edit": "afficher son formulaire de modification",
        "update": "valider et enregistrer les changements",
        "destroy": "supprimer la ressource",
    }
    corrections = {
        "index": "Charger la collection autorisée et retourner la vue de liste prévue par le projet.",
        "create": "Retourner la vue de création utilisée par le projet.",
        "store": (
            "Valider une liste explicite de champs, vérifier l'autorisation, créer la ressource "
            "avec le modèle du projet, puis retourner une redirection."
        ),
        "show": (
            "Charger la ressource demandée dans le périmètre autorisé, puis retourner la vue "
            "de consultation prévue par le projet."
        ),
        "edit": (
            "Charger la ressource demandée dans le périmètre autorisé et retourner la vue "
            "de modification prévue par le projet."
        ),
        "update": (
            "Valider une liste explicite de champs, charger et autoriser la ressource, persister "
            "les changements avec le modèle du projet, puis retourner une redirection."
        ),
        "destroy": (
            "Charger et autoriser la ressource demandée avant de la supprimer, puis retourner "
            "une redirection cohérente."
        ),
    }
    constats = []
    for action in vides:
        nom = action["nom"]
        extrait = code[action["debut"]:action["fin"]]
        commentaire = re.search(r"//[^\r\n]*|#[^\r\n]*|/\*[\s\S]*?\*/", extrait)
        constats.append({
            "source": "regle",
            "regle": "PHP-LARAVEL-RESOURCE-001",
            "ligne": action["ligne"],
            "categorie": "controleur_ressource_incomplet",
            "gravite": "Moyen",
            "titre": f"Action `{nom}()` du contrôleur Laravel non implémentée",
            "explication": (
                f"`{analyse['classe']}::{nom}()` est une action Laravel resource destinée à "
                f"{intentions[nom]}, mais son corps ne contient qu'un commentaire. "
                "Le nom de l'action indique son rôle conventionnel; il ne prouve pas qu'une opération "
                "est réalisée."
            ),
            "correction": corrections[nom],
            "extrait": extrait,
            "partie_problematique": commentaire.group(0) if commentaire else "",
            "methode": nom,
        })
    return constats


def analyser_regles(code, langage) -> list[Constat]:
    """Applique les règles du langage à chaque ligne. Retourne une liste de constats."""
    code = code.replace("\r\n", "\n").replace("\r", "\n")
    positions_non_code = _positions_non_code(code, langage)
    regles = [r for r in REGLES if langage in r.langages]
    constats = []
    decalage = 0
    for numero, ligne in enumerate(code.splitlines(), start=1):
        if not ligne.strip() or _est_commentaire(ligne, langage):
            decalage += len(ligne) + 1
            continue
        for regle in regles:
            for correspondance in re.finditer(regle.motif, ligne):
                if positions_non_code[decalage + correspondance.start()]:
                    continue
                partie = correspondance.group(0)
                if regle.categorie == "secret_en_clair":
                    nom_secret = re.search(
                        r"(?i)\b[\w]*(?:password|passwd|pwd|mot_de_passe|motdepasse|"
                        r"secret|api_?key|token)\w*\b",
                        ligne,
                    )
                    if nom_secret:
                        partie = nom_secret.group(0)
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
                    "partie_problematique": partie,
                })
        decalage += len(ligne) + 1
    constats.extend(_detecter_retrait_decouvert_non_persistant(code, langage))
    constats.extend(_detecter_controleur_ressource_laravel_incomplet(code, langage))
    constats.extend(_detecter_ordre_fichier_laravel(code, langage))
    return constats
