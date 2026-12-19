import copy
import hashlib
import json
import secrets
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from cryptography.fernet import Fernet, InvalidToken
from agent import historique
from agent.authentication import proprietaire_depuis_identite


class ConversationStorageError(RuntimeError):
    pass


class SessionGuestHistory:
    def __init__(self, session_state, key="_codelens_guest_history"):
        self._state = session_state
        self._key = key
        if not isinstance(self._state.get(self._key), dict):
            self._state[self._key] = {"next_id": 1, "conversations": {}}

    def enregistrer(self, conversation):
        maintenant = datetime.now()
        affichage = maintenant.strftime("%d/%m/%Y %H:%M")
        iso = maintenant.isoformat(timespec="microseconds")
        github = conversation.get("github") or {}
        echanges = conversation["echanges"]
        if not conversation.get("titre_personnalise"):
            revue = github.get("pr_review") or {}
            if revue:
                conversation["titre"] = historique.generer_titre(
                    pr_numero=revue.get("numero"), pr_titre=revue.get("titre"))
            else:
                premier = next(
                    (echange for echange in echanges
                     if echange.get("code") or echange.get("nom_fichier")),
                    {},
                )
                rapport = premier.get("rapport") or {}
                conversation["titre"] = historique.generer_titre(
                    code=premier.get("code") or rapport.get("code_source", ""),
                    nom_fichier=premier.get("nom_fichier", ""),
                    langage=premier.get("code_langage") or rapport.get("code_langage") or "",
                    problemes=rapport.get("problemes"),
                )

        identifiant = conversation.get("id")
        historique_session = self._state[self._key]
        if identifiant not in historique_session["conversations"]:
            identifiant = historique_session["next_id"]
            historique_session["next_id"] += 1
            conversation["id"] = identifiant
            conversation["date"] = affichage
            conversation["cree"] = iso
        conversation["maj"] = iso
        historique_session["conversations"][identifiant] = copy.deepcopy(conversation)
        return identifiant

    def lister(self, limite=None):
        entrees = list(self._state[self._key]["conversations"].values())
        entrees.sort(
            key=lambda conversation: (
                bool(conversation.get("epingle")),
                conversation.get("maj", ""),
                conversation.get("id", 0),
            ),
            reverse=True,
        )
        if limite is not None:
            entrees = entrees[:limite]
        return [
            {
                "id": conversation["id"],
                "date": conversation.get("date", ""),
                "maj": conversation.get("maj", ""),
                "titre": conversation.get("titre", ""),
                "nb": len(conversation.get("echanges", []))
                or int(bool((conversation.get("github") or {}).get("pr_review"))),
                "epingle": bool(conversation.get("epingle")),
                "est_pr": bool((conversation.get("github") or {}).get("pr_review")),
            }
            for conversation in entrees
        ]

    def charger(self, identifiant):
        conversation = self._state[self._key]["conversations"].get(identifiant)
        return copy.deepcopy(conversation) if conversation is not None else None

    def basculer_epingle(self, identifiant):
        conversation = self._state[self._key]["conversations"].get(identifiant)
        if conversation is None:
            return False
        conversation["epingle"] = not bool(conversation.get("epingle"))
        conversation["maj"] = datetime.now().isoformat(timespec="microseconds")
        return conversation["epingle"]

    def renommer(self, identifiant, titre):
        titre = " ".join(str(titre or "").split())
        conversation = self._state[self._key]["conversations"].get(identifiant)
        if not titre or conversation is None:
            return False
        conversation["titre"] = titre
        conversation["titre_personnalise"] = True
        conversation["maj"] = datetime.now().isoformat(timespec="microseconds")
        return True

    def supprimer(self, identifiant):
        self._state[self._key]["conversations"].pop(identifiant, None)


