# historique.py
# Stockage PERSISTANT des conversations dans une base SQLite (donnees/historique.db).
# Une conversation regroupe jusqu'à 12 échanges : chacun contient le code soumis, éventuellement
# sa version modifiée, et le rapport (ou l'erreur) qui lui correspond.
# Les conversations sont classées par date de dernière activité (colonne « maj »).

import json
import os
import re
import sqlite3
import unicodedata
from contextlib import closing
from datetime import date, datetime

from agent.langages import LANGAGES, detecter_langage, langage_depuis_nom

CHEMIN_BASE = os.path.abspath(os.environ.get(
    "CODELENS_HISTORY_DB",
    os.path.join(os.path.dirname(__file__), "..", "donnees", "historique.db"),
))
SUJETS = (
    (r"\b(?:auth|authentication|authentification|login|connexion|connecter|password|mot de passe)\b",
     "Authentification"),
    (r"\b(?:student|students|etudiant|etudiants|eleve|eleves)\b", "Gestion des étudiants"),
    (r"\b(?:parse|parser|parsing|traitement|processing|data|donnees)\b",
     "Traitement des données"),
    (r"\b(?:detect\w*|detection)\b.{0,24}\b(?:language|langage)\b|\b(?:language|langage)\b.{0,24}\b(?:detect\w*|detection)\b",
     "Détection du langage"),
    (r"\b(?:form|forms|formulaire|formulaires)\b", "Formulaire"),
    (r"\b(?:validation|validate\w*|validator|valider\w*)\b", "Validation des données"),
    (r"\b(?:user|users|utilisateur|utilisateurs|account|accounts|compte|comptes)\b",
     "Gestion des utilisateurs"),
    (r"\b(?:memory|memoire|malloc|allocation|allocations)\b", "Gestion de la mémoire"),
    (r"\b(?:payment|payments|paiement|paiements|facture|factures)\b", "Gestion des paiements"),
    (r"\b(?:database|databases|base de donnees|sql|query|queries|requete)\b", "Accès aux données"),
    (r"\b(?:file|files|fichier|fichiers)\b", "Gestion des fichiers"),
)
def _normaliser_texte(texte):
    texte = unicodedata.normalize("NFKD", str(texte or ""))
    return "".join(c for c in texte if not unicodedata.combining(c)).lower()


def _sujet(texte):
    texte = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", str(texte or ""))
    normalise = re.sub(r"[_\-.]+", " ", _normaliser_texte(texte))
    for motif, sujet in SUJETS:
        if re.search(motif, normalise):
            return sujet
    return None


def _nom_base(nom_fichier):
    nom = os.path.basename(str(nom_fichier or "").strip())
    return os.path.splitext(nom)[0], nom


def generer_titre(code="", nom_fichier="", langage="", pr_numero=None, pr_titre="", problemes=None):
    """Construit un titre lisible sans exposer de noms de fonctions ou de tests."""
    if pr_numero is not None:
        titre_pr = " ".join(str(pr_titre or "").split())
        titre = f"PR #{pr_numero}"
        return _raccourcir(f"{titre} — {titre_pr}" if titre_pr else titre)

    code = str(code or "")
    nom_fichier = str(nom_fichier or "")
    langage = langage or langage_depuis_nom(nom_fichier) or detecter_langage(code, nom_fichier)
    code_langage = _normaliser_texte(langage).replace("++", "pp") if langage else ""
    if code_langage in {"js", "ecmascript"}:
        code_langage = "javascript"
    etiquette = LANGAGES[code_langage].nom if code_langage in LANGAGES else None
    base, _ = _nom_base(nom_fichier)

    sujet = _sujet(base) or _sujet(code)
    if etiquette and sujet:
        if sujet == "Authentification":
            action = "Correction de l'authentification" if problemes else "Revue de l'authentification"
            return _raccourcir(f"{action} {etiquette}")
        if sujet == "Formulaire":
            return _raccourcir(f"Revue de sécurité d'un formulaire · {etiquette}")
        return _raccourcir(f"{sujet} · {etiquette}")

    base_normalisee = _normaliser_texte(base).replace("_", " ").replace("-", " ").strip()
    if etiquette and base_normalisee not in {
        "", "code", "mon code", "extrait", "snippet", "sample", "test",
        "extrait python", "extrait javascript", "extrait java", "extrait php",
        "extrait c", "extrait cpp",
    }:
        nom_lisible = " ".join(mot.capitalize() for mot in base_normalisee.split())
        return _raccourcir(f"Revue de {nom_lisible} · {etiquette}")

    if etiquette:
        return f"Revue de code · {etiquette}"
    return "Revue de code"


