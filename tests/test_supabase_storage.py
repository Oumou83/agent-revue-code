import builtins
import copy
import sqlite3
import uuid
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet

from agent.conversation_storage import (
    ConversationStorageError,
    FallbackConversationHistory,
    GuestConversationTransferVault,
    SessionGuestHistory,
    SupabaseUserHistory,
)


IDENTITE_A = ("https://auth.example/", "auth0|alice")
IDENTITE_B = ("https://auth.example/", "auth0|bob")
JETON_A = "opaque-test-id-token-alice"
JETON_B = "opaque-test-id-token-bob"


class FauxSupabase:
    def __init__(self):
        self.lignes = {}
        self.clients = []
        self.identites_jeton = {JETON_A: IDENTITE_A, JETON_B: IDENTITE_B}

    def creer_client(self, url, key, jeton):
        client = _FauxClient(self, jeton)
        self.clients.append(client)
        return client


class _FauxReponse:
    def __init__(self, data):
        self.data = data


class _FauxClient:
    def __init__(self, serveur, jeton):
        self.serveur = serveur
        self.jeton = jeton
        self.postgrest = SimpleNamespace(aclose=lambda: None)

    def table(self, nom):
        assert nom == "user_conversations"
        return _FauxRequete(self)


class _FauxRequete:
    def __init__(self, client):
        self.client = client
        self.operation = "select"
        self.changements = None
        self.valeur = None
        self.filtres = []
        self.limite = None
        self.tri = []

    def select(self, _colonnes):
        return self

    def upsert(self, valeur, on_conflict):
        assert on_conflict == "owner_issuer,owner_subject,client_uuid"
        self.operation = "upsert"
        self.valeur = copy.deepcopy(valeur)
        return self

    def update(self, changements):
        self.operation = "update"
        self.changements = copy.deepcopy(changements)
        return self

    def delete(self):
        self.operation = "delete"
        return self

    def eq(self, colonne, valeur):
        self.filtres.append((colonne, valeur))
        return self

    def order(self, colonne, desc=False):
        self.tri.append((colonne, desc))
        return self

    def limit(self, limite):
        self.limite = limite
        return self

    def execute(self):
        identite = self.client.serveur.identites_jeton[self.client.jeton]
        issuer, subject = identite
        lignes = self.client.serveur.lignes

        if self.operation == "upsert":
            assert (self.valeur["owner_issuer"], self.valeur["owner_subject"]) == identite
            row = next(
                (
                    item
                    for item in lignes.values()
                    if item["owner_issuer"] == issuer
                    and item["owner_subject"] == subject
                    and item["client_uuid"] == self.valeur["client_uuid"]
                ),
                None,
            )
            if row is None:
                row = {
                    **self.valeur,
                    "id": max(lignes, default=0) + 1,
                    "created_at": self.valeur["updated_at"],
                }
                lignes[row["id"]] = row
            else:
                row.update(self.valeur)
            return _FauxReponse([copy.deepcopy(row)])

        visibles = [
            row
            for row in lignes.values()
            if row["owner_issuer"] == issuer
            and row["owner_subject"] == subject
            and all(row.get(colonne) == valeur for colonne, valeur in self.filtres)
        ]
        if self.operation == "update":
            for row in visibles:
                row.update(self.changements)
            return _FauxReponse([{"id": row["id"]} for row in visibles])
        if self.operation == "delete":
            for row in visibles:
                del lignes[row["id"]]
            return _FauxReponse([{"id": row["id"]} for row in visibles])

        for colonne, descending in reversed(self.tri):
            visibles.sort(key=lambda row: row[colonne], reverse=descending)
        if self.limite is not None:
            visibles = visibles[: self.limite]
        return _FauxReponse(copy.deepcopy(visibles))


def _stockage(serveur, identite, jeton):
    return SupabaseUserHistory(
        "https://project.example.supabase.co",
        "sb_publishable_for_tests",
        identite,
        lambda: jeton,
        client_factory=serveur.creer_client,
    )


def _conversation(client_uuid=None):
    return {
        "id": None,
        "client_uuid": client_uuid or str(uuid.uuid4()),
        "titre": "Analyse privée",
        "titre_personnalise": True,
        "echanges": [{"code": "print('private')"}],
        "github": {},
        "epingle": False,
    }


def test_operations_crud_supabase_et_isolation_entre_deux_identites():
    serveur = FauxSupabase()
    alice = _stockage(serveur, IDENTITE_A, JETON_A)
    bob = _stockage(serveur, IDENTITE_B, JETON_B)
    conversation = _conversation()

    identifiant = alice.enregistrer(conversation)

    assert alice.charger(identifiant)["titre"] == "Analyse privée"
    assert alice.renommer(identifiant, "Titre privé")
    assert alice.basculer_epingle(identifiant)
    assert alice.lister()[0]["titre"] == "Titre privé"
    assert bob.lister() == []
    assert bob.charger(identifiant) is None
    assert bob.renommer(identifiant, "Intrusion") is False
    assert bob.basculer_epingle(identifiant) is False
    assert bob.supprimer(identifiant) is False
    assert alice.charger(identifiant)["titre"] == "Titre privé"
    assert alice.supprimer(identifiant)
    assert alice.charger(identifiant) is None


