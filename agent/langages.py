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
    image: str             # image Docker (environnement isolé) utilisée pour ce langage
    fichier_defaut: str    # nom donné au code collé sans nom de fichier
    syntaxe: str           # commande de vérification de syntaxe ({fichier} = fichier analysé)
    tests: str             # commande d'exécution des tests ({tests} = fichiers de tests)
    commentaire: str       # début d'un commentaire sur une ligne
    indices: tuple         # (expression régulière, poids) pour reconnaître le langage


LANGAGES = {
    "python": Langage(
        "python", "Python", (".py",), "agent-revue/python", "mon_code.py",
        "python -m py_compile {fichier}",
        "python -m pytest -q -p no:cacheprovider",
        "#",
        ((r"^\s*def \w+\(.*\)\s*(->.*)?:\s*$", 4), (r"^\s*def \w+\s*\(", 4), (r"^\s*(from \w[\w.]* )?import \w", 2),
         (r"^\s*class \w+(\(.*\))?:\s*$", 4), (r"\bself\.", 2), (r"\bprint\(", 1),
         (r"^\s*(if|for|while|elif|else|try|except)\b.*:\s*$", 2), (r"\bNone\b|\bTrue\b|\bFalse\b", 1)),
    ),
    "javascript": Langage(
        "javascript", "JavaScript", (".js", ".mjs", ".cjs"), "agent-revue/javascript", "mon_code.js",
        "node --check {fichier}",
        "node --test --test-reporter=tap",
        "//",
        ((r"\bfunction\s+\w+\s*\(", 3), (r"\b(const|let)\s+\w+\s*=", 3), (r"=>", 2),
         (r"\bconsole\.log\(", 3), (r"\brequire\(['\"]", 3), (r"\bmodule\.exports\b", 4),
         (r"\bdocument\.", 3), (r"===|!==", 2), (r"\bvar\s+\w+\s*=", 1)),
    ),
    "java": Langage(
        "java", "Java", (".java",), "agent-revue/java", "MonCode.java",
        "javac -d /tmp/out {fichier}",
        "javac -cp /opt/junit.jar -d /tmp/out *.java && "
        "java -jar /opt/junit.jar execute --class-path /tmp/out --scan-class-path --disable-banner",
        "//",
        ((r"\bpublic\s+(final\s+)?class\s+\w+", 5), (r"\bpublic\s+static\s+void\s+main\s*\(", 5),
         (r"\bSystem\.out\.print", 4), (r"^\s*import\s+java\.", 5), (r"\b(private|public|protected)\s+[\w<>\[\]]+\s+\w+\s*\(", 3),
         (r"\bString\[\]", 2), (r"\bnew\s+\w+\s*\(", 1)),
    ),
    "php": Langage(
        "php", "PHP", (".php",), "agent-revue/php", "mon_code.php",
        "php -l {fichier}",
        "php /opt/phpunit.phar --do-not-cache-result --colors=never .",
        "//",
        ((r"<\?php", 10), (r"\$\w+\s*=", 3), (r"\becho\s", 2), (r"\$_(GET|POST|REQUEST|SERVER)\b", 5),
         (r"\$this->", 4), (r"\bfunction\s+\w+\s*\(\s*\$", 4)),
    ),
    "c": Langage(
        "c", "C", (".c", ".h"), "agent-revue/c-cpp", "mon_code.c",
        "gcc -fsyntax-only {fichier}",
        "gcc -DTEST -o /tmp/programme_tests {tests} -lm && /tmp/programme_tests",
        "//",
        ((r"#include\s*<(stdio|stdlib|string)\.h>", 5), (r"\bprintf\s*\(", 2), (r"\bint\s+main\s*\(", 3),
         (r"\b(malloc|free|scanf|strcpy)\s*\(", 3), (r"\bchar\s*\*?\s*\w+\s*\[", 2)),
    ),
    "cpp": Langage(
        "cpp", "C++", (".cpp", ".cc", ".cxx", ".hpp"), "agent-revue/c-cpp", "mon_code.cpp",
        "g++ -fsyntax-only {fichier}",
        "g++ -DTEST -o /tmp/programme_tests {tests} && /tmp/programme_tests",
        "//",
        ((r"#include\s*<(iostream|vector|string|map|memory)>", 6), (r"\bstd::", 5), (r"\busing\s+namespace\s+std\b", 6),
         (r"\bcout\s*<<|\bcin\s*>>", 5), (r"\bclass\s+\w+\s*\{", 2), (r"\bpublic:|\bprivate:", 3)),
    ),
}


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

    meilleur = max(scores, key=scores.get)
    return meilleur if scores[meilleur] >= 4 else None


def deduire_nom(code_langage, code, tests=None):
    """Choisit un nom de fichier quand le développeur colle son code sans le nommer.
    - Java : le fichier doit porter le nom de la classe publique (règle du langage).
    - Si des tests sont fournis : on reprend le nom que les tests importent
      (ex. : « from calculs import ... » -> calculs.py), sinon les tests ne trouveraient pas le code.
    - Sinon : un nom neutre (mon_code.py, mon_code.js...)."""
    import sys
    if code_langage == "java":
        classe = re.search(r"\bpublic\s+(?:final\s+|abstract\s+)*(?:class|interface|enum|record)\s+(\w+)", code)
        if classe:
            return classe.group(1) + ".java"
    textes_tests = "\n".join((tests or {}).values())
    noms_tests = {os.path.splitext(os.path.basename(n))[0] for n in (tests or {})}
    if textes_tests:
        if code_langage == "python":
            standard = set(getattr(sys, "stdlib_module_names", ())) | {"pytest", "unittest", "hypothesis"}
            for module in re.findall(r"^\s*(?:from\s+(\w+)\s+import|import\s+(\w+))", textes_tests, re.M):
                nom = module[0] or module[1]
                if nom not in standard and nom not in noms_tests:
                    return nom + ".py"
        elif code_langage == "javascript":
            trouve = re.search(r"""(?:require\(|from\s+)['"]\./([\w.-]+?)(\.[cm]?js)?['"]""", textes_tests)
            if trouve:
                return trouve.group(1) + (trouve.group(2) or ".js")
        elif code_langage in ("c", "cpp"):
            trouve = re.search(r'#include\s+"([\w.-]+\.(?:c|cc|cpp|cxx))"', textes_tests)
            if trouve:
                return trouve.group(1)
        elif code_langage == "php":
            trouve = re.search(r"""(?:require|include)(?:_once)?[^'"]*['"](?:/)?([\w.-]+\.php)['"]""", textes_tests)
            if trouve:
                return trouve.group(1)
    return LANGAGES[code_langage].fichier_defaut


def nom_par_defaut(code_langage):
    return LANGAGES[code_langage].fichier_defaut