def _raccourcir(titre, limite=76):
    titre = " ".join(str(titre or "").split())
    if len(titre) <= limite:
        return titre
    return titre[:limite - 1].rsplit(" ", 1)[0] + "…"


def _date_activite(conversation):
    valeur = conversation.get("maj")
    try:
        resultat = datetime.fromisoformat(valeur) if valeur else datetime.strptime(
            conversation["date"], "%d/%m/%Y %H:%M")
    except (TypeError, ValueError, KeyError):
        return datetime.min
    if resultat.tzinfo is not None:
        resultat = resultat.astimezone().replace(tzinfo=None)
    return resultat


def grouper_conversations(conversations, aujourd_hui=None):
    """Retourne les groupes de la barre latérale, épinglés puis périodes récentes."""
    aujourd_hui = aujourd_hui or date.today()
    epinglees = sorted((c for c in conversations if c["epingle"]),
                       key=_date_activite, reverse=True)
    groupes = {
        "Aujourd'hui": [],
        "Hier": [],
        "7 derniers jours": [],
        "Plus anciennes": [],
    }
    recentes = sorted((c for c in conversations if not c["epingle"]),
                      key=_date_activite, reverse=True)
    for conversation in recentes:
        age = (aujourd_hui - _date_activite(conversation).date()).days
        if age <= 0:
            groupes["Aujourd'hui"].append(conversation)
        elif age == 1:
            groupes["Hier"].append(conversation)
        elif age <= 7:
            groupes["7 derniers jours"].append(conversation)
        else:
            groupes["Plus anciennes"].append(conversation)
    return [("Conversations épinglées", epinglees), *groupes.items()]


def date_lisible(conversation):
    activite = _date_activite(conversation)
    if activite == datetime.min:
        return ""
    age = (date.today() - activite.date()).days
    if age <= 0:
        return "Aujourd'hui" if conversation.get("epingle") else ""
    if age == 1:
        return "Hier" if conversation.get("epingle") else ""
    return activite.strftime("%d/%m/%Y")


def _titre_automatique(titre, echanges, github):
    revue = github.get("pr_review") or {}
    titre_normalise = str(titre or "").strip()
    if revue and (titre_normalise.startswith("PR #") or not titre_normalise):
        return generer_titre(pr_numero=revue.get("numero"), pr_titre=revue.get("titre"))

    if not titre_normalise and echanges:
        premier = next((e for e in echanges if e.get("code") or e.get("nom_fichier")), {})
        rapport = premier.get("rapport") or {}
        return generer_titre(
            code=premier.get("code") or rapport.get("code_source", ""),
            nom_fichier=premier.get("nom_fichier", ""),
            langage=premier.get("code_langage") or rapport.get("code_langage") or "",
            problemes=rapport.get("problemes"),
        )

    extensions = {extension for langage in LANGAGES.values() for extension in langage.extensions}
    noms_fichiers = {str(e.get("nom_fichier") or "").casefold() for e in echanges}
    est_fichier = (titre_normalise.casefold() in noms_fichiers
                   or os.path.splitext(titre_normalise)[1].lower() in extensions)
    if est_fichier:
        premier = next((e for e in echanges if e.get("code") or e.get("nom_fichier")), {})
        rapport = premier.get("rapport") or {}
        return generer_titre(
            code=premier.get("code") or rapport.get("code_source", ""),
            nom_fichier=premier.get("nom_fichier") or titre_normalise,
            langage=premier.get("code_langage") or rapport.get("code_langage") or "",
            problemes=rapport.get("problemes"),
        )
    return titre_normalise or "Analyse de code"


