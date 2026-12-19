import hashlib


def auth0_est_configure(secrets):
    if not callable(getattr(secrets, "get", None)):
        return False
    auth = secrets.get("auth", {})
    if not callable(getattr(auth, "get", None)):
        return False
    auth0 = auth.get("auth0", {})
    if not callable(getattr(auth0, "get", None)):
        return False
    champs_requis = (
        (auth, "redirect_uri"),
        (auth, "cookie_secret"),
        (auth0, "client_id"),
        (auth0, "client_secret"),
        (auth0, "server_metadata_url"),
    )
    return all(
        isinstance(section.get(champ), str) and section.get(champ).strip()
        for section, champ in champs_requis
    )


def lire_configuration_supabase(secrets):
    if not callable(getattr(secrets, "get", None)):
        return None
    supabase = secrets.get("supabase", {})
    if not callable(getattr(supabase, "get", None)):
        return None
    url = supabase.get("url")
    cle_publishable = supabase.get("publishable_key")
    if not all(
        isinstance(valeur, str) and valeur.strip()
        for valeur in (url, cle_publishable)
    ):
        return None
    return url.strip(), cle_publishable.strip()


def lire_cle_transfert_invite(secrets):
    if not callable(getattr(secrets, "get", None)):
        return None
    transfert = secrets.get("guest_transfer", {})
    if not callable(getattr(transfert, "get", None)):
        return None
    cle = transfert.get("fernet_key")
    return cle.strip() if isinstance(cle, str) and cle.strip() else None


def identite_oidc_authentifiee(connecte, issuer, sujet):
    if not connecte:
        return None
    if not isinstance(issuer, str) or not issuer.strip():
        return None
    if not isinstance(sujet, str) or not sujet.strip():
        return None
    return issuer.strip(), sujet.strip()


def jeton_id_auth0_disponible(connecte, jetons):
    if not connecte or jetons is None:
        return False
    try:
        jeton_id = jetons["id"]
    except (KeyError, TypeError):
        return False
    return isinstance(jeton_id, str) and bool(jeton_id.strip())


def determiner_mode_acces(connecte, identite, mode_invite):
    if connecte:
        return "utilisateur" if identite is not None else "invalide"
    return "invite"


def proprietaire_depuis_identite(identite):
    issuer, sujet = identite
    if not isinstance(issuer, str) or not issuer.strip():
        raise ValueError("Issuer OIDC manquant.")
    if not isinstance(sujet, str) or not sujet.strip():
        raise ValueError("Sujet OIDC manquant.")
    return hashlib.sha256(
        f"{issuer.strip()}\0{sujet.strip()}".encode("utf-8")
    ).hexdigest()


def preparer_portee_session(session_state, portee):
    if session_state.get("_codelens_scope") == portee:
        return
    cles_application = {
        "conv",
        "edition",
        "interface_mode",
        "pr_error",
        "flash",
        "defiler",
        "action_historique",
        "axes_revue",
        "_codelens_guest_history",
        "_codelens_user_history",
        "_codelens_transfer_ticket",
        "_codelens_transfer_error",
        "_codelens_clear_transfer_code",
        "guest-transfer-code",
    }
    for cle in list(session_state.keys()):
        if cle in cles_application or cle.startswith("texte_edition_"):
            session_state.pop(cle, None)
    session_state["_codelens_scope"] = portee


def preparer_deconnexion_session(session_state):
    session_state.pop("_codelens_guest_mode", None)
    preparer_portee_session(session_state, "signed_out")
