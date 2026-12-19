import copy

from agent.authentication import (
    determiner_mode_acces,
    preparer_portee_session,
    proprietaire_depuis_identite,
)
from agent.conversation_storage import SessionGuestHistory


class FakeCursor:
    def __init__(self, rows=None, rowcount=0):
        self._rows = rows or []
        self.rowcount = rowcount

    def fetchone(self):
        return copy.deepcopy(self._rows[0]) if self._rows else None

    def fetchall(self):
        return copy.deepcopy(self._rows)


class FakeConnection:
    def __init__(self, database):
        self.database = database

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, query, params=()):
        query = " ".join(query.split())
        records = self.database
        if query.startswith("CREATE "):
            return FakeCursor()
        if query.startswith("INSERT "):
            identifiant = max(records, default=0) + 1
            (
                owner_id, date, titre, echanges, cree, maj, epingle, github,
                titre_personnalise,
            ) = params
            records[identifiant] = {
                "id": identifiant,
                "owner_id": owner_id,
                "date": date,
                "titre": titre,
                "echanges": echanges,
                "cree": cree,
                "maj": maj,
                "epingle": epingle,
                "github": github,
                "titre_personnalise": titre_personnalise,
            }
            return FakeCursor([{"id": identifiant}], rowcount=1)
        if query.startswith("SELECT "):
            owner_id = params[0]
            rows = [
                row for row in records.values()
                if row["owner_id"] == owner_id
            ]
            if "AND id = %s" in query:
                identifiant = params[1]
                rows = [row for row in rows if row["id"] == identifiant]
            else:
                rows.sort(
                    key=lambda row: (
                        bool(row["epingle"]), row["maj"], row["id"]
                    ),
                    reverse=True,
                )
                if " LIMIT %s" in query:
                    rows = rows[:params[1]]
            if "SELECT id, date, maj, titre, echanges, epingle, github" in query:
                rows = [
                    {key: row[key] for key in
                     ("id", "date", "maj", "titre", "echanges", "epingle", "github")}
                    for row in rows
                ]
            else:
                rows = [
                    {key: row[key] for key in
                     ("id", "date", "titre", "echanges", "cree", "epingle",
                      "github", "titre_personnalise")}
                    for row in rows
                ]
            return FakeCursor(rows)
        if query.startswith("UPDATE ") and "SET epingle = NOT epingle" in query:
            maj, owner_id, identifiant = params
            row = records.get(identifiant)
            if row and row["owner_id"] == owner_id:
                row["epingle"] = not row["epingle"]
                row["maj"] = maj
                return FakeCursor([{"epingle": row["epingle"]}], rowcount=1)
            return FakeCursor()
        if query.startswith("UPDATE ") and "SET titre = %s" in query:
            titre, maj, owner_id, identifiant = params
            row = records.get(identifiant)
            if row and row["owner_id"] == owner_id:
                row.update({"titre": titre, "maj": maj, "titre_personnalise": True})
                return FakeCursor(rowcount=1)
            return FakeCursor()
        if query.startswith("UPDATE "):
            date, maj, titre, echanges, epingle, github, titre_personnalise, owner_id, identifiant = params
            row = records.get(identifiant)
            if row and row["owner_id"] == owner_id:
                row.update({
                    "date": date,
                    "maj": maj,
                    "titre": titre,
                    "echanges": echanges,
                    "epingle": epingle,
                    "github": github,
                    "titre_personnalise": titre_personnalise,
                })
                return FakeCursor(rowcount=1)
            return FakeCursor()
        if query.startswith("DELETE "):
            owner_id, identifiant = params
            row = records.get(identifiant)
            if row and row["owner_id"] == owner_id:
                del records[identifiant]
            return FakeCursor()
        raise AssertionError(f"Requête SQL de test non gérée: {query}")


def test_mode_invite_compte_et_retour_chat_apres_deconnexion():
    identite = ("https://tenant.auth0.com/", "auth0|compte-1")

    assert determiner_mode_acces(False, None, False) == "invite"
    assert determiner_mode_acces(False, None, True) == "invite"
    assert determiner_mode_acces(True, identite, False) == "utilisateur"
    assert determiner_mode_acces(True, None, True) == "invalide"
    assert determiner_mode_acces(False, None, False) == "invite"


def test_identite_auth0_derives_un_proprietaire_stable_et_distinct():
    compte_a = proprietaire_depuis_identite(("https://tenant.auth0.com/", "user-a"))
    compte_a_reconnecte = proprietaire_depuis_identite(("https://tenant.auth0.com/", "user-a"))
    compte_b = proprietaire_depuis_identite(("https://tenant.auth0.com/", "user-b"))

    assert compte_a == compte_a_reconnecte
    assert compte_a != compte_b


def test_sessions_invitees_sont_isolees_et_leurs_donnees_sont_temporaires():
    session_a = {}
    session_b = {}
    historique_a = SessionGuestHistory(session_a)
    historique_b = SessionGuestHistory(session_b)
    conversation = {"id": None, "titre": "", "echanges": [], "github": {}}

    identifiant = historique_a.enregistrer(conversation)

    assert historique_a.charger(identifiant) is not None
    assert historique_b.charger(identifiant) is None
    preparer_portee_session(session_a, "user:compte-a")
    assert SessionGuestHistory(session_a).lister() == []


def test_historiques_temporaires_de_comptes_sont_isoles_entre_identites():
    session_a = {"_codelens_scope": "user:compte-a"}
    session_b = {"_codelens_scope": "user:compte-b"}
    historique_a = SessionGuestHistory(session_a, key="_codelens_user_history")
    historique_b = SessionGuestHistory(session_b, key="_codelens_user_history")
    conversation = {"id": None, "titre": "", "echanges": [], "github": {}}

    identifiant = historique_a.enregistrer(conversation)

    assert historique_a.charger(identifiant) is not None
    assert historique_b.charger(identifiant) is None
    preparer_portee_session(session_a, "user:autre-compte")
    assert SessionGuestHistory(
        session_a, key="_codelens_user_history"
    ).lister() == []


