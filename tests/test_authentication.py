from agent.authentication import (
    auth0_est_configure,
    identite_oidc_authentifiee,
    jeton_id_auth0_disponible,
    lire_cle_transfert_invite,
    lire_configuration_supabase,
)


class JetonsOIDC:
    def __init__(self, values):
        self.values = values
        self.keys_lus = []

    def __getitem__(self, key):
        self.keys_lus.append(key)
        return self.values[key]


def test_auth0_exige_tous_les_secrets_oidc():
    configuration = {
        "auth": {
            "redirect_uri": "http://localhost:8501/oauth2callback",
            "cookie_secret": "secret-aleatoire",
            "auth0": {
                "client_id": "client-id",
                "client_secret": "client-secret",
                "server_metadata_url": "https://example.auth0.com/.well-known/openid-configuration",
            },
        }
    }

    assert auth0_est_configure(configuration)
    del configuration["auth"]["auth0"]["client_secret"]
    assert not auth0_est_configure(configuration)
    assert not auth0_est_configure({"auth": None})


def test_configuration_supabase_exige_url_et_cle_publishable():
    configuration = {
        "supabase": {
            "url": " https://project.example.supabase.co ",
            "publishable_key": " sb_publishable_test ",
        }
    }

    assert lire_configuration_supabase(configuration) == (
        "https://project.example.supabase.co",
        "sb_publishable_test",
    )
    assert lire_configuration_supabase({"supabase": {"url": "url"}}) is None
    assert lire_configuration_supabase(
        {"supabase": {"url": "url", "publishable_key": " "}}
    ) is None
    assert lire_configuration_supabase({"database": {"url": "postgresql://test"}}) is None


def test_cle_transfert_invite_est_lue_depuis_la_section_dediee():
    assert lire_cle_transfert_invite(
        {"guest_transfer": {"fernet_key": "  cle-de-test  "}}
    ) == "cle-de-test"
    assert lire_cle_transfert_invite({"guest_transfer": {"fernet_key": " "}}) is None
    assert lire_cle_transfert_invite({"other": {"fernet_key": "not-used"}}) is None


def test_identite_oidc_refuse_un_utilisateur_non_connecte_meme_avec_des_claims():
    assert identite_oidc_authentifiee(
        False, "https://tenant.auth0.com/", "identifiant-falsifie"
    ) is None


def test_identite_oidc_exige_issuer_et_sujet():
    assert identite_oidc_authentifiee(True, "", "utilisateur") is None
    assert identite_oidc_authentifiee(True, "https://tenant.auth0.com/", None) is None
    assert identite_oidc_authentifiee(
        True, " https://tenant.auth0.com/ ", " utilisateur-123 "
    ) == ("https://tenant.auth0.com/", "utilisateur-123")


def test_jeton_id_est_lu_uniquement_pour_un_utilisateur_connecte():
    jetons = JetonsOIDC({"id": "jeton-de-test-non-valide"})

    assert not jeton_id_auth0_disponible(False, jetons)
    assert jetons.keys_lus == []
    assert jeton_id_auth0_disponible(True, jetons)
    assert jetons.keys_lus == ["id"]


def test_jeton_id_absent_ou_vide_est_indisponible():
    assert not jeton_id_auth0_disponible(True, {})
    assert not jeton_id_auth0_disponible(True, {"id": ""})
    assert not jeton_id_auth0_disponible(True, {"id": None})
