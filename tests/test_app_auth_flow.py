import importlib.util
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import ANY, patch

import streamlit as st
from streamlit.testing.v1 import AppTest


SECRETS_DE_TEST = {
    "auth": {
        "redirect_uri": "http://example.test/oauth2callback",
        "cookie_secret": "cookie-secret-for-tests",
        "auth0": {
            "client_id": "test-client",
            "client_secret": "test-secret",
            "server_metadata_url": (
                "https://example.test/.well-known/openid-configuration"
            ),
        },
    },
    "supabase": {"url": "", "publishable_key": ""},
}
APP_PATH = Path(__file__).resolve().parents[1] / "app.py"
ORIGINAL_FIND_SPEC = importlib.util.find_spec


def _find_spec_pour_test(nom, *args, **kwargs):
    if nom == "authlib":
        return object()
    return ORIGINAL_FIND_SPEC(nom, *args, **kwargs)


def _utilisateur(connecte=False, jetons=None):
    claims = {"iss": "https://example.test/", "sub": "auth0|test-user"}
    return SimpleNamespace(
        is_logged_in=connecte,
        tokens=jetons or {},
        get=claims.get,
    )


def _executer_app(utilisateur):
    with patch.object(st, "secrets", SECRETS_DE_TEST), patch.object(
        st, "user", utilisateur
    ):
        return AppTest.from_file(APP_PATH, default_timeout=60).run()


def test_visiteur_ouvre_directement_le_chat_sans_etape_invite():
    app = _executer_app(_utilisateur())

    assert not app.exception
    assert len(app.chat_input) == 1
    assert "Continuer sans compte" not in [button.label for button in app.button]


def test_theme_est_clair_par_defaut_et_le_bouton_conserve_le_choix_en_session():
    app = _executer_app(_utilisateur())

    assert app.session_state["theme"] == "light"
    app.button(key="theme-toggle").click().run()
    assert app.session_state["theme"] == "dark"
    app.button(key="theme-toggle").click().run()
    assert app.session_state["theme"] == "light"


def test_invite_peut_analyser_du_code_depuis_le_chat():
    app = _executer_app(_utilisateur())

    app.chat_input[0].set_value("print('analyse invitée')").run()

    assert not app.exception
    assert len(app.chat_message) >= 2
    assert not app.error


def test_analyse_affiche_le_langage_sans_message_repetitif_sur_les_tests():
    app = _executer_app(_utilisateur())

    app.chat_input[0].set_value("print('langage détecté')").run()

    assert not app.exception
    assert any("Langage détecté : Python" in item.value for item in app.caption)
    texte_affiche = "\n".join(item.value for item in app.markdown)
    assert "Tests et couverture · non exécutés" not in texte_affiche
    assert "Aucun test ni mesure de couverture n’est lancé." not in texte_affiche


def test_question_generale_ne_demande_pas_de_choisir_un_langage():
    app = _executer_app(_utilisateur())

    app.chat_input[0].set_value(
        "Explique la différence entre Auth0 et Supabase."
    ).run()

    assert not app.exception
    assert not app.selectbox
    assert any(
        "questions générales" in item.value.lower()
        for item in app.error
    )


def test_connexion_auth0_simulee_retourne_au_chat():
    utilisateur = _utilisateur()
    appels_connexion = []

    def simuler_login(provider):
        appels_connexion.append(provider)
        utilisateur.is_logged_in = True

    with patch.object(st, "secrets", SECRETS_DE_TEST), patch.object(
        st, "user", utilisateur
    ), patch.object(st, "login", side_effect=simuler_login), patch(
        "importlib.util.find_spec", side_effect=_find_spec_pour_test
    ):
        app = AppTest.from_file(APP_PATH, default_timeout=60).run()
        app.button(key="main-login").click().run()

    assert appels_connexion == ["auth0"]
    assert not app.exception
    assert len(app.chat_input) == 1


def test_compte_sans_configuration_supabase_peut_utiliser_le_chat():
    app = _executer_app(_utilisateur(connecte=True))

    assert not app.exception
    assert len(app.chat_input) == 1
    assert not any("Espace personnel indisponible" in error.value for error in app.error)
    assert not any("Supabase" in item.value for item in app.caption)
    assert any(
        "Historique personnel Supabase indisponible" in item.value
        for item in app.warning
    )


def test_compte_utilise_url_et_cle_publishable_supabase_configurees():
    utilisateur = _utilisateur(connecte=True)
    secrets = {
        **SECRETS_DE_TEST,
        "supabase": {
            "url": "https://project.example.supabase.co",
            "publishable_key": "sb_publishable_test",
        },
    }
    with patch.object(st, "secrets", secrets), patch.object(
        st, "user", utilisateur
    ), patch("agent.conversation_storage.SupabaseUserHistory") as stockage:
        stockage.return_value.lister.return_value = []
        app = AppTest.from_file(APP_PATH, default_timeout=60).run()

    assert not app.exception
    stockage.assert_called_once_with(
        "https://project.example.supabase.co",
        "sb_publishable_test",
        ("https://example.test/", "auth0|test-user"),
        ANY,
    )
    stockage.return_value.lister.assert_called_once()
    assert not any("Supabase" in item.value for item in app.caption)


def test_deconnexion_revient_au_chat_invite():
    utilisateur = _utilisateur(connecte=True)
    appels_deconnexion = []

    def simuler_logout():
        appels_deconnexion.append(True)
        utilisateur.is_logged_in = False

    with patch.object(st, "secrets", SECRETS_DE_TEST), patch.object(
        st, "user", utilisateur
    ), patch.object(st, "logout", side_effect=simuler_logout):
        app = AppTest.from_file(APP_PATH, default_timeout=60).run()
        app.button(key="sidebar-logout").click().run()

    assert appels_deconnexion == [True]
    assert not app.exception
    assert len(app.chat_input) == 1
    assert any("mode invité" in item.value.lower() for item in app.caption)
