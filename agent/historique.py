# historique.py
# Stockage PERSISTANT des analyses dans une base SQLite (un simple fichier : donnees/historique.db).
# Les rapports restent disponibles après avoir fermé ou actualisé l'application.

import json
import os
import sqlite3

CHEMIN_BASE = os.path.join(os.path.dirname(__file__), "..", "donnees", "historique.db")


def _connexion():
    os.makedirs(os.path.dirname(CHEMIN_BASE), exist_ok=True)
    connexion = sqlite3.connect(CHEMIN_BASE)
    connexion.execute("""
        CREATE TABLE IF NOT EXISTS analyses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            nom_fichier TEXT NOT NULL,
            langage TEXT NOT NULL,
            verdict TEXT NOT NULL,
            rapport TEXT NOT NULL
        )""")
    return connexion


def enregistrer(rapport):
    """Enregistre un rapport et retourne son identifiant."""
    with _connexion() as connexion:
        curseur = connexion.execute(
            "INSERT INTO analyses (date, nom_fichier, langage, verdict, rapport) VALUES (?, ?, ?, ?, ?)",
            (rapport["date"], rapport["nom_fichier"], rapport["langage"], rapport["verdict"],
             json.dumps(rapport, ensure_ascii=False)),
        )
        return curseur.lastrowid


def lister(limite=50):
    """Liste des analyses, de la plus récente à la plus ancienne (sans le contenu complet)."""
    with _connexion() as connexion:
        lignes = connexion.execute(
            "SELECT id, date, nom_fichier, langage, verdict FROM analyses ORDER BY id DESC LIMIT ?", (limite,)
        ).fetchall()
    return [{"id": l[0], "date": l[1], "nom_fichier": l[2], "langage": l[3], "verdict": l[4]} for l in lignes]


def charger(identifiant):
    """Retourne le rapport complet d'une analyse (ou None)."""
    with _connexion() as connexion:
        ligne = connexion.execute("SELECT rapport FROM analyses WHERE id = ?", (identifiant,)).fetchone()
    return json.loads(ligne[0]) if ligne else None


def supprimer(identifiant):
    with _connexion() as connexion:
        connexion.execute("DELETE FROM analyses WHERE id = ?", (identifiant,))
