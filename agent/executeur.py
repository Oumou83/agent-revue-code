# executeur.py
# Exécution du code dans des ENVIRONNEMENTS ISOLÉS (conteneurs Docker), un par langage.
# Le code n'est JAMAIS exécuté sur le serveur principal. Chaque exécution :
#   - n'a pas accès à Internet (--network none) ;
#   - a une mémoire, un processeur et un nombre de processus limités ;
#   - a un système de fichiers en lecture seule (sauf un petit dossier /tmp temporaire) ;
#   - tourne avec un utilisateur sans droits (nobody) ;
#   - est arrêtée au bout de DELAI_MAX secondes.

import ast
import os
import re
import shutil
import subprocess
import tempfile
import uuid

from agent.langages import LANGAGES

DELAI_MAX = 60          # secondes
MEMOIRE = "512m"
PROCESSEUR = "1"
MAX_PROCESSUS = "128"

_etat = {}


def docker_disponible():
    """Vrai si Docker est installé et démarré (résultat mémorisé)."""
    if "docker" not in _etat:
        try:
            ok = subprocess.run(["docker", "info"], capture_output=True, timeout=10).returncode == 0
        except Exception:
            ok = False
        _etat["docker"] = ok
    return _etat["docker"]


def image_disponible(image):
    try:
        return subprocess.run(["docker", "image", "inspect", image], capture_output=True, timeout=10).returncode == 0
    except Exception:
        return False


def _executer(langage, fichiers, commande):
    """Copie les fichiers dans un dossier temporaire et lance la commande dans le conteneur.
    Retourne (code_retour, sortie)."""
    image = LANGAGES[langage].image
    dossier = tempfile.mkdtemp(prefix="analyse_")
    nom_conteneur = f"analyse-{uuid.uuid4().hex[:12]}"
    try:
        os.chmod(dossier, 0o755)
        for nom, contenu in fichiers.items():
            chemin = os.path.join(dossier, os.path.basename(nom))
            with open(chemin, "w", encoding="utf-8", newline="\n") as f:
                f.write(contenu)
            os.chmod(chemin, 0o644)

        script = f"mkdir -p /tmp/w /tmp/out && cp -r /code/. /tmp/w/ && cd /tmp/w && {commande}"
        cmd = [
            "docker", "run", "--rm", "--name", nom_conteneur,
            "--network", "none", "--memory", MEMOIRE, "--cpus", PROCESSEUR,
            "--pids-limit", MAX_PROCESSUS, "--read-only",
            "--tmpfs", "/tmp:rw,exec,size=128m", "--user", "65534:65534",
            "--security-opt", "no-new-privileges", "-e", "HOME=/tmp",
            "-v", f"{dossier}:/code:ro", image, "sh", "-c", script,
        ]
        try:
            resultat = subprocess.run(cmd, capture_output=True, text=True, timeout=DELAI_MAX,
                                      encoding="utf-8", errors="replace")
            return resultat.returncode, (resultat.stdout + resultat.stderr)
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "kill", nom_conteneur], capture_output=True)
            return 124, f"Temps limite dépassé ({DELAI_MAX} secondes)."
    finally:
        shutil.rmtree(dossier, ignore_errors=True)


def environnement_pret(langage):
    """Indique si l'environnement isolé du langage peut être utilisé, et sinon pourquoi."""
    if not docker_disponible():
        return False, "Environnement isolé indisponible (Docker n'est pas démarré)."
    if not image_disponible(LANGAGES[langage].image):
        return False, f"Environnement {LANGAGES[langage].nom} non installé (image {LANGAGES[langage].image} absente)."
    return True, ""


# ---------------------------------------------------------------- syntaxe
def verifier_syntaxe(langage, nom_fichier, code):
    """Retourne None si la syntaxe est correcte, sinon {"ligne": n, "message": "..."}.
    Python : vérification locale sûre (le code n'est pas exécuté).
    Autres langages : compilation/vérification dans le conteneur du langage."""
    if langage == "python":
        try:
            ast.parse(code)
            return None
        except SyntaxError as erreur:
            return {"ligne": erreur.lineno or 1, "message": f"{erreur.msg}"}

    pret, _ = environnement_pret(langage)
    if not pret:
        return None   # impossible de vérifier : on ne signale rien
    commande = LANGAGES[langage].syntaxe.format(fichier=os.path.basename(nom_fichier))
    code_retour, sortie = _executer(langage, {nom_fichier: code}, commande)
    if code_retour == 0:
        return None
    if code_retour == 124:
        return None
    ligne = 1
    trouve = re.search(rf"{re.escape(os.path.basename(nom_fichier))}[:(](\d+)", sortie) or \
        re.search(r"on line (\d+)", sortie) or re.search(r":(\d+)\b", sortie)
    if trouve:
        ligne = int(trouve.group(1))
    lignes = [l.strip() for l in sortie.splitlines() if l.strip()]
    message = next((l for l in lignes if re.search(r"(?i)syntax ?error|parse error|error:", l)),
                   next((l for l in lignes if "error" in l.lower()), lignes[0] if lignes else "Erreur de syntaxe"))
    return {"ligne": ligne, "message": message[:300]}


