# langages.py
# Registre des langages pris en charge et détection automatique du langage.
# Pour ajouter un langage : ajouter une entrée dans LANGAGES (voir le guide, annexe).

import os
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Langage:
    code: str              # identifiant interne (ex. : "python")
    nom: str               # nom affiché (ex. : "Python")
    extensions: tuple      # extensions de fichiers reconnues
    fichier_defaut: str    # nom donné au code collé sans nom de fichier
    commentaire: str       # début d'un commentaire sur une ligne
    indices: tuple         # (expression régulière, poids) pour reconnaître le langage


LANGAGES = {
    "python": Langage(
        "python", "Python", (".py",), "extrait_python.py",
        "#",
        ((r"^\s*def \w+\(.*\)\s*(->.*)?:\s*$", 4), (r"^\s*def \w+\s*\(", 4), (r"^\s*(from \w[\w.]* )?import \w", 2),
         (r"^\s*class \w+(\(.*\))?:\s*$", 4), (r"\bself\.", 2), (r"\bprint\(", 1),
         (r"^\s*(if|for|while|elif|else|try|except)\b.*:\s*$", 2), (r"\bNone\b|\bTrue\b|\bFalse\b", 1),
         (r"\bprint\s*\(", 2)),
    ),
    "javascript": Langage(
        "javascript", "JavaScript", (".js", ".mjs", ".cjs"), "extrait_javascript.js",
        "//",
        ((r"\bfunction\s+\w+\s*\(", 3), (r"\b(const|let)\s+\w+\s*=", 3), (r"=>", 2),
         (r"\bconsole\.log\(", 3), (r"\brequire\(['\"]", 3), (r"\bmodule\.exports\b", 4),
         (r"\bdocument\.", 3), (r"===|!==", 2), (r"\bvar\s+\w+\s*=", 1)),
    ),
    "java": Langage(
        "java", "Java", (".java",), "Extrait.java",
        "//",
        ((r"\bpublic\s+(final\s+)?class\s+\w+", 5), (r"\bpublic\s+static\s+void\s+main\s*\(", 5),
         (r"\bSystem\.out\.print", 4), (r"^\s*import\s+java\.", 5), (r"\b(private|public|protected)\s+[\w<>\[\]]+\s+\w+\s*\(", 3),
         (r"\bString\[\]", 2), (r"\bnew\s+\w+\s*\(", 1)),
    ),
    "php": Langage(
        "php", "PHP", (".php",), "extrait_php.php",
        "//",
        ((r"<\?php", 10), (r"\$\w+\s*=", 3), (r"\becho\s", 2), (r"\$_(GET|POST|REQUEST|SERVER)\b", 5),
         (r"\$this->", 4), (r"\bfunction\s+\w+\s*\(\s*\$", 4)),
    ),
    "c": Langage(
        "c", "C", (".c", ".h"), "extrait_c.c",
        "//",
        ((r"#include\s*<(stdio|stdlib|string)\.h>", 5), (r"\bprintf\s*\(", 2), (r"\bint\s+main\s*\(", 3),
         (r"\b(malloc|free|scanf|strcpy)\s*\(", 3), (r"\bchar\s*\*?\s*\w+\s*\[", 2)),
    ),
    "cpp": Langage(
        "cpp", "C++", (".cpp", ".cc", ".cxx", ".hpp"), "extrait_cpp.cpp",
        "//",
        ((r"#include\s*<(iostream|vector|string|map|memory)>", 6), (r"\bstd::", 5), (r"\busing\s+namespace\s+std\b", 6),
         (r"\bcout\s*<<|\bcin\s*>>", 5), (r"\bclass\s+\w+\s*\{", 2), (r"\bpublic:|\bprivate:", 3)),
    ),
}

_INDICES_CODE = (
    r"(?m)^\s*(?:async\s+)?(?:def|class|function|import|from|return|const|let|var|"
    r"public|private|protected|namespace|using|echo|include)\b",
    r"<\?php|#include\b|=>|===|!==|->|::|&&|\|\||[{};]",
    r"(?m)^\s*[$A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\s*(?:=(?!=)|\+=|-=|\*=|/=)\s*\S",
    r"\b(?:print|printf|console\.log|System\.out\.print)\s*\(",
)


def langage_depuis_nom(nom_fichier):
    """Retourne le code du langage d'après l'extension du fichier (ou None)."""
    if not nom_fichier:
        return None
    extension = os.path.splitext(nom_fichier.lower())[1]
    for langage in LANGAGES.values():
        if extension in langage.extensions:
            return langage.code
    return None


def detecter_langage(code, nom_fichier=None):
    """Détecte le langage : d'abord par l'extension, sinon par des indices dans le code.
    Retourne le code du langage, ou None si le langage n'est pas reconnu."""
    par_extension = langage_depuis_nom(nom_fichier)
    if par_extension:
        return par_extension

    scores = {}
    for langage in LANGAGES.values():
        score = 0
        for motif, poids in langage.indices:
            score += poids * min(len(re.findall(motif, code, re.MULTILINE)), 3)
        scores[langage.code] = score

    # Le C++ contient souvent des éléments de C : il l'emporte s'il a des marqueurs propres
    if scores["cpp"] >= 5 and scores["cpp"] >= scores["c"] - 3:
        scores["c"] = 0

    classement = sorted(scores.items(), key=lambda element: element[1], reverse=True)
    meilleur, score = classement[0]
    score_suivant = classement[1][1]
    return meilleur if score >= 2 and score > score_suivant else None


def ressemble_a_du_code(texte):
    """Repère les extraits plausibles sans traiter une question en prose comme du code."""
    texte = str(texte or "").strip()
    return bool(texte and any(re.search(motif, texte) for motif in _INDICES_CODE))


def deduire_nom(code_langage, code):
    """Construit un nom de fichier parlant quand le code est collé sans nom."""
    if code_langage == "java":
        classe = re.search(r"\bpublic\s+(?:final\s+|abstract\s+)*(?:class|interface|enum|record)\s+(\w+)", code)
        if classe:
            return classe.group(1) + ".java"
    if code_langage == "php":
        classe = re.search(
            r"(?m)^\s*(?:(?:abstract|final)\s+)*class\s+([A-Za-z_]\w*)",
            code,
        )
        if classe:
            return classe.group(1) + ".php"
    motifs = {
        "python": r"^\s*(?:async\s+)?def\s+([A-Za-z_]\w*)\s*\(",
        "javascript": r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(",
        "php": r"^\s*(?:public\s+|protected\s+|private\s+|static\s+|final\s+)*function\s+([A-Za-z_]\w*)\s*\(",
    }
    motif = motifs.get(code_langage)
    if motif:
        symbole = re.search(motif, code, re.MULTILINE)
        if symbole:
            extension = LANGAGES[code_langage].extensions[0]
            return symbole.group(1) + extension
    return LANGAGES[code_langage].fichier_defaut


def nom_par_defaut(code_langage):
    return LANGAGES[code_langage].fichier_defaut