def _connexion():
    os.makedirs(os.path.dirname(CHEMIN_BASE), exist_ok=True)
    connexion = sqlite3.connect(CHEMIN_BASE)
    connexion.execute("""
        CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            titre TEXT NOT NULL,
            echanges TEXT NOT NULL
        )""")
    _mettre_a_jour_schema(connexion)
    _migrer_anciennes_analyses(connexion)
    _migrer_titres_techniques(connexion)
    return connexion


def _mettre_a_jour_schema(connexion):
    """Ajoute les colonnes absentes aux bases créées par les versions précédentes."""
    colonnes = {l[1] for l in connexion.execute("PRAGMA table_info(conversations)").fetchall()}
    if "cree" not in colonnes:
        connexion.execute("ALTER TABLE conversations ADD COLUMN cree TEXT NOT NULL DEFAULT ''")
    if "maj" not in colonnes:
        connexion.execute("ALTER TABLE conversations ADD COLUMN maj TEXT NOT NULL DEFAULT ''")
    colonnes = {l[1] for l in connexion.execute("PRAGMA table_info(conversations)").fetchall()}
    if "epingle" not in colonnes:
        connexion.execute("ALTER TABLE conversations ADD COLUMN epingle INTEGER NOT NULL DEFAULT 0")
    if "github" not in colonnes:
        connexion.execute("ALTER TABLE conversations ADD COLUMN github TEXT NOT NULL DEFAULT ''")
    if "titre_personnalise" not in colonnes:
        connexion.execute(
            "ALTER TABLE conversations ADD COLUMN titre_personnalise INTEGER NOT NULL DEFAULT 0")
    for identifiant, date in connexion.execute(
            "SELECT id, date FROM conversations WHERE maj = ''").fetchall():
        iso = _iso(date)
        connexion.execute("UPDATE conversations SET cree = ?, maj = ? WHERE id = ?", (iso, iso, identifiant))
    connexion.commit()


def _migrer_titres_techniques(connexion):
    lignes = connexion.execute(
        "SELECT id, titre, echanges, github FROM conversations WHERE titre_personnalise = 0").fetchall()
    for identifiant, titre, echanges_json, github_json in lignes:
        echanges = json.loads(echanges_json)
        github = json.loads(github_json) if github_json else {}
        titre_nouveau = _titre_automatique(titre, echanges, github)
        if titre_nouveau != titre:
            connexion.execute("UPDATE conversations SET titre = ? WHERE id = ?",
                              (titre_nouveau, identifiant))
    connexion.commit()


def _iso(date_affichee):
    """« 10/12/2026 02:40 » -> « 2026-12-10T02:40:00 » (format triable)."""
    try:
        return datetime.strptime(date_affichee, "%d/%m/%Y %H:%M").isoformat(timespec="seconds")
    except (TypeError, ValueError):
        return datetime.now().isoformat(timespec="seconds")


def _migrer_anciennes_analyses(connexion):
    """Très ancienne version : chaque analyse enregistrée devient une conversation."""
    ancienne = connexion.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='analyses'").fetchone()
    if not ancienne or connexion.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]:
        return
    for date, nom, rapport in connexion.execute("SELECT date, nom_fichier, rapport FROM analyses ORDER BY id").fetchall():
        r = json.loads(rapport)
        echange = {"date": date, "code": r.get("code_source", ""), "nom_fichier": r["nom_fichier"],
                   "langage": r["langage"], "code_langage": r.get("code_langage", ""),
                   "nb_lignes": r["nb_lignes"], "rapport": r, "erreur": None,
                   "origine": None, "version": 1}
        iso = _iso(date)
        connexion.execute("INSERT INTO conversations (date, titre, echanges, cree, maj) VALUES (?, ?, ?, ?, ?)",
                          (date, nom, json.dumps([echange], ensure_ascii=False), iso, iso))
    connexion.commit()