def test_chaque_operation_cree_un_client_isole_avec_bearer_auth0():
    serveur = FauxSupabase()
    stockage = _stockage(serveur, IDENTITE_A, JETON_A)

    stockage.lister()
    stockage.lister()

    assert len(serveur.clients) == 2
    assert [client.jeton for client in serveur.clients] == [JETON_A, JETON_A]
    assert JETON_A not in repr(vars(stockage))


def test_upsert_rejoue_est_idempotent_pour_un_client_uuid_stable():
    serveur = FauxSupabase()
    stockage = _stockage(serveur, IDENTITE_A, JETON_A)
    conversation = _conversation()

    premier_id = stockage.enregistrer(conversation)
    second_id = stockage.enregistrer(conversation)

    assert premier_id == second_id
    assert len(serveur.lignes) == 1


def test_echec_supabase_bascule_vers_session_et_affiche_un_avertissement():
    serveur = FauxSupabase()
    stockage = SupabaseUserHistory(
        "https://project.example.supabase.co",
        "sb_publishable_for_tests",
        IDENTITE_A,
        lambda: None,
        client_factory=serveur.creer_client,
    )
    fallback = SessionGuestHistory({})
    historique = FallbackConversationHistory(stockage, fallback)
    conversation = _conversation()

    identifiant = historique.enregistrer(conversation)

    assert historique.charger(identifiant)["titre"] == "Analyse privée"
    assert "Jeton Auth0 indisponible" in historique.avertissement
    assert serveur.clients == []


def test_sdk_supabase_absent_indique_comment_retablir_le_stockage(monkeypatch):
    importer_original = builtins.__import__

    def importer_sans_supabase(nom, *args, **kwargs):
        if nom == "supabase" or nom.startswith("supabase."):
            raise ImportError("SDK indisponible")
        return importer_original(nom, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", importer_sans_supabase)
    stockage = SupabaseUserHistory(
        "https://project.example.supabase.co",
        "sb_publishable_for_tests",
        IDENTITE_A,
        lambda: JETON_A,
    )

    with pytest.raises(
        ConversationStorageError,
        match="SDK Supabase est absent.*requirements.txt",
    ):
        stockage.lister()


def test_transfert_chiffre_est_limite_a_un_compte_et_a_un_usage(tmp_path):
    chemin = tmp_path / "guest-transfer.sqlite"
    coffre = GuestConversationTransferVault(
        chemin, Fernet.generate_key().decode("ascii")
    )
    code = coffre.creer([_conversation()])
    contenu = chemin.read_bytes()

    assert b"Analyse privee" not in contenu
    assert code.encode("ascii") not in contenu

    with pytest.raises(ConversationStorageError, match="réessayer"):
        coffre.importer(
            code,
            IDENTITE_A,
            lambda _conversation: (_ for _ in ()).throw(
                ConversationStorageError("échec de stockage")
            ),
        )
    with pytest.raises(ConversationStorageError, match="autre compte"):
        coffre.importer(code, IDENTITE_B, lambda _conversation: None)

    recues = []
    assert coffre.importer(code, IDENTITE_A, recues.append) == 1
    assert recues[0]["id"] is None
    assert recues[0]["client_uuid"]
    with pytest.raises(ConversationStorageError, match="invalide ou expiré"):
        coffre.importer(code, IDENTITE_A, recues.append)


def test_transfert_expire_apres_dix_minutes(tmp_path):
    maintenant = [1000.0]
    coffre = GuestConversationTransferVault(
        tmp_path / "guest-transfer.sqlite",
        Fernet.generate_key().decode("ascii"),
        clock=lambda: maintenant[0],
    )
    code = coffre.creer([_conversation()])
    maintenant[0] += GuestConversationTransferVault.TTL_SECONDS + 1

    with pytest.raises(ConversationStorageError, match="invalide ou expiré"):
        coffre.importer(code, IDENTITE_A, lambda _conversation: None)


def test_base_de_transfert_ne_stocke_que_le_hash_du_code(tmp_path):
    chemin = tmp_path / "guest-transfer.sqlite"
    coffre = GuestConversationTransferVault(
        chemin, Fernet.generate_key().decode("ascii")
    )
    code = coffre.creer([_conversation()])

    with sqlite3.connect(chemin) as connexion:
        valeur = connexion.execute(
            "SELECT ticket_hash FROM guest_conversation_transfers"
        ).fetchone()[0]

    assert valeur != code


@pytest.mark.parametrize("cle", [None, "", "cle-invalide"])
def test_coffre_refuse_une_cle_fernet_absente_ou_invalide(tmp_path, cle):
    with pytest.raises(ConversationStorageError, match="clé de chiffrement"):
        GuestConversationTransferVault(tmp_path / "guest-transfer.sqlite", cle)
