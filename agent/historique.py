# historique.py
# Stockage PERSISTANT des conversations dans une base SQLite (donnees/historique.db).
# Une conversation regroupe jusqu'à 12 échanges : chacun contient le code soumis et
# le rapport (ou l'erreur) qui lui correspond. Les conversations restent disponibles
# après avoir fermé ou actualisé l'application.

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
    _migrer_anciennes_analyses(connexion)
    return connexion


def _migrer_anciennes_analyses(connexion):
    """Première utilisation après la mise à jour : chaque ancienne analyse devient une conversation."""
    ancienne = connexion.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='analyses'").fetchone()
    if not ancienne or connexion.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]:
        return
    for date, nom, rapport in connexion.execute("SELECT date, nom_fichier, rapport FROM analyses ORDER BY id").fetchall():
        r = json.loads(rapport)
        echange = {"date": date, "code": r.get("code_source", ""), "nom_fichier": r["nom_fichier"],
                   "langage": r["langage"], "code_langage": r.get("code_langage", ""),
                   "nb_lignes": r["nb_lignes"], "rapport": r, "erreur": None}
        connexion.execute("INSERT INTO conversations (date, titre, echanges) VALUES (?, ?, ?)",
                          (date, nom, json.dumps([echange], ensure_ascii=False)))
    connexion.commit()


def enregistrer(conversation):
    """Crée ou met à jour une conversation. conversation = {"id", "titre", "echanges"}.
    Retourne son identifiant."""
    maintenant = datetime.now().strftime("%d/%m/%Y %H:%M")
    echanges = json.dumps(conversation["echanges"], ensure_ascii=False)
    with _connexion() as connexion:
        if conversation.get("id"):
            connexion.execute("UPDATE conversations SET date = ?, titre = ?, echanges = ? WHERE id = ?",
                              (maintenant, conversation["titre"], echanges, conversation["id"]))
            return conversation["id"]
        curseur = connexion.execute("INSERT INTO conversations (date, titre, echanges) VALUES (?, ?, ?)",
                                    (maintenant, conversation["titre"], echanges))
        return curseur.lastrowid


def lister(limite=50):
    """Conversations, de la plus récente à la plus ancienne (sans le détail des échanges)."""
    with _connexion() as connexion:
        lignes = connexion.execute(
            "SELECT id, date, titre, echanges FROM conversations ORDER BY id DESC LIMIT ?", (limite,)).fetchall()
    return [{"id": l[0], "date": l[1], "titre": l[2], "nb": len(json.loads(l[3]))} for l in lignes]


def charger(identifiant):
    """Retourne une conversation complète (ou None)."""
    with _connexion() as connexion:
        ligne = connexion.execute(
            "SELECT id, date, titre, echanges FROM conversations WHERE id = ?", (identifiant,)).fetchone()
    if not ligne:
        return None
    return {"id": ligne[0], "date": ligne[1], "titre": ligne[2], "echanges": json.loads(ligne[3])}