def enregistrer(conversation):
    """Crée ou met à jour une conversation : {"id", "titre", "echanges"}.
    La date de dernière activité est mise à jour, la conversation remonte en tête de liste.
    Retourne son identifiant."""
    maintenant = datetime.now()
    affichage = maintenant.strftime("%d/%m/%Y %H:%M")
    iso = maintenant.isoformat(timespec="microseconds")
    github = conversation.get("github") or {}
    titre = conversation.get("titre") or ""
    personnalise = bool(conversation.get("titre_personnalise"))
    if not personnalise:
        titre = _titre_automatique(titre, conversation["echanges"], github)
        conversation["titre"] = titre
    echanges = json.dumps(conversation["echanges"], ensure_ascii=False)
    epingle = 1 if conversation.get("epingle") else 0
    github_json = json.dumps(github, ensure_ascii=False)
    with closing(_connexion()) as connexion:
        if conversation.get("id"):
            connexion.execute(
                "UPDATE conversations SET date = ?, maj = ?, titre = ?, echanges = ?, epingle = ?, "
                "github = ?, titre_personnalise = ? WHERE id = ?",
                (affichage, iso, titre, echanges, epingle, github_json, int(personnalise), conversation["id"]))
            connexion.commit()
            return conversation["id"]
        curseur = connexion.execute(
            "INSERT INTO conversations (date, titre, echanges, cree, maj, epingle, github, titre_personnalise) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (affichage, titre, echanges, iso, iso, epingle, github_json, int(personnalise)))
        connexion.commit()
        return curseur.lastrowid


def lister(limite=None):
    """Conversations, de la plus récemment active à la plus ancienne (sans le détail des échanges)."""
    with closing(_connexion()) as connexion:
        requete = ("SELECT id, date, maj, titre, echanges, epingle, github FROM conversations "
                   "ORDER BY epingle DESC, maj DESC, id DESC")
        if limite is None:
            lignes = connexion.execute(requete).fetchall()
        else:
            lignes = connexion.execute(requete + " LIMIT ?", (limite,)).fetchall()
    conversations = []
    for identifiant, date_affichee, maj, titre, echanges_json, epingle, github_json in lignes:
        echanges = json.loads(echanges_json)
        github = json.loads(github_json) if github_json else {}
        conversations.append({
            "id": identifiant, "date": date_affichee, "maj": maj, "titre": titre,
            "nb": len(echanges) or int(bool(github.get("pr_review"))), "epingle": bool(epingle),
            "est_pr": bool(github.get("pr_review")),
        })
    return conversations


def charger(identifiant):
    """Retourne une conversation complète (ou None)."""
    with closing(_connexion()) as connexion:
        ligne = connexion.execute(
            "SELECT id, date, titre, echanges, cree, epingle, github, titre_personnalise "
            "FROM conversations WHERE id = ?", (identifiant,)).fetchone()
    if not ligne:
        return None
    github = json.loads(ligne[6]) if ligne[6] else {}
    echanges = json.loads(ligne[3])
    return {"id": ligne[0], "date": ligne[1], "titre": ligne[2], "echanges": echanges,
            "cree": ligne[4], "epingle": bool(ligne[5]), "github": github,
            "titre_personnalise": bool(ligne[7])}


def epingler(identifiant, epingle=True):
    """Place une conversation dans la section supérieure ou annule son épinglage."""
    with closing(_connexion()) as connexion:
        connexion.execute("UPDATE conversations SET epingle = ? WHERE id = ?", (1 if epingle else 0, identifiant))
        connexion.commit()


def basculer_epingle(identifiant):
    with closing(_connexion()) as connexion:
        ligne = connexion.execute("SELECT epingle FROM conversations WHERE id = ?", (identifiant,)).fetchone()
        if not ligne:
            return False
        epingle = 0 if ligne[0] else 1
        connexion.execute("UPDATE conversations SET epingle = ? WHERE id = ?", (epingle, identifiant))
        connexion.commit()
        return bool(epingle)


def renommer(identifiant, titre):
    """Enregistre un titre fourni par l'utilisateur sans toucher aux échanges."""
    titre = " ".join(str(titre or "").split())
    if not titre:
        return False
    with closing(_connexion()) as connexion:
        curseur = connexion.execute(
            "UPDATE conversations SET titre = ?, titre_personnalise = 1 WHERE id = ?",
            (titre, identifiant))
        connexion.commit()
        return curseur.rowcount > 0


def supprimer(identifiant):
    """Supprime une conversation et tous ses échanges (codes, versions, rapports).
    Les autres conversations ne sont pas touchées."""
    with closing(_connexion()) as connexion:
        connexion.execute("DELETE FROM conversations WHERE id = ?", (identifiant,))
        connexion.commit()
