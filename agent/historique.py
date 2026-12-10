# historique.py
# Stockage PERSISTANT des conversations dans une base SQLite (donnees/historique.db).
# Une conversation regroupe jusqu'à 12 échanges : chacun contient le code soumis, éventuellement
# sa version modifiée, et le rapport (ou l'erreur) qui lui correspond.
# Les conversations sont classées par date de dernière activité (colonne « maj »).

import json
import os
import sqlite3
from datetime import datetime

CHEMIN_BASE = os.path.join(os.path.dirname(__file__), "..", "donnees", "historique.db")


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
    return connexion


def _mettre_a_jour_schema(connexion):
    """Ajoute les colonnes de dates aux bases créées avant cette version."""
    colonnes = {l[1] for l in connexion.execute("PRAGMA table_info(conversations)").fetchall()}
    if "cree" not in colonnes:
        connexion.execute("ALTER TABLE conversations ADD COLUMN cree TEXT NOT NULL DEFAULT ''")
    if "maj" not in colonnes:
        connexion.execute("ALTER TABLE conversations ADD COLUMN maj TEXT NOT NULL DEFAULT ''")
    for identifiant, date in connexion.execute(
            "SELECT id, date FROM conversations WHERE maj = ''").fetchall():
        iso = _iso(date)
        connexion.execute("UPDATE conversations SET cree = ?, maj = ? WHERE id = ?", (iso, iso, identifiant))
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
    echanges = json.dumps(conversation["echanges"], ensure_ascii=False)
    with _connexion() as connexion:
        if conversation.get("id"):
            connexion.execute("UPDATE conversations SET date = ?, maj = ?, titre = ?, echanges = ? WHERE id = ?",
                              (affichage, iso, conversation["titre"], echanges, conversation["id"]))
            return conversation["id"]
        curseur = connexion.execute(
            "INSERT INTO conversations (date, titre, echanges, cree, maj) VALUES (?, ?, ?, ?, ?)",
            (affichage, conversation["titre"], echanges, iso, iso))
        return curseur.lastrowid


def lister(limite=50):
    """Conversations, de la plus récemment active à la plus ancienne (sans le détail des échanges)."""
    with _connexion() as connexion:
        lignes = connexion.execute(
            "SELECT id, date, titre, echanges FROM conversations ORDER BY maj DESC, id DESC LIMIT ?",
            (limite,)).fetchall()
    return [{"id": l[0], "date": l[1], "titre": l[2], "nb": len(json.loads(l[3]))} for l in lignes]


def charger(identifiant):
    """Retourne une conversation complète (ou None)."""
    with _connexion() as connexion:
        ligne = connexion.execute(
            "SELECT id, date, titre, echanges, cree FROM conversations WHERE id = ?", (identifiant,)).fetchone()
    if not ligne:
        return None
    return {"id": ligne[0], "date": ligne[1], "titre": ligne[2], "echanges": json.loads(ligne[3]),
            "cree": ligne[4]}


def supprimer(identifiant):
    """Supprime une conversation et tous ses échanges (codes, versions, rapports).
    Les autres conversations ne sont pas touchées."""
    with _connexion() as connexion:
        connexion.execute("DELETE FROM conversations WHERE id = ?", (identifiant,))
