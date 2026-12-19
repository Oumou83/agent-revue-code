"""Vérification syntaxique locale, sans exécuter le code soumis."""

import ast
import os
import re
import shutil
import subprocess
import tempfile


OUTILS = {
    "javascript": ("node", ["--check"]),
    "java": ("javac", ["-proc:none"]),
    "php": ("php", ["-l"]),
    "c": ("gcc", ["-fsyntax-only"]),
    "cpp": ("g++", ["-fsyntax-only"]),
}


def conseil_compilation_java(code, nom_fichier, message):
    """Construit une explication d'échec de compilation sans le confondre avec la syntaxe."""
    texte = (
        "La compilation Java de ce fichier seul n'a pas abouti. Le diagnostic indique qu'un symbole, "
        "un package ou une dépendance n'est pas résolu dans ce contexte; il ne prouve pas une erreur "
        "de syntaxe ni une vulnérabilité du code."
    )
    symbole = re.search(r"symbol:\s*(?:class|interface)\s+([A-Za-z_$][\w$]*)", message or "")
    if symbole:
        texte += f" Le symbole non résolu indiqué par javac est « {symbole.group(1)} »."

    fichier = os.path.basename(nom_fichier or "Code.java")
    classes = re.findall(r"\b(?:extends|implements)\s+([A-Z][A-Za-z0-9_$]*)", code or "")
    package_present = re.search(r"(?m)^\s*package\s+[\w.]+\s*;", code or "")
    exemple = None
    if len(set(classes)) == 1 and not package_present and re.fullmatch(r"[A-Za-z_$][\w$]*\.java", fichier):
        dependency = f"{classes[0]}.java"
        if dependency != fichier:
            exemple = f"javac {dependency} {fichier}"

    return {
        "message": texte,
        "correction": exemple,
        "correction_note": (
            "La commande est applicable seulement si Compte.java déclare cette classe et si les sources "
            "partagent le même package et le répertoire courant. Sinon, configurez le classpath ou compilez "
            "depuis le projet. Aucun remplacement du code source n'est justifié par ce diagnostic."
        ),
    }


def verifier_syntaxe(langage, nom_fichier, code):
    """Retourne une erreur de syntaxe si un parseur local adapté est disponible.

    Les autres langages continuent d'être analysés par les règles et le classifieur
    même si leur compilateur ou interpréteur n'est pas installé.
    """
    if langage == "python":
        try:
            ast.parse(code)
            return None
        except SyntaxError as erreur:
            return {"type": "syntaxe", "ligne": erreur.lineno or 1, "message": erreur.msg}

    outil = OUTILS.get(langage)
    if not outil:
        return None
    executable, options = outil
    chemin_outil = shutil.which(executable)
    if not chemin_outil:
        return None

    with tempfile.TemporaryDirectory(prefix="revue_syntaxe_") as dossier:
        nom = os.path.basename(nom_fichier) or f"code{'.cpp' if langage == 'cpp' else ''}"
        chemin = os.path.join(dossier, nom)
        with open(chemin, "w", encoding="utf-8", newline="\n") as fichier:
            fichier.write(code)

        commande = [chemin_outil, *options]
        if langage == "java":
            commande.extend(["-d", dossier])
        commande.append(chemin)
        try:
            resultat = subprocess.run(
                commande, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=20, cwd=dossier,
            )
        except subprocess.TimeoutExpired:
            return None

    if resultat.returncode == 0:
        return None
    sortie = (resultat.stdout + "\n" + resultat.stderr).strip()
    erreurs_syntaxe_java = (
        r"';' expected",
        r"'\)' expected",
        r"'\}' expected",
        r"illegal start of",
        r"reached end of file while parsing",
        r"unclosed string literal",
        r"not a statement",
        r"class, interface, enum, or record expected",
        r"identifier expected",
        r"illegal character",
        r"unclosed comment",
        r"invalid method declaration",
    )
    if langage == "java" and not any(
        re.search(motif, sortie, re.IGNORECASE) for motif in erreurs_syntaxe_java
    ):
        return {"type": "validation_incomplete", **conseil_compilation_java(code, nom, sortie)}

    sortie = sortie.replace(chemin, nom)
    ligne = 1
    for motif in (rf"{re.escape(nom)}:(\d+)", r"\bon line (\d+)\b", r":(\d+):"):
        correspondance = re.search(motif, sortie)
        if correspondance:
            ligne = int(correspondance.group(1))
            break
    lignes_sortie = [ligne_texte.strip() for ligne_texte in sortie.splitlines() if ligne_texte.strip()]
    message = next(
        (ligne_texte for ligne_texte in lignes_sortie if re.search(r"(?i)error|syntax|parse", ligne_texte)),
        lignes_sortie[0] if lignes_sortie else "Erreur de syntaxe",
    )
    return {"type": "syntaxe", "ligne": ligne, "message": message[:300]}
