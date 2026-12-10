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
            return {"ligne": erreur.lineno or 1, "message": erreur.msg}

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
    return {"ligne": ligne, "message": message[:300]}