# ---------------------------------------------------------------- tests
def _compter(motif, texte):
    return sum(int(n) for n in re.findall(motif, texte))


def _lire_resultats(langage, code_retour, sortie):
    """Lit le nombre de tests réussis / échoués selon l'outil de test du langage."""
    if langage == "python":
        reussis = _compter(r"(\d+) passed", sortie)
        echoues = _compter(r"(\d+) failed", sortie) + _compter(r"(\d+) errors?\b", sortie)
        ignores = _compter(r"(\d+) skipped", sortie)
    elif langage == "javascript":
        passes = re.findall(r"^# pass (\d+)", sortie, re.M)
        echecs = re.findall(r"^# fail (\d+)", sortie, re.M)
        reussis = int(passes[-1]) if passes else 0
        echoues = int(echecs[-1]) if echecs else 0
        ignores = sum(int(x[-1]) for x in (re.findall(r"^# skipped (\d+)", sortie, re.M),
                                           re.findall(r"^# todo (\d+)", sortie, re.M)) if x)
    elif langage == "java":
        reussis = _compter(r"\[\s*(\d+) tests successful\s*\]", sortie)
        echoues = _compter(r"\[\s*(\d+) tests failed\s*\]", sortie)
        ignores = _compter(r"\[\s*(\d+) tests skipped\s*\]", sortie) + _compter(r"\[\s*(\d+) tests aborted\s*\]", sortie)
    elif langage == "php":
        ok = re.search(r"OK \((\d+) tests?", sortie)
        if ok:
            reussis, echoues, ignores = int(ok.group(1)), 0, 0
        else:
            total = _compter(r"Tests: (\d+)", sortie)
            echoues = _compter(r"Failures: (\d+)", sortie) + _compter(r"Errors: (\d+)", sortie)
            ignores = _compter(r"Skipped: (\d+)", sortie) + _compter(r"Incomplete: (\d+)", sortie)
            reussis = max(total - echoues - ignores, 0)
    else:  # C / C++ : convention [OK] / [ECHEC] dans la sortie du programme de tests
        reussis = len(re.findall(r"^\[OK\]", sortie, re.M))
        echoues = len(re.findall(r"^\[ECHEC\]", sortie, re.M))
        ignores = 0
        if reussis == echoues == 0:
            reussis, echoues = (1, 0) if code_retour == 0 else (0, 1)

    if code_retour != 0 and echoues == 0 and reussis == 0:
        echoues = 1   # erreur de compilation ou plantage : on le compte comme un échec
    return reussis, echoues, ignores


def executer_tests(langage, nom_fichier, code, tests):
    """Exécute les tests fournis ({nom: contenu}) avec l'outil adapté au langage.
    Retourne un dictionnaire : statut, réussis, échoués, non exécutés, message, sortie."""
    vide = {"statut": "non exécuté", "reussis": 0, "echoues": 0, "non_executes": 0, "message": "", "sortie": ""}
    if not tests:
        return {**vide, "message": "Aucun test fourni."}
    pret, raison = environnement_pret(langage)
    if not pret:
        return {**vide, "non_executes": len(tests), "message": raison}

    fichiers = {nom_fichier: code, **tests}
    noms_tests = " ".join(os.path.basename(n) for n in tests)
    commande = LANGAGES[langage].tests.format(tests=noms_tests)
    code_retour, sortie = _executer(langage, fichiers, commande)
    if code_retour == 124:
        return {**vide, "non_executes": len(tests), "message": sortie, "sortie": sortie}

    reussis, echoues, ignores = _lire_resultats(langage, code_retour, sortie)
    statut = "réussi" if echoues == 0 and reussis > 0 else ("échoué" if echoues else "non exécuté")
    message = {"réussi": "Tous les tests ont réussi.",
               "échoué": "Au moins un test a échoué (voir le détail).",
               "non exécuté": "Aucun test n'a pu être exécuté."}[statut]
    return {"statut": statut, "reussis": reussis, "echoues": echoues, "non_executes": ignores,
            "message": message, "sortie": sortie[-6000:]}