class SupabaseUserHistory:
    TABLE = "user_conversations"

    def __init__(self, url, publishable_key, identite, token_provider, client_factory=None):
        if not isinstance(url, str) or not url.strip():
            raise ValueError("URL Supabase manquante.")
        if not isinstance(publishable_key, str) or not publishable_key.strip():
            raise ValueError("Clé publishable Supabase manquante.")
        if not callable(token_provider):
            raise ValueError("Fournisseur de jeton Auth0 manquant.")
        proprietaire_depuis_identite(identite)
        self._url = url.strip()
        self._publishable_key = publishable_key.strip()
        self._issuer, self._subject = identite
        self._token_provider = token_provider
        self._client_factory = client_factory

    @contextmanager
    def _client(self):
        jeton = self._token_provider()
        if not isinstance(jeton, str) or not jeton.strip():
            raise ConversationStorageError("Jeton Auth0 indisponible.")
        try:
            if self._client_factory is not None:
                client = self._client_factory(
                    self._url, self._publishable_key, jeton
                )
            else:
                from supabase import create_client
                from supabase.client import ClientOptions

                client = create_client(
                    self._url,
                    self._publishable_key,
                    options=ClientOptions(
                        auto_refresh_token=False,
                        persist_session=False,
                        postgrest_client_timeout=10,
                        postgrest_client_retry=False,
                    ),
                )
                client.postgrest.auth(jeton)
        except ImportError:
            raise ConversationStorageError(
                "Le SDK Supabase est absent de cet interpréteur Python. "
                "Réinstallez les dépendances depuis requirements.txt."
            ) from None
        except Exception:
            raise ConversationStorageError(
                "Connexion au stockage Supabase impossible."
            ) from None
        try:
            yield client
        finally:
            postgrest = getattr(client, "postgrest", None)
            fermer = getattr(postgrest, "aclose", None)
            if callable(fermer):
                fermer()

    def _executer(self, operation):
        try:
            with self._client() as client:
                return operation(client)
        except ConversationStorageError:
            raise
        except Exception:
            raise ConversationStorageError(
                "L'opération sur l'historique Supabase a échoué."
            ) from None

    @staticmethod
    def _donnees_reponse(reponse):
        donnees = getattr(reponse, "data", None)
        return donnees if isinstance(donnees, list) else []

    @staticmethod
    def _date_affichage(valeur):
        if not isinstance(valeur, str) or not valeur:
            return ""
        try:
            return datetime.fromisoformat(valeur.replace("Z", "+00:00")).astimezone(
                timezone.utc
            ).strftime("%d/%m/%Y %H:%M")
        except ValueError:
            return valeur

    def _payload(self, conversation):
        client_uuid = conversation.get("client_uuid")
        try:
            client_uuid = str(uuid.UUID(str(client_uuid)))
        except (ValueError, TypeError, AttributeError):
            client_uuid = str(uuid.uuid4())
        conversation["client_uuid"] = client_uuid
        return {
            "client_uuid": client_uuid,
            "owner_issuer": self._issuer,
            "owner_subject": self._subject,
            "title": str(conversation.get("titre") or "Revue de code"),
            "exchanges": conversation.get("echanges") or [],
            "github": conversation.get("github") or {},
            "pinned": bool(conversation.get("epingle")),
            "title_customized": bool(conversation.get("titre_personnalise")),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

    def enregistrer(self, conversation):
        github = conversation.get("github") or {}
        if not conversation.get("titre_personnalise"):
            revue = github.get("pr_review") or {}
            if revue:
                conversation["titre"] = historique.generer_titre(
                    pr_numero=revue.get("numero"), pr_titre=revue.get("titre")
                )
            else:
                premier = next(
                    (
                        echange
                        for echange in conversation.get("echanges", [])
                        if echange.get("code") or echange.get("nom_fichier")
                    ),
                    {},
                )
                rapport = premier.get("rapport") or {}
                conversation["titre"] = historique.generer_titre(
                    code=premier.get("code") or rapport.get("code_source", ""),
                    nom_fichier=premier.get("nom_fichier", ""),
                    langage=premier.get("code_langage")
                    or rapport.get("code_langage")
                    or "",
                    problemes=rapport.get("problemes"),
                )
        payload = self._payload(conversation)

        def sauvegarder(client):
            reponse = (
                client.table(self.TABLE)
                .upsert(
                    payload,
                    on_conflict="owner_issuer,owner_subject,client_uuid",
                )
                .select("id,created_at,updated_at")
                .execute()
            )
            lignes = self._donnees_reponse(reponse)
            if len(lignes) != 1:
                raise ConversationStorageError(
                    "Supabase n'a pas confirmé l'enregistrement."
                )
            ligne = lignes[0]
            conversation.update(
                {
                    "id": ligne["id"],
                    "cree": ligne.get("created_at"),
                    "maj": ligne.get("updated_at"),
                    "date": self._date_affichage(ligne.get("created_at")),
                }
            )
            return ligne["id"]

        return self._executer(sauvegarder)

    def importer_conversation(self, conversation):
        copie = copy.deepcopy(conversation)
        copie["id"] = None
        return self.enregistrer(copie)

    def lister(self, limite=None):
        def charger(client):
            requete = (
                client.table(self.TABLE)
                .select("id,title,exchanges,github,pinned,created_at,updated_at")
                .eq("owner_issuer", self._issuer)
                .eq("owner_subject", self._subject)
                .order("pinned", desc=True)
                .order("updated_at", desc=True)
                .order("id", desc=True)
            )
            if limite is not None:
                requete = requete.limit(limite)
            return [
                {
                    "id": ligne["id"],
                    "date": self._date_affichage(ligne.get("created_at")),
                    "maj": ligne.get("updated_at", ""),
                    "titre": ligne.get("title", ""),
                    "nb": len(ligne.get("exchanges") or [])
                    or int(bool((ligne.get("github") or {}).get("pr_review"))),
                    "epingle": bool(ligne.get("pinned")),
                    "est_pr": bool(
                        (ligne.get("github") or {}).get("pr_review")
                    ),
                }
                for ligne in self._donnees_reponse(requete.execute())
            ]

        return self._executer(charger)

    def charger(self, identifiant):
        def charger_un(client):
            reponse = (
                client.table(self.TABLE)
                .select(
                    "id,client_uuid,title,exchanges,github,pinned,created_at,"
                    "updated_at,title_customized"
                )
                .eq("id", identifiant)
                .eq("owner_issuer", self._issuer)
                .eq("owner_subject", self._subject)
                .limit(1)
                .execute()
            )
            lignes = self._donnees_reponse(reponse)
            if not lignes:
                return None
            ligne = lignes[0]
            return {
                "id": ligne["id"],
                "client_uuid": ligne["client_uuid"],
                "date": self._date_affichage(ligne.get("created_at")),
                "titre": ligne.get("title", ""),
                "echanges": ligne.get("exchanges") or [],
                "cree": ligne.get("created_at"),
                "maj": ligne.get("updated_at"),
                "epingle": bool(ligne.get("pinned")),
                "github": ligne.get("github") or {},
                "titre_personnalise": bool(ligne.get("title_customized")),
            }

        return self._executer(charger_un)

    def _modifier(self, identifiant, changements):
        changements["updated_at"] = datetime.now(timezone.utc).isoformat()

        def modifier(client):
            reponse = (
                client.table(self.TABLE)
                .update(changements)
                .eq("id", identifiant)
                .eq("owner_issuer", self._issuer)
                .eq("owner_subject", self._subject)
                .select("id")
                .execute()
            )
            return bool(self._donnees_reponse(reponse))

        return self._executer(modifier)

    def basculer_epingle(self, identifiant):
        conversation = self.charger(identifiant)
        if conversation is None:
            return False
        nouvel_etat = not conversation["epingle"]
        if self._modifier(identifiant, {"pinned": nouvel_etat}):
            return nouvel_etat
        return False

    def renommer(self, identifiant, titre):
        titre = " ".join(str(titre or "").split())
        if not titre:
            return False
        return self._modifier(
            identifiant,
            {"title": titre, "title_customized": True},
        )

    def supprimer(self, identifiant):
        def supprimer_un(client):
            reponse = (
                client.table(self.TABLE)
                .delete()
                .eq("id", identifiant)
                .eq("owner_issuer", self._issuer)
                .eq("owner_subject", self._subject)
                .select("id")
                .execute()
            )
            return bool(self._donnees_reponse(reponse))

        return self._executer(supprimer_un)


class FallbackConversationHistory:
    def __init__(self, primary, fallback, warning=None):
        self._primary = primary
        self._fallback = fallback
        self.avertissement = warning

    def _appeler(self, operation, *args):
        if self._primary is not None:
            try:
                return getattr(self._primary, operation)(*args)
            except ConversationStorageError as erreur:
                self.avertissement = str(erreur)
                self._primary = None
        return getattr(self._fallback, operation)(*args)

    def enregistrer(self, conversation):
        return self._appeler("enregistrer", conversation)

    def lister(self, limite=None):
        return self._appeler("lister", limite)

    def charger(self, identifiant):
        return self._appeler("charger", identifiant)

    def basculer_epingle(self, identifiant):
        return self._appeler("basculer_epingle", identifiant)

    def renommer(self, identifiant, titre):
        return self._appeler("renommer", identifiant, titre)

    def supprimer(self, identifiant):
        return self._appeler("supprimer", identifiant)

    def importer_conversation(self, conversation):
        if self._primary is None:
            raise ConversationStorageError(
                "La synchronisation Supabase doit être disponible pour importer."
            )
        try:
            return self._primary.importer_conversation(conversation)
        except ConversationStorageError as erreur:
            self.avertissement = str(erreur)
            self._primary = None
            raise


class GuestConversationTransferVault:
    TTL_SECONDS = 10 * 60

    def __init__(self, database_path, fernet_key, clock=time.time):
        if not isinstance(fernet_key, str) or not fernet_key.strip():
            raise ConversationStorageError(
                "La clé de chiffrement du transfert invité n'est pas configurée."
            )
        try:
            self._fernet = Fernet(fernet_key.strip().encode("ascii"))
        except (ValueError, UnicodeEncodeError):
            raise ConversationStorageError(
                "La clé de chiffrement du transfert invité est invalide."
            ) from None
        self._database_path = str(database_path)
        self._clock = clock

    def _connecter(self):
        from pathlib import Path

        Path(self._database_path).parent.mkdir(parents=True, exist_ok=True)
        connexion = sqlite3.connect(self._database_path, timeout=5)
        connexion.execute(
            """
            CREATE TABLE IF NOT EXISTS guest_conversation_transfers (
                ticket_hash TEXT PRIMARY KEY,
                encrypted_payload BLOB NOT NULL,
                expires_at REAL NOT NULL,
                claimed_issuer TEXT,
                claimed_subject TEXT
            )
            """
        )
        return connexion

    def creer(self, conversations):
        if not conversations:
            raise ConversationStorageError(
                "Aucune conversation invitée à transférer."
            )
        instant = self._clock()
        ticket = secrets.token_urlsafe(32)
        ticket_hash = hashlib.sha256(ticket.encode("ascii")).hexdigest()
        copies = []
        for conversation in conversations:
            copie = copy.deepcopy(conversation)
            if not copie.get("client_uuid"):
                copie["client_uuid"] = str(uuid.uuid4())
            copie["id"] = None
            copies.append(copie)
        chiffre = self._fernet.encrypt(
            json.dumps(copies, ensure_ascii=False).encode("utf-8")
        )
        with self._connecter() as connexion:
            connexion.execute(
                "DELETE FROM guest_conversation_transfers WHERE expires_at <= ?",
                (instant,),
            )
            connexion.execute(
                """
                INSERT INTO guest_conversation_transfers
                    (ticket_hash, encrypted_payload, expires_at)
                VALUES (?, ?, ?)
                """,
                (ticket_hash, chiffre, instant + self.TTL_SECONDS),
            )
        return ticket

    def importer(self, ticket, identite, importer_conversation):
        try:
            proprietaire_depuis_identite(identite)
        except (TypeError, ValueError):
            raise ConversationStorageError(
                "Une identité Auth0 vérifiée est requise pour le transfert."
            ) from None
        if not isinstance(ticket, str) or not ticket or len(ticket) > 128:
            raise ConversationStorageError("Code de transfert invalide ou expiré.")
        ticket_hash = hashlib.sha256(ticket.encode("utf-8")).hexdigest()
        issuer, subject = identite
        connexion = self._connecter()
        try:
            connexion.execute("BEGIN IMMEDIATE")
            ligne = connexion.execute(
                """
                SELECT encrypted_payload, expires_at, claimed_issuer,
                       claimed_subject
                FROM guest_conversation_transfers
                WHERE ticket_hash = ?
                """,
                (ticket_hash,),
            ).fetchone()
            if ligne is None or ligne[1] <= self._clock():
                connexion.execute(
                    "DELETE FROM guest_conversation_transfers WHERE ticket_hash = ?",
                    (ticket_hash,),
                )
                connexion.commit()
                raise ConversationStorageError(
                    "Code de transfert invalide ou expiré."
                )
            if ligne[2] is not None and (ligne[2], ligne[3]) != (
                issuer,
                subject,
            ):
                connexion.rollback()
                raise ConversationStorageError(
                    "Ce transfert est déjà associé à un autre compte."
                )
            connexion.execute(
                """
                UPDATE guest_conversation_transfers
                SET claimed_issuer = ?, claimed_subject = ?
                WHERE ticket_hash = ?
                """,
                (issuer, subject, ticket_hash),
            )
            connexion.commit()
            chiffre = ligne[0]
        finally:
            connexion.close()

        try:
            conversations = json.loads(self._fernet.decrypt(chiffre))
        except (InvalidToken, ValueError, TypeError):
            raise ConversationStorageError(
                "Le contenu chiffré du transfert n'est pas valide."
            ) from None
        try:
            for conversation in conversations:
                importer_conversation(conversation)
        except Exception:
            raise ConversationStorageError(
                "Le transfert a échoué; le code reste valable pour réessayer."
            ) from None
        with self._connecter() as connexion:
            connexion.execute(
                """
                DELETE FROM guest_conversation_transfers
                WHERE ticket_hash = ? AND claimed_issuer = ?
                    AND claimed_subject = ?
                """,
                (ticket_hash, issuer, subject),
            )
        return len(conversations)
