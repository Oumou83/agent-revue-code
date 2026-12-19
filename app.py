# app.py
# Interface web de l'agent de revue de code, organisée comme une conversation :
# - les échanges (code envoyé + réponse de l'agent) s'empilent dans la partie centrale ;
# - le code envoyé peut être modifié dans son message ; les versions précédentes restent archivées ;
# - le compositeur en bas accepte le code collé et les fichiers importés ;
# - une conversation accepte jusqu'à 12 requêtes, se supprime après confirmation, et reste
#   disponible dans l'historique classé par dernière activité.
# Lancement :  streamlit run app.py

import html
import importlib.util
import json
import logging
import os
import re
import uuid
from pathlib import Path

import requests
import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from agent.authentication import (
    auth0_est_configure,
    determiner_mode_acces,
    identite_oidc_authentifiee,
    lire_cle_transfert_invite,
    lire_configuration_supabase,
    preparer_deconnexion_session,
    preparer_portee_session,
    proprietaire_depuis_identite,
)
from agent import github_client, historique
from agent.conversation_storage import (
    ConversationStorageError,
    FallbackConversationHistory,
    GuestConversationTransferVault,
    SessionGuestHistory,
    SupabaseUserHistory,
)
from agent.fusion import (
    bilan_final, categorie_libelle, preparer_rapport_affichage, redacter_secret,
)
from agent.langages import LANGAGES, ressemble_a_du_code
from agent.github_review import analyser_pull_request as examiner_pull_request
from agent.pipeline import ErreurAnalyse, LangageNonReconnu, analyser
from agent.rapport_pdf import generer_pdf, generer_pdf_revue_pr

MAX_REQUETES = 12
ETIQUETTES_ANALYSE = {
    "Chargement du code": "Préparation de l'analyse...",
    "Analyse en cours": "Analyse du code en cours...",
    "Vérification de la syntaxe": "Vérification des problèmes détectés...",
    "Génération du rapport": "Génération du rapport...",
}

st.set_page_config(page_title="CodeLens AI", layout="wide")

try:
    auth0_configure = auth0_est_configure(st.secrets)
except StreamlitSecretNotFoundError:
    auth0_configure = False


def ouvrir_connexion_auth0():
    st.session_state.pop("_codelens_guest_mode", None)
    if st.session_state.get("_codelens_transfer_ticket"):
        return
    historique_invite = st.session_state.get("_codelens_guest_history", {})
    conversations = list(historique_invite.get("conversations", {}).values())
    if conversations:
        try:
            coffre = creer_coffre_transfert()
            st.session_state["_codelens_transfer_ticket"] = coffre.creer(
                conversations
            )
        except ConversationStorageError as erreur:
            st.session_state["_codelens_transfer_error"] = str(erreur)
        return
    st.login("auth0")


def poursuivre_connexion_auth0():
    st.session_state.pop("_codelens_transfer_ticket", None)
    st.login("auth0")


def creer_coffre_transfert():
    chemin = Path(__file__).resolve().parent / "donnees" / "transferts_invite.sqlite"
    return GuestConversationTransferVault(
        chemin, lire_cle_transfert_invite(st.secrets)
    )


def jeton_id_pour_supabase():
    if not utilisateur_connecte:
        return None
    try:
        return st.user.tokens["id"]
    except (AttributeError, KeyError, TypeError):
        return None


def deconnecter():
    preparer_deconnexion_session(st.session_state)
    st.logout()


authlib_disponible = importlib.util.find_spec("authlib") is not None
utilisateur_connecte = auth0_configure and st.user.is_logged_in
identite_utilisateur = None

if utilisateur_connecte:
    identite_utilisateur = identite_oidc_authentifiee(
        st.user.is_logged_in,
        st.user.get("iss"),
        st.user.get("sub"),
    )
    if identite_utilisateur is None:
        st.title("Connexion non vérifiée")
        st.error("Les informations d'identité Auth0 sont incomplètes. Reconnectez-vous.")
        st.button("Se déconnecter", on_click=deconnecter)
        st.stop()

mode_acces = determiner_mode_acces(
    utilisateur_connecte,
    identite_utilisateur,
    st.session_state.get("_codelens_guest_mode", False),
)

if mode_acces == "utilisateur":
    portee_session = "user:" + proprietaire_depuis_identite(identite_utilisateur)
    preparer_portee_session(st.session_state, portee_session)
    historique_session = SessionGuestHistory(
        st.session_state, key="_codelens_user_history"
    )
    configuration_supabase = lire_configuration_supabase(st.secrets)
    primaire = None
    avertissement_stockage = None
    if configuration_supabase is not None:
        url_supabase, cle_publishable = configuration_supabase
        primaire = SupabaseUserHistory(
            url_supabase,
            cle_publishable,
            identite_utilisateur,
            jeton_id_pour_supabase,
        )
    else:
        avertissement_stockage = (
            "Historique personnel Supabase indisponible : configurez l'URL et "
            "la clé publishable."
        )
    stockage_conversations = FallbackConversationHistory(
        primaire, historique_session, avertissement_stockage
    )
else:
    preparer_portee_session(st.session_state, "guest")
    stockage_conversations = SessionGuestHistory(st.session_state)


# Le jeton GitHub est facultatif pour les dépôts privés.
if "GITHUB_TOKEN" not in os.environ:
    try:
        os.environ["GITHUB_TOKEN"] = st.secrets["GITHUB_TOKEN"]
    except Exception:
        pass
EXTENSIONS = [e.lstrip(".") for langage in LANGAGES.values() for e in langage.extensions]

# Couleurs de gravité : utilisées uniquement à l'intérieur des rapports
GRAVITE_COULEUR = {"Critique": "#B42318", "Élevé": "#C4320A", "Moyen": "#B54708", "Faible": "#067647"}
LOGO_SVG = """
<svg class="logo-mark" viewBox="0 0 52 52" role="img" aria-label="CodeLens AI">
  <rect x="1" y="1" width="50" height="50" rx="15" fill="#142D4E"/>
  <path d="m17 16-8 10 8 10m7-20-5 20" fill="none" stroke="#72D6C8"
        stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>
  <circle cx="34" cy="21" r="9" fill="#F4F7FA" stroke="#147D75" stroke-width="2.8"/>
  <path d="m40.5 27.5 6 6" fill="none" stroke="#72D6C8"
        stroke-width="3.2" stroke-linecap="round"/>
</svg>
"""

st.markdown("""
<style>
:root {--navy:#142D4E; --teal:#147D75; --canvas:#F4F7FA; --white:#FFFFFF;
       --surface:#FFFFFF; --surface-raised:#FFFFFF; --surface-muted:#F4F7FA;
       --surface-accent:#F0F7F6; --surface-hover:#EFF7F6; --border-hover:#CBD5E1;
       --muted:#64748B; --border:#E2E8F0;
       --evidence-mark:#FEF3C7; --evidence-mark-text:#78350F;}
html, body, [class*="css"] {font-family: Inter, ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;}
[data-testid="stAppViewContainer"] {background:var(--white);}
[data-testid="stHeader"] {background:transparent;}
.block-container {max-width:1320px; padding:2rem 2.4rem 1rem;}
[data-testid="stMainBlockContainer"] {padding-bottom:12rem !important;}
[data-testid="stSidebar"] {background:var(--canvas); border-right:1px solid var(--border);}
[data-testid="stSidebarUserContent"] {padding:1.15rem .9rem .9rem;}
[data-testid="stSidebar"] [data-testid="stButton"] button {border-radius:10px;}
[data-testid="stBaseButton-primary"] {background:linear-gradient(110deg,#16B8AA,#16A085);
    border-color:#16A085; color:#06231F;}
[data-testid="stBaseButton-primary"]:hover {background:linear-gradient(110deg,#32D4C5,#21B18E);
    border-color:#21B18E; color:#06231F;}
.logo-agent {display:flex; align-items:center; gap:13px; margin:-.15rem 0 .85rem; color:var(--navy);}
.logo-mark {width:54px; height:54px; flex:none;}
.logo-agent strong {display:block; font-size:1.42rem; line-height:1.1; letter-spacing:-.025em;}
.logo-agent small {display:block; margin-top:5px; color:var(--muted); font-size:.78rem; font-weight:450;}
.sidebar-section {display:block; box-sizing:border-box; margin:0; padding:.55rem 0 .6rem;
                  min-height:1.2rem; color:var(--muted); font-size:.72rem; line-height:1.3;
                  font-weight:700; letter-spacing:.08em; text-transform:uppercase;}
.empty-state {max-width:930px; margin:5vh auto 0; text-align:center;}
.empty-state h1 {color:var(--navy); font-size:2.65rem; letter-spacing:-.045em; font-weight:720;}
.empty-state p {color:var(--muted); font-size:1.05rem; line-height:1.65;}
.home-cards {max-width:1050px; margin:2rem auto 0;}
[class*="st-key-home-code-card"], [class*="st-key-home-pr-card"] {
    min-height:260px; padding:1.3rem 1.35rem 1rem; border:1px solid var(--border);
    border-radius:18px; background:var(--surface); transition:border-color .15s, box-shadow .15s;
}
[class*="st-key-home-code-card"]:hover, [class*="st-key-home-pr-card"]:hover {
    border-color:#36BFB2; box-shadow:0 8px 26px #14B8A61A;
}
[class*="st-key-home-code-card"] [data-testid="stButton"] button,
[class*="st-key-home-pr-card"] [data-testid="stButton"] button {
    min-height:2.8rem; justify-content:center; border:0; border-radius:11px;
    background:linear-gradient(110deg,#16B8AA,#16A085); color:#06231F;
    font-weight:680; padding:.45rem .8rem; margin-top:.4rem;
}
[class*="st-key-home-code-card"] [data-testid="stButton"] button:hover,
[class*="st-key-home-pr-card"] [data-testid="stButton"] button:hover {
    background:linear-gradient(110deg,#32D4C5,#21B18E); color:#06231F;
}
[class*="st-key-home-code-card"] [data-testid="stMarkdownContainer"] p,
[class*="st-key-home-pr-card"] [data-testid="stMarkdownContainer"] p {
    color:var(--muted); font-size:.88rem; line-height:1.5;
}
.home-card-heading {display:flex; align-items:center; gap:.9rem; margin:.05rem 0 .75rem;}
.home-card-icon {display:grid; place-items:center; width:2.65rem; height:2.65rem;
    flex:none; border:1px solid #2DD4BF55; border-radius:13px; background:#14B8A615;
    color:#0F9F93; font-size:1.3rem;}
.home-card-heading h2 {margin:0; color:var(--navy); font-size:1.2rem; letter-spacing:-.02em;}
.home-card-description {min-height:3.3rem; color:var(--muted); font-size:.9rem; line-height:1.55;}
.home-card-tags {display:flex; flex-wrap:wrap; gap:.4rem; margin:.9rem 0 .8rem;}
.home-card-tags span {
    padding:.3rem .55rem; border:1px solid var(--border); border-radius:999px;
    color:var(--muted); font-size:.72rem; white-space:nowrap;
}
.home-card-tags span {background:var(--surface-accent); border-color:#D6EEEA; color:#176C66;}
.st-key-analysis-scopes {max-width:1050px; margin:1.2rem auto 0; padding:1rem 1.15rem;
    border:1px solid var(--border); border-radius:16px; background:var(--surface-muted);}
.scope-title {margin:0 0 .2rem; color:var(--navy); font-size:.94rem; font-weight:680;}
[data-testid="stPills"] [role="option"] {border-radius:999px;}
[data-testid="stChatInput"] {max-width:900px; margin:0 auto;}
[data-testid="stChatInput"] textarea {min-height:65px; border-radius:14px !important;}
[data-testid="stChatInput"] > div {border:1px solid #2DD4BF80; border-radius:16px;
    box-shadow:0 3px 14px #14B8A615; background:var(--surface);}
[data-testid="stChatInput"] > div:focus-within {border-color:var(--teal);
    box-shadow:0 0 0 1px var(--teal), 0 3px 12px #142D4E0A;}
.composer-hint {max-width:900px; margin:.2rem auto 0; color:var(--muted); font-size:.74rem; text-align:center;}
.titre-conversation {color:var(--navy); font-size:1.05rem; font-weight:680; margin:0 0 .25rem;}
.infos {color:var(--muted); font-size:.82rem;}
[data-testid="stChatMessage"] {border:0; padding:.7rem 0;}
[data-testid="stChatMessage"] [data-testid="stMarkdown"] {line-height:1.65;}
[data-testid="stChatMessage"] [data-testid="stCode"] {border-radius:12px;}
[data-testid="stChatMessage"] [data-testid="stChatMessageContent"] {border-radius:16px;}
[class*="st-key-code-status-"] {border:0 !important; background:transparent !important; padding:0 !important;}
[class*="st-key-finding-card-"] {
    margin:1.5rem 0 1.75rem; padding:0 !important; border:0 !important;
    border-radius:0 !important; background:transparent !important;
}
[class*="st-key-user-bubble"] [data-testid="stChatMessage"] {
    background:var(--surface-muted); border:1px solid var(--border); border-radius:16px;
    padding:.55rem .75rem; margin-left:auto;
}
[class*="st-key-history-item"] {
    box-sizing:border-box; margin:.04rem 0; padding:.06rem .14rem .02rem;
    background:var(--surface); border:1px solid var(--border); border-radius:12px;
    transition:border-color .15s, box-shadow .15s;
}
[class*="st-key-history-item"]:hover {
    border-color:var(--border-hover); box-shadow:0 2px 8px #142D4E0A;
}
[class*="st-key-history-item"] [data-testid="stColumn"] > [data-testid="stVerticalBlock"] {
    gap:.08rem !important;
}
[class*="st-key-history-item"] [data-testid="stPopover"] > button {
    min-width:1.85rem; width:1.85rem; height:1.85rem; min-height:1.85rem;
    border:0; color:var(--muted); background:transparent; border-radius:8px; padding:0;
}
[class*="st-key-history-item"] [data-testid="stHorizontalBlock"] {flex-wrap:nowrap !important;}
[class*="st-key-history-item"] [data-testid="stColumn"]:first-child {
    flex:1 1 0% !important; width:0 !important; min-width:0 !important;}
[class*="st-key-history-item"] [data-testid="stColumn"]:last-child {
    flex:0 0 34px !important; width:34px !important; min-width:34px !important;}
[class*="st-key-history-item"] [data-testid="stPopover"] button:hover {background:var(--surface-hover); color:var(--teal);}
[data-testid="stPopoverBody"] {width:176px !important; min-width:176px !important;
    padding:.35rem !important; border-radius:13px !important; box-shadow:0 8px 22px #142D4E18 !important;}
[data-testid="stPopoverBody"] [data-testid="stButton"] {width:100%;}
[data-testid="stPopoverBody"] [data-testid="stButton"] button {width:100%; min-height:1.95rem;
    justify-content:flex-start; border:0; padding:.35rem .55rem; white-space:nowrap; font-size:.88rem;}
[class*="st-key-history-item"] [data-testid="stButton"] button {justify-content:flex-start;
    text-align:left; white-space:normal; overflow-wrap:anywhere; line-height:1.24;
    height:auto; border:0; min-height:1.65rem; padding:.16rem .42rem;}
[class*="st-key-history-item"] [data-testid="stButton"] button[kind="tertiary"] {
    color:var(--navy); background:transparent;}
[class*="st-key-history-item"] [data-testid="stCaptionContainer"] p {
    margin:-.12rem .42rem .04rem; color:var(--muted); font-size:.68rem; line-height:1.12;}
.st-key-history-list {
    max-height:calc(100vh - 265px); overflow-y:auto; overflow-x:hidden;
    gap:.14rem !important; overscroll-behavior:contain;
    padding-right:.18rem; scrollbar-width:thin; scrollbar-color:#AAB8C8 transparent;
}
.st-key-history-list::-webkit-scrollbar {width:6px;}
.st-key-history-list::-webkit-scrollbar-thumb {background:#AAB8C8; border-radius:8px;}
.sidebar-footer {margin-top:.65rem; padding-top:.7rem; border-top:1px solid var(--border);}
.sidebar-footer-row {display:flex; align-items:center; justify-content:space-between; gap:.6rem;}
.sidebar-profile {display:flex; align-items:center; gap:.55rem; min-width:0;
    color:var(--navy); font-size:.78rem; font-weight:620;}
.profile-avatar {display:grid; place-items:center; width:2rem; height:2rem; flex:none;
    border:1px solid #2DD4BF66; border-radius:50%; background:#14B8A61A; color:#16A085;}
.github-status {margin:.35rem 0 0; color:var(--muted); font-size:.7rem;}
.sidebar-section:not(:first-child) {margin-top:.55rem;}
.sidebar-section {margin-bottom:.28rem;}
[class*="st-key-code-block-"] {position:relative;}
[class*="st-key-code-block-"] [data-testid="stCode"] pre {
    padding-right:3rem !important;
}
[class*="st-key-code-block-"] [data-testid="stCodeBlock"] {
    position:relative;
}
[class*="st-key-code-block-"] [data-testid="stCodeBlock"] button[aria-label="Copy to clipboard"],
[class*="st-key-code-block-"] [data-testid="stCode"] button[aria-label="Copy to clipboard"] {
    position:absolute !important;
    top:.45rem !important;
    right:.45rem !important;
    z-index:4;
    width:2.15rem !important;
    height:2.15rem !important;
    min-height:2.15rem !important;
    opacity:0;
    transition:opacity .15s ease;
}
[class*="st-key-code-block-"]:hover [data-testid="stCodeBlock"] button[aria-label="Copy to clipboard"],
[class*="st-key-code-block-"]:hover [data-testid="stCode"] button[aria-label="Copy to clipboard"],
[class*="st-key-code-block-"]:focus-within [data-testid="stCodeBlock"] button[aria-label="Copy to clipboard"],
[class*="st-key-code-block-"]:focus-within [data-testid="stCode"] button[aria-label="Copy to clipboard"] {
    opacity:1;
}
[class*="st-key-code-actions-"] {
    position:absolute !important; top:.4rem; right:.45rem; bottom:auto; z-index:3;
    width:max-content; opacity:0; pointer-events:none; transition:opacity .15s ease;
}
[class*="st-key-code-actions-"][class*="-modify"] {
    position:absolute !important; top:.45rem; right:2.75rem; bottom:auto; z-index:5;
    width:2.15rem; opacity:0; pointer-events:none;
}
[class*="st-key-code-block-"]:hover [class*="st-key-code-actions-"][class*="-modify"],
[class*="st-key-code-block-"]:focus-within [class*="st-key-code-actions-"][class*="-modify"] {
    opacity:1; pointer-events:auto;
}
[class*="st-key-code-block-"]:hover [class*="st-key-code-actions-"],
[class*="st-key-code-block-"]:focus-within [class*="st-key-code-actions-"] {
    opacity:1; pointer-events:auto;
}
[class*="st-key-code-actions-"] [data-testid="stHorizontalBlock"] {
    width:max-content !important; gap:.3rem !important; flex-wrap:nowrap !important;
}
[class*="st-key-code-actions-"] [data-testid="column"] {
    flex:0 0 2.25rem !important; width:2.25rem !important; min-width:2.25rem !important;
}
[class*="st-key-code-actions-"] [data-testid="stButton"] button,
.copy-control button {
    display:flex; align-items:center; justify-content:center;
    width:2.15rem !important; height:2.15rem; min-height:2.15rem !important;
    padding:0 !important; border:1px solid var(--border); border-radius:9px;
    background:var(--white); color:var(--muted); box-shadow:0 1px 4px #142D4E12;
}
[class*="st-key-code-actions-"] [data-testid="stButton"] button p {
    position:absolute; width:1px; height:1px; padding:0; margin:-1px;
    overflow:hidden; clip:rect(0,0,0,0); white-space:nowrap; border:0;
}
[class*="st-key-code-actions-"] [data-testid="stButton"] button:hover,
.copy-control button:hover {
    color:var(--teal); border-color:#B8D7D3; background:var(--canvas);
}
.copy-control button svg {
    width:17px; height:17px; fill:none; stroke:currentColor; stroke-width:1.7;
    stroke-linecap:round; stroke-linejoin:round;
}
.copy-control button:focus-visible,
[class*="st-key-code-actions-"] button:focus-visible {
    outline:2px solid var(--teal); outline-offset:2px;
}
.evidence-meta {display:flex; align-items:center; flex-wrap:wrap; gap:.35rem .75rem;
    margin:.2rem 0 .55rem; color:var(--muted); font-size:.82rem;}
.evidence-meta strong {color:var(--navy); font-weight:650;}
.evidence-trigger {margin:.2rem 0 .45rem; color:var(--muted); font-size:.82rem;}
.evidence-trigger mark {background:var(--evidence-mark); color:var(--evidence-mark-text);
    border-radius:3px; padding:.08rem .22rem; font-family:ui-monospace, SFMono-Regular, Consolas, monospace;}
.st-key-theme-toggle {display:flex; justify-content:flex-end; margin-top:.25rem;}
.st-key-theme-toggle button {
    width:2.5rem; height:2.5rem; min-height:2.5rem; padding:0;
    justify-content:center; border-radius:50%;
}
[class*="st-key-history-item"] [data-testid="stButton"] button[kind="primary"] {
    background:var(--teal) !important; color:#fff !important; font-weight:650;}
[class*="st-key-history-item"] [data-testid="stButton"] button[kind="primary"]:hover {
    background:#116B64 !important;}
[data-testid="stExpander"] {border:1px solid var(--border); border-radius:12px; background:var(--surface);}
[data-testid="stDownloadButton"] button {background:transparent; border:0; color:var(--muted);
    font-size:.82rem; padding:.35rem .6rem;}
[data-testid="stDownloadButton"] button:hover {background:var(--surface-hover); color:var(--navy);}
div[class*="st-key-message-actions"] [data-testid="stButton"] button {
    background:var(--surface); border:1px solid var(--border); border-radius:9px; color:var(--muted);
    font-size:.82rem; padding:.35rem .6rem; min-height:2.25rem;}
div[class*="st-key-message-actions"] [data-testid="stButton"] button:hover {
    background:var(--surface-hover); border-color:#B8D7D3; color:var(--teal);}
div[class*="st-key-edition-zone"] [data-testid="stButton"] button {
    min-height:2.25rem; border-radius:10px; white-space:nowrap;}
.pr-header {padding:1.25rem 1.4rem; border:1px solid var(--border); border-radius:16px;
    background:var(--surface); margin:.75rem 0 1.5rem;}
.pr-header h2 {color:var(--navy); font-size:1.35rem; margin:.2rem 0 .65rem;}
.pr-meta {color:var(--muted); font-size:.88rem; line-height:1.7;}
.pr-file-title {color:var(--navy); font-weight:620;}
[class*="st-key-pr-form"] {max-width:720px; margin:2rem auto; padding:1.5rem;
    background:var(--surface); border:1px solid var(--border); border-radius:18px;}
@media (max-width: 700px) {
    .block-container {padding:1.2rem .85rem .75rem;}
    .empty-state {margin:4vh auto 0;}
    .empty-state h1 {font-size:1.9rem;}
    .empty-state p {font-size:.96rem;}
    .home-cards {margin-top:.9rem;}
    [class*="st-key-home-code-card"], [class*="st-key-home-pr-card"] {min-height:220px; padding:.9rem;}
    .pr-form {padding:1rem;}
    .composer-hint {font-size:.68rem;}
}
@media (hover: none) {
    [class*="st-key-code-actions-"] {opacity:1; pointer-events:auto;}
}
@media (max-width: 420px) {
    [class*="st-key-home-cards"] [data-testid="stHorizontalBlock"] {flex-direction:column;}
    [class*="st-key-home-cards"] [data-testid="column"] {width:100%; flex:1 1 100%; min-width:0;}
    [class*="st-key-home-code-card"], [class*="st-key-home-pr-card"] {min-height:100px;}
    [class*="st-key-pr-form"] {padding:1rem;}
}
</style>
""", unsafe_allow_html=True)

# The session owns the choice; a valid URL value remains available for shared links.
if "theme" not in st.session_state:
    theme_param = st.query_params.get("theme")
    st.session_state.theme = theme_param if theme_param in {"light", "dark"} else "light"
if st.session_state.theme == "dark":
    st.markdown("""
    <style>
    :root {
        color-scheme: dark;
        --navy:#E2E8F0; --teal:#2DD4BF; --canvas:#111B2E; --white:#0B1220;
        --surface:#111B2E; --surface-raised:#162235; --surface-muted:#111B2E;
        --surface-accent:#0D322F; --surface-hover:#20334A; --border-hover:#35465E;
        --muted:#A7B4C7; --border:#29384E;
        --evidence-mark:#604C20; --evidence-mark-text:#FEF3C7;
    }
    [data-testid="stApp"], [data-testid="stAppViewContainer"], [data-testid="stMain"],
    [data-testid="stBottom"], [data-testid="stBottomBlockContainer"] {
        background:#0B1220 !important; color:#E2E8F0;
    }
    [data-testid="stSidebar"] {background:#111B2E !important; border-color:#29384E;}
    [data-testid="stMarkdownContainer"], [data-testid="stMarkdownContainer"] p,
    [data-testid="stChatMessage"], [data-testid="stCaptionContainer"] p,
    [data-testid="stWidgetLabel"] p, label {color:#D7E0EC;}
    [data-testid="stChatInput"] > div, [data-testid="stChatInput"] textarea,
    [data-testid="stTextArea"] textarea, [data-testid="stTextInput"] input,
    [data-testid="stSelectbox"] [role="combobox"] {
        background:#111B2E !important; color:#E2E8F0 !important; border-color:#35465E !important;
    }
    [data-testid="stChatInput"] textarea::placeholder, textarea::placeholder,
    input::placeholder {color:#91A0B5 !important;}
    [data-testid="stExpander"], [class*="st-key-home-code-card"],
    [class*="st-key-home-pr-card"], [class*="st-key-history-item"],
    [class*="st-key-pr-form"], .pr-header,
    [class*="st-key-analysis-scopes"],
    [class*="st-key-user-bubble"] [data-testid="stChatMessage"] {
        background:#111B2E !important; border-color:#29384E !important; color:#E2E8F0;
    }
    [data-testid="stPopoverBody"], [data-testid="stPopoverBody"] > div {
        background:var(--surface-raised) !important; border-color:#35465E !important; color:#E2E8F0;
    }
    [data-testid="stBaseButton-secondary"], [data-testid="stBaseButton-tertiary"],
    [data-testid="stDownloadButton"] button,
    div[class*="st-key-message-actions"] [data-testid="stButton"] button {
        background:var(--surface-raised) !important; border-color:#35465E !important; color:#D7E0EC !important;
    }
    [class*="st-key-code-actions-"] [data-testid="stButton"] button,
    .copy-control button {
        background:var(--surface-raised) !important; border-color:#35465E !important; color:#D7E0EC !important;
    }
    [data-testid="stBaseButton-secondary"]:hover,
    [data-testid="stBaseButton-tertiary"]:hover {background:var(--surface-hover) !important;}
    [class*="st-key-home-code-card"] [data-testid="stMarkdownContainer"] p,
    [class*="st-key-home-pr-card"] [data-testid="stMarkdownContainer"] p {color:#A7B4C7;}
    .home-card-heading h2, .scope-title {color:#E2E8F0;}
    .home-card-icon {background:#14B8A622; color:#5EEAD4; border-color:#2DD4BF55;}
    .home-card-tags span {background:#0D322F; border-color:#1B5B54; color:#8DE4D9;}
    .home-card-tags span {color:#A7B4C7;}
    .sidebar-profile {color:#E2E8F0;}
    .sidebar-footer {border-color:#29384E;}
    [data-testid="stCode"], pre, code {background:#101827 !important; color:#D7E0EC;}
    .evidence-trigger {color:#A7B4C7;}
    .empty-state h1, .titre-conversation, .pr-header h2, .pr-file-title {color:#E2E8F0;}
    .empty-state p, .infos, .pr-meta, .composer-hint {color:#A7B4C7;}
    [data-testid="stAlert"] {background:#162235; color:#E2E8F0;}
    [data-testid="stHorizontalBlock"] hr {border-color:#29384E;}
    .st-key-history-list {scrollbar-color:#52657E transparent;}
    .st-key-history-list::-webkit-scrollbar-thumb {background:#52657E;}
    </style>
    """, unsafe_allow_html=True)

INTRODUCTION_AVEC_CONSTATS = (
    "Voici le bilan détaillé du code soumis, les constats à examiner et les corrections recommandées."
)
INTRODUCTION_SANS_CONSTAT = (
    "Voici le bilan détaillé du code soumis et les résultats des contrôles statiques effectués."
)
AXES_ANALYSE = ("Sécurité", "Qualité du code")
CATEGORIES_SECURITE = {
    "injection_sql", "injection_commande", "execution_code", "xss", "deserialisation",
    "memoire", "secret_en_clair", "chemin_fichier", "cryptographie", "validation_entree",
    "autre",
}


def axes_selectionnes():
    selection = st.session_state.get("axes_revue", list(AXES_ANALYSE))
    return set(selection or AXES_ANALYSE)


def filtrer_rapport_par_axes(rapport, axes=None):
    """Filtre les constats à l'affichage; les contrôles exécutés restent inchangés."""
    axes = set(axes if axes is not None else axes_selectionnes())
    if axes == set(AXES_ANALYSE):
        return rapport
    resultat = dict(rapport)
    problemes = rapport.get("problemes", [])
    if "Sécurité" in axes and "Qualité du code" not in axes:
        resultat["problemes"] = [
            probleme for probleme in problemes
            if probleme.get("categorie") in CATEGORIES_SECURITE
        ]
    elif "Qualité du code" in axes and "Sécurité" not in axes:
        resultat["problemes"] = [
            probleme for probleme in problemes
            if probleme.get("categorie") not in CATEGORIES_SECURITE
        ]
    else:
        resultat["problemes"] = problemes
    resultat["constats_masques"] = max(
        len(problemes) - len(resultat["problemes"]), 0)
    return resultat


def afficher_options_analyse():
    with st.container(key="analysis-scopes"):
        st.markdown('<div class="scope-title">Axes à mettre en avant</div>', unsafe_allow_html=True)
        st.pills(
            "Filtrer les constats affichés",
            options=list(AXES_ANALYSE),
            selection_mode="multi",
            default=list(AXES_ANALYSE),
            key="axes_revue",
            label_visibility="collapsed",
        )
        st.caption(
            "Analyse statique uniquement : les tests du code soumis et la couverture ne sont pas évalués."
        )


def afficher_note_filtre():
    axes = axes_selectionnes()
    if axes != set(AXES_ANALYSE):
        nom_axes = " et ".join(sorted(axes)) if axes else "tous les axes"
        st.caption(
            f"Constats affichés selon : {nom_axes}. Les autres constats ne sont pas supprimés "
            "de l’historique; réactivez les deux axes pour les revoir."
        )


def reference_pr_depuis_saisie(texte):
    """Ne route automatiquement que les URL PR GitHub et références owner/repo#n."""
    texte = (texte or "").strip()
    est_url_pr = re.fullmatch(
        r"https://github\.com/[^/\s]+/[^/\s#]+/(?:pull|pulls)/[1-9]\d*/?",
        texte,
        flags=re.IGNORECASE,
    )
    est_reference_courte = re.fullmatch(
        r"[^/\s]+/[^#\s]+#[1-9]\d+",
        texte,
    )
    if not est_url_pr and not est_reference_courte:
        return None
    try:
        github_client.analyser_reference_pr(texte)
    except ValueError:
        return None
    return texte


def nouvelle_conversation():
    return {
        "id": None,
        "client_uuid": str(uuid.uuid4()),
        "titre": "",
        "echanges": [],
        "epingle": False,
        "github": {},
    }


def conversation_depuis_url():
    identifiant = st.query_params.get("conversation")
    if identifiant is None:
        return nouvelle_conversation()
    try:
        conversation = stockage_conversations.charger(int(identifiant))
    except ValueError:
        conversation = None
    if conversation is None:
        del st.query_params["conversation"]
        return nouvelle_conversation()
    return conversation


# ------------------------------------------------------------------ état de la page
if "conv" not in st.session_state:
    st.session_state.conv = conversation_depuis_url()
if "edition" not in st.session_state:
    st.session_state.edition = None          # {"origine": rang} pendant une modification
if "interface_mode" not in st.session_state:
    st.session_state.interface_mode = "code"
if "pr_error" not in st.session_state:
    st.session_state.pr_error = None


def demarrer_edition(rang):
    """Ouvre l'édition directement à l'emplacement du message."""
    st.session_state.edition = {"origine": rang}
    st.session_state[f"texte_edition_{rang}"] = st.session_state.conv["echanges"][rang]["code"]
    st.session_state.defiler = "edition"


def annuler_edition():
    st.session_state.edition = None


def charger_conversation(identifiant):
    conversation = stockage_conversations.charger(identifiant)
    if conversation is None:
        st.session_state.flash = "Cette conversation n'existe plus."
        return
    st.session_state.conv = conversation
    st.query_params["conversation"] = str(identifiant)
    st.session_state.edition = None
    st.session_state.defiler = "composer"
    st.session_state.interface_mode = "home"


def racine_de(echanges, rang):
    """Rang de la requête d'origine dont est issue une version (une version = une requête modifiée)."""
    return echanges[rang].get("racine", rang)


# ------------------------------------------------------------------ affichage du rapport
def extraire_preuve_code(probleme, code_source=None):
    """Retourne un extrait issu du code analysé et sa localisation sans exposer un secret."""
    extrait = probleme.get("extrait")
    extrait = extrait.strip() if isinstance(extrait, str) else ""
    ligne = probleme.get("ligne")
    if type(ligne) is not int or ligne < 1:
        ligne = None

    if probleme.get("categorie") == "secret_en_clair":
        if code_source is not None and ligne and ligne <= len(code_source.splitlines()):
            ligne_source = code_source.splitlines()[ligne - 1]
            partie = probleme.get("partie_problematique")
            masque = redacter_secret(ligne_source)
            if partie and partie in ligne_source and "[valeur masquée]" in masque:
                return masque, ligne, ligne, "[valeur masquée]"
            return None, None, None, None
        if "[valeur masquée]" not in extrait:
            return None, None, None, None
        fin = ligne + extrait.count("\n") if ligne else None
        return extrait, ligne, fin, "[valeur masquée]"

    if code_source is None:
        if not extrait:
            return None, None, None, None
        fin = ligne + extrait.count("\n") if ligne else None
        partie = probleme.get("partie_problematique")
        return extrait, ligne, fin, partie if partie in extrait else None

    lignes = code_source.splitlines()
    if ligne and ligne <= len(lignes):
        ligne_source = lignes[ligne - 1]
        if not extrait:
            partie = probleme.get("partie_problematique")
            return ligne_source, ligne, ligne, partie if partie in ligne_source else None
        if extrait in ligne_source:
            partie = probleme.get("partie_problematique")
            return ligne_source, ligne, ligne, partie if partie in ligne_source else None

    if extrait:
        debut = code_source.find(extrait)
        if debut >= 0 and code_source.find(extrait, debut + 1) < 0:
            ligne_debut = code_source.count("\n", 0, debut) + 1
            ligne_fin = ligne_debut + extrait.count("\n")
            if "\n" in extrait:
                partie = probleme.get("partie_problematique")
                return extrait, ligne_debut, ligne_fin, partie if partie in extrait else None
            partie = probleme.get("partie_problematique")
            ligne_source = lignes[ligne_debut - 1]
            return ligne_source, ligne_debut, ligne_debut, partie if partie in ligne_source else None

    return None, None, None, None


def afficher_code_preuve(code, portion_surlignee, langage=None):
    """Affiche la preuve source avec le contrôle Copier natif de Streamlit."""
    st.code(code, language=langage)
    if portion_surlignee:
        st.markdown(
            "<div class='evidence-trigger'>Élément déclencheur : "
            f"<mark>{html.escape(portion_surlignee)}</mark></div>",
            unsafe_allow_html=True,
        )


def afficher_rapport(r, cle, rang_a_modifier=None):
    """Présente chaque constat avec une preuve reliée au code source."""
    r = preparer_rapport_affichage(r, r.get("code_source"))
    r = filtrer_rapport_par_axes(r)
    if r["problemes"]:
        introduction = INTRODUCTION_AVEC_CONSTATS
    elif r.get("constats_masques"):
        introduction = "Aucun constat dans les axes actuellement affichés."
    else:
        introduction = INTRODUCTION_SANS_CONSTAT
    st.markdown(introduction)
    if r.get("langage"):
        st.caption(f"Langage détecté : {r['langage']}")
    if r.get("constats_masques"):
        st.caption(
            "Le résumé général reflète l'analyse complète; les constats et le bilan final "
            "suivent le filtre sélectionné."
        )
    with st.container(key=f"code-status-{cle}"):
        st.markdown("#### État du code")
        if not r.get("analyse_complete", True):
            st.warning("Cette analyse est partielle; les résultats ne couvrent pas nécessairement tout le code.")
        st.markdown(r.get("resume") or "Aucun résumé fiable n'est disponible pour cette analyse.")
        if r.get("points_positifs"):
            st.markdown("**Points positifs observés**")
            for point in r["points_positifs"]:
                st.markdown(f"- {point}")
        if r.get("structure"):
            st.markdown("**Lecture structurelle du source**")
            st.write(r["structure"])
        for index, note in enumerate(r.get("notes_validation", []), start=1):
            st.info(note["message"])
            if note.get("correction"):
                st.markdown("**Exemple pour compléter la validation :**")
                afficher_bloc_code(
                    note["correction"], f"validation-note-{cle}-{index}", "bash")
            if note.get("correction_note"):
                st.caption(note["correction_note"])
        if not r.get("problemes"):
            st.caption(
                "L'absence de constat ne prouve pas l'absence de défauts; le rapport décrit uniquement "
                "les contrôles statiques exécutés."
            )

    for i, p in enumerate(r["problemes"], start=1):
        with st.container(key=f"finding-card-{cle}-{i}"):
            couleur = GRAVITE_COULEUR.get(p["gravite"], "#667085")
            st.markdown(f"#### {i}. {p['titre']}")
            st.markdown(
                f"<span class='badge' style='background:{couleur}'>{p['gravite']}</span>",
                unsafe_allow_html=True,
            )

            code_preuve, debut, fin, portion = extraire_preuve_code(
                p, r.get("code_source"))
            fichier = r.get("nom_fichier") or "Fichier source non précisé"
            if debut and fin and fin != debut:
                position = f"Lignes {debut}–{fin}"
            elif debut:
                position = f"Ligne {debut}"
            else:
                position = "Ligne exacte non déterminée"
            meta = (
                f"<div class='evidence-meta'><strong>Catégorie</strong>"
                f"<span>{html.escape(categorie_libelle(p.get('categorie')))}</span>"
                f"<strong>Fichier</strong><span>{html.escape(fichier)}</span>"
                f"<strong>Position</strong><span>{html.escape(position)}</span></div>"
            )
            st.markdown(meta, unsafe_allow_html=True)

            source = p.get("source")
            if source == "modele":
                st.caption(
                    "Signalement du classifieur local : hypothèse à vérifier, pas une vulnérabilité confirmée.")
            elif p.get("categorie") == "retrait_decouvert_non_persistant":
                st.caption(
                    "Contrôle de cohérence métier local : la preuve montre un calcul de solde non persisté.")
            elif p.get("categorie") == "controleur_ressource_incomplet":
                st.caption(
                    "Contrôle structurel local : il signale un squelette fonctionnel incomplet, "
                    "pas une vulnérabilité de sécurité.")
            else:
                regle = p.get("regle")
                origine = f"Règle locale {regle}" if regle else "Règle locale"
                st.caption(
                    f"{origine} : motif détecté; l'impact et l'exploitabilité dépendent du contexte.")

            if code_preuve is not None:
                st.markdown("**Preuve dans le code analysé**")
                with st.container(key=f"code-block-finding-{cle}-{i}-excerpt"):
                    afficher_code_preuve(
                        code_preuve, portion, r.get("code_langage") or None)
                    if rang_a_modifier is not None:
                        with st.container(key=f"code-actions-finding-{cle}-{i}-excerpt-modify"):
                            st.button(
                                "Modifier le code", key=f"code-edit-finding-{cle}-{i}-excerpt",
                                icon=":material/edit:", type="secondary", width="content",
                                help="Modifier ce message puis relancer l'analyse",
                                on_click=demarrer_edition, args=(rang_a_modifier,),
                            )
                    if portion is None:
                        st.caption("La partie exacte déclenchant le constat n'a pas pu être isolée.")
            elif r.get("code_source") is not None:
                st.warning("L'extrait fourni ne correspond pas au code original; la preuve n'est pas affichée.")
            else:
                st.warning("Aucun extrait source vérifiable n'est disponible pour ce constat.")
            if p.get("categorie") == "secret_en_clair" and code_preuve is not None:
                st.caption("La valeur littérale du secret est masquée dans le rapport.")

            explication = p.get("probleme") or p.get("explication")
            if explication:
                st.markdown(f"**Pourquoi ce code est problématique :** {explication}")
            if p.get("cause"):
                st.markdown(f"**Cause technique :** {p['cause']}")
            if p.get("risque"):
                st.markdown(f"**Conséquence ou risque potentiel :** {p['risque']}")
            solution = p.get("solution") or p.get("conseil")
            if p.get("correction"):
                st.markdown("**Code corrigé proposé**")
                if solution:
                    st.markdown(solution)
                afficher_bloc_code(
                    p["correction"], f"finding-{cle}-{i}-fix", r.get("code_langage") or None)
            elif solution:
                st.markdown(f"**Correction recommandée :** {solution}")
            if p.get("correction_note"):
                if p.get("correction"):
                    st.caption(p["correction_note"])
                else:
                    st.caption(f"Bloc de code non fourni : {p['correction_note']}")

    if r.get("optimisations"):
        st.markdown("#### Optimisations possibles")
        for i, o in enumerate(r["optimisations"], start=1):
            ligne = f" (ligne {o['ligne']})" if o.get("ligne") else ""
            st.markdown(f"- {o['description']}{ligne}")
            if o.get("suggestion"):
                afficher_bloc_code(
                    o["suggestion"], f"optimization-{cle}-{i}", r["code_langage"] or None)

    st.markdown("#### Bilan final")
    st.markdown(bilan_final(r))


def afficher_bouton_copier(code, cle, selecteur=None):
    if selecteur:
        contenu = (
            "(() => { try { "
            f"const field = window.parent.document.querySelector({json.dumps(selecteur)}); "
            "return field ? field.value : null; "
            "} catch (error) { return null; } })()"
        )
    else:
        contenu = json.dumps(code, ensure_ascii=True)
        for caractere, echappement in (("<", r"\u003c"), (">", r"\u003e"), ("&", r"\u0026")):
            contenu = contenu.replace(caractere, echappement)
    html_bouton = f"""
    <div class="copy-control">
    <button id="copier-{cle}" type="button" aria-label="Copier le code" title="Copier le code">
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <rect x="8" y="8" width="12" height="12" rx="2"></rect>
        <path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"></path>
      </svg>
    </button>
    </div>
    <style>
      html, body {{margin:0; padding:0; background:transparent}}
      .copy-control {{display:flex; align-items:center; justify-content:center}}
      .copy-control button {{
        box-sizing:border-box; display:flex; align-items:center; justify-content:center;
        width:2.15rem; height:2.15rem; padding:0; cursor:pointer;
        border:1px solid #E2E8F0; border-radius:9px;
        background:#FFFFFF; color:#64748B; box-shadow:0 1px 4px #142D4E12;
      }}
      .copy-control button:hover {{color:#147D75; border-color:#B8D7D3; background:#F4F7FA}}
      .copy-control button:focus-visible {{outline:2px solid #147D75; outline-offset:2px}}
      .copy-control button svg {{
        width:17px; height:17px; fill:none; stroke:currentColor; stroke-width:1.7;
        stroke-linecap:round; stroke-linejoin:round;
      }}
      .copy-control button.copy-control-dark {{
        border-color:#35465E; background:#162235; color:#D7E0EC;
      }}
      .copy-control button.copy-control-dark:hover {{
        border-color:#2DD4BF; background:#20334A; color:#2DD4BF;
      }}
    </style>
    <script>
      (() => {{
      const getCodeToCopy = () => {contenu};
      const button = document.getElementById("copier-{cle}");
      try {{
        const root = window.parent.document.documentElement;
        if (window.parent.getComputedStyle(root).colorScheme.includes("dark")) {{
          button.classList.add("copy-control-dark");
        }}
      }} catch (error) {{
        button.title = "Copier le code";
      }}
      button.addEventListener("click", async () => {{
        try {{
          const codeToCopy = getCodeToCopy();
          if (codeToCopy === null) throw new Error("Code source indisponible");
          await navigator.clipboard.writeText(codeToCopy);
        }} catch (error) {{
          const codeToCopy = getCodeToCopy();
          if (codeToCopy === null) {{
            button.setAttribute("aria-label", "Copie impossible");
            button.title = "Copie impossible";
            return;
          }}
          const field = document.createElement("textarea");
          field.value = codeToCopy;
          field.style.position = "fixed";
          field.style.opacity = "0";
          document.body.appendChild(field);
          field.select();
          const copied = document.execCommand("copy");
          field.remove();
          if (!copied) {{
            button.setAttribute("aria-label", "Copie impossible");
            button.title = "Copie impossible";
            return;
          }}
        }}
        button.setAttribute("aria-label", "Code copié");
        button.title = "Code copié";
        setTimeout(() => {{
          button.setAttribute("aria-label", "Copier le code");
          button.title = "Copier le code";
        }}, 1600);
      }});
      }})();
    </script>
    """
    st.html(html_bouton, unsafe_allow_javascript=True)


def afficher_bloc_code(
    code, cle, langage=None, rang_a_modifier=None, position_preuve=None, texte_surligne=None,
):
    with st.container(key=f"code-block-{cle}"):
        if position_preuve is not None:
            afficher_code_preuve(code, texte_surligne, langage)
            if rang_a_modifier is not None:
                with st.container(key=f"code-actions-{cle}-modify"):
                    st.button(
                        "Modifier le code", key=f"code-edit-{cle}",
                        icon=":material/edit:", type="secondary", width="content",
                        help="Modifier ce message puis relancer l'analyse",
                        on_click=demarrer_edition, args=(rang_a_modifier,),
                    )
        else:
            st.code(code, language=langage)
            if rang_a_modifier is not None:
                with st.container(key=f"code-actions-{cle}-modify"):
                    st.button(
                        "Modifier le code", key=f"code-edit-{cle}",
                        icon=":material/edit:", type="secondary", width="content",
                        help="Modifier ce message puis relancer l'analyse",
                        on_click=demarrer_edition, args=(rang_a_modifier,),
                    )


def afficher_revue_pull_request(revue):
    pr_url = revue.get("url")
    with st.container(border=True):
        st.subheader(revue["titre"])
        st.caption(f"{revue['depot']} · PR #{revue['numero']} · @{revue['auteur']} · {revue['etat']}")
        st.markdown(f"**{revue['branche_base']}** ← **{revue['branche_tete']}**")
        if pr_url:
            st.link_button("Ouvrir sur GitHub", pr_url, icon=":material/open_in_new:")
        if revue.get("description"):
            with st.expander("Description de la Pull Request"):
                st.write(revue["description"])

    fichiers = revue.get("fichiers", [])
    analyses = [f for f in fichiers if f.get("rapport")]
    constats_bruts = sum(len(f["rapport"]["problemes"]) for f in analyses)
    constats = sum(
        len(filtrer_rapport_par_axes(f["rapport"]).get("problemes", []))
        for f in analyses
    )
    bilan = revue.get("bilan_fichiers") or {
        "fichiers_declares": revue.get("fichiers_modifies", len(fichiers)),
        "fichiers_recuperes": len(fichiers),
        "fichiers_analyses": len(analyses),
        "fichiers_ignores": sum(bool(f.get("motif_non_analyse")) for f in fichiers),
        "fichiers_indisponibles": sum(bool(f.get("erreur")) for f in fichiers),
        "fichiers_non_recuperes": 0,
    }
    st.caption(
        "Couverture des fichiers : "
        f"{bilan.get('fichiers_declares', len(fichiers))} modifiés · "
        f"{bilan.get('fichiers_recuperes', len(fichiers))} récupérés · "
        f"{bilan.get('fichiers_analyses', len(analyses))} analysés · "
        f"{bilan.get('fichiers_ignores', 0)} ignorés · "
        f"{bilan.get('fichiers_indisponibles', 0)} indisponibles · "
        f"{bilan.get('fichiers_non_recuperes', 0)} non récupérés"
    )
    revue_export = dict(revue)
    revue_export["fichiers"] = [
        {
            **fichier,
            "rapport": (
                filtrer_rapport_par_axes(fichier["rapport"])
                if fichier.get("rapport") else None
            ),
        }
        for fichier in fichiers
    ]
    st.download_button(
        "Exporter la revue complète en PDF",
        data=generer_pdf_revue_pr(revue_export),
        file_name=f"revue_pr_{revue.get('depot', 'github').replace('/', '_')}_{revue.get('numero', '')}.pdf",
        mime="application/pdf",
        key=f"pr-pdf-global-{revue.get('depot', 'github')}-{revue.get('numero', '')}",
        icon=":material/download:",
    )
    if revue.get("erreur"):
        st.warning(revue["erreur"])
        if bilan.get("fichiers_non_recuperes"):
            st.warning(
                f"{bilan['fichiers_non_recuperes']} fichier(s) n'ont pas pu être récupérés; "
                "la revue est partielle.")
    elif not fichiers and not bilan.get("fichiers_declares"):
        st.info("Cette Pull Request ne contient aucun fichier modifié.")
    elif not fichiers:
        st.warning(
            "Aucun fichier n'a été récupéré pour cette PR; les changements n'ont donc pas été analysés.")
    else:
        if constats:
            st.markdown(
                f"Des constats sont présentés pour **{len(analyses)}** fichier(s) analysé(s), "
                f"sur **{bilan.get('fichiers_declares', len(fichiers))}** fichier(s) modifié(s).")
        elif analyses:
            if constats_bruts and constats == 0:
                st.markdown(
                    f"Aucun constat dans les axes affichés pour **{len(analyses)}** fichier(s). "
                    "D’autres constats peuvent être masqués par le filtre.")
            else:
                st.markdown(
                    f"Aucun constat dans les contrôles exécutés sur **{len(analyses)}** "
                    "fichier(s) analysé(s).")
        else:
            st.info("Les changements et leurs différences sont affichés ci-dessous.")

        fichiers_non_couverts = (
            bilan.get("fichiers_ignores", 0)
            + bilan.get("fichiers_indisponibles", 0)
            + bilan.get("fichiers_non_recuperes", 0)
        )
        if fichiers_non_couverts:
            st.warning(
                f"Revue partielle : {fichiers_non_couverts} fichier(s) n'ont pas reçu "
                "une analyse complète. Les raisons sont indiquées avec chaque fichier.")
    if revue.get("note_couverture"):
        st.warning(revue["note_couverture"])

    st.markdown(f"#### Fichiers modifiés · {revue.get('fichiers_modifies', len(fichiers))}")
    for index, fichier in enumerate(fichiers):
        libelle = (f"{fichier['nom']} · +{fichier['ajouts']} −{fichier['suppressions']}"
                   if fichier.get("statut") != "removed" else f"{fichier['nom']} · supprimé")
        with st.expander(libelle, expanded=False):
            st.caption(f"{fichier.get('statut', 'modifié')}")
            if fichier.get("motif_non_analyse"):
                st.caption(f"Non analysé : {fichier['motif_non_analyse']}")
            elif not fichier.get("langage") and not fichier.get("motif_non_analyse"):
                st.caption("Type de fichier non pris en charge pour l'analyse automatique.")
            if fichier.get("diff"):
                st.markdown("**Diff de la Pull Request**")
                afficher_bloc_code(fichier["diff"], f"pr-diff-{index}", "diff")
            else:
                st.caption("Aucune différence textuelle disponible pour ce fichier.")
            if fichier.get("rapport"):
                st.markdown("**Analyse du fichier**")
                afficher_rapport(fichier["rapport"], f"pr-{index}")
                base = os.path.splitext(fichier["nom"])[0].replace("/", "_")
                rapport_export = filtrer_rapport_par_axes(fichier["rapport"])
                st.download_button(
                    "Exporter l'analyse en PDF", data=generer_pdf(rapport_export),
                    file_name=f"revue_{base}.pdf", mime="application/pdf",
                    key=f"pr-pdf-{index}", icon=":material/download:",
                )
            elif fichier.get("erreur"):
                st.warning(fichier["erreur"])
            elif not fichier.get("langage"):
                st.caption("Ce type de fichier est présenté pour référence, sans analyse automatique.")


def traiter_reference_pr(reference):
    try:
        with st.status("Préparation de l'analyse…", expanded=True) as statut:
            revue = examiner_pull_request(
                reference, etape=lambda message: statut.update(label=message, expanded=True))
            statut.update(label="Analyse terminée", state="complete", expanded=False)
    except (ValueError, requests.RequestException) as erreur:
        st.session_state.pr_error = f"Impossible de charger cette Pull Request : {erreur}"
        st.session_state.interface_mode = "pr"
        st.rerun()
    conversation = nouvelle_conversation()
    conversation["titre"] = historique.generer_titre(
        pr_numero=revue["numero"], pr_titre=revue.get("titre"))
    conversation["github"] = {"pr_review": revue}
    conversation["id"] = stockage_conversations.enregistrer(conversation)
    st.session_state.conv = conversation
    st.query_params["conversation"] = str(conversation["id"])
    st.session_state.interface_mode = "home"
    st.session_state.pr_error = None
    st.rerun()


def afficher_formulaire_pull_request():
    if st.button("Retour à l'accueil", type="tertiary", icon=":material/arrow_back:"):
        st.session_state.interface_mode = "home"
        st.session_state.pr_error = None
        st.rerun()
    with st.container(key="pr-form", border=True):
        st.markdown("### Analyser une Pull Request GitHub")
        st.markdown("Collez son URL complète ou indiquez `proprietaire/depot#numero`.")
        st.caption("Les dépôts publics sont accessibles sans jeton; un jeton est nécessaire pour les dépôts privés.")
        with st.form("github-pr-form", clear_on_submit=False):
            reference = st.text_input(
                "URL ou référence de la Pull Request",
                placeholder="https://github.com/proprietaire/depot/pull/42",
            )
            lancer = st.form_submit_button(
                "Analyser la Pull Request", type="primary", icon=":material/merge_type:",
                width="stretch",
            )
    if st.session_state.pr_error:
        st.error(st.session_state.pr_error)
    if lancer:
        if not reference.strip():
            st.session_state.pr_error = "Renseignez l'URL de la Pull Request ou depot#numero."
            st.rerun()
        traiter_reference_pr(reference)


def afficher_echange(echange, rang, echanges):
    racine = racine_de(echanges, rang)
    gauche, droite = st.columns([1, 3], gap="small")
    with droite:
        with st.container(key=f"user-bubble-{rang}", border=True):
            with st.chat_message("user"):
                if echange.get("version", 1) > 1:
                    st.markdown(f"<span class='version'>Version {echange['version']} · "
                                f"mise à jour de la requête {racine + 1}</span>", unsafe_allow_html=True)
                edition_active = (st.session_state.edition is not None
                                  and st.session_state.edition["origine"] == rang)
                if edition_active:
                    with st.container(key=f"edition-zone-{rang}"):
                        with st.form(key=f"edit-form-{rang}", clear_on_submit=False):
                            with st.container(key=f"code-block-editor-{rang}"):
                                code_modifie = st.text_area(
                                    "Code", key=f"texte_edition_{rang}", height=220,
                                    placeholder="Modifiez directement votre code ici…",
                                    label_visibility="collapsed",
                                )
                                with st.container(key=f"code-actions-editor-{rang}"):
                                    afficher_bouton_copier(
                                        code_modifie, f"editor-{rang}",
                                    )
                            actions = st.columns([5, 1, 1], vertical_alignment="center")
                            annuler = actions[1].form_submit_button(
                                "Annuler", type="tertiary", width="stretch")
                            envoyer = actions[2].form_submit_button(
                                "Envoyer", type="primary", icon=":material/arrow_upward:",
                                width="stretch",
                            )
                        if annuler:
                            annuler_edition()
                            st.rerun()
                        if envoyer:
                            traiter_envoi(
                                code_modifie, echange["nom_fichier"], origine=rang,
                                langage=echange["code_langage"],
                            )
                else:
                    entete_code = f"{echange['nom_fichier']} · {echange['nb_lignes']} lignes"
                    with st.expander(entete_code, expanded=False):
                        afficher_bloc_code(
                            echange["code"], f"source-{rang}", echange["code_langage"] or None,
                            rang_a_modifier=rang,
                        )
    assistant_col, droite_vide = st.columns([7, 1], gap="small")
    with assistant_col:
        with st.chat_message("assistant"):
            if echange.get("erreur"):
                st.error(echange["erreur"])
                if echange.get("langage_a_choisir"):
                    choix = st.selectbox(
                        "Sélectionnez le langage à analyser",
                        options=list(LANGAGES),
                        format_func=lambda code: LANGAGES[code].nom,
                        key=f"language-choice-{rang}",
                    )
                    if st.button(
                        "Analyser avec ce langage", key=f"analyser-langage-{rang}",
                        type="primary", icon=":material/arrow_upward:",
                    ):
                        traiter_envoi(
                            echange["code"], echange["nom_fichier"],
                            origine=rang, langage=choix,
                        )
            else:
                afficher_rapport(
                    dict(echange["rapport"], code_source=echange["code"]),
                    rang,
                    rang_a_modifier=rang,
                )
                base = os.path.splitext(echange["nom_fichier"])[0]
                rapport_export = filtrer_rapport_par_axes(
                    dict(echange["rapport"], code_source=echange["code"]))
                with st.container(key=f"message-actions-assistant-{rang}"):
                    st.download_button(
                        "Exporter en PDF",
                        data=generer_pdf(rapport_export),
                        file_name=f"revue_{base}.pdf",
                        mime="application/pdf",
                        key=f"pdf_{rang}",
                        icon=":material/download:",
                        width="content",
                    )


def ajouter_echange(echange):
    conv = st.session_state.conv
    conv["echanges"].append(echange)
    if not conv["titre"]:
        conv["titre"] = historique.generer_titre(
            code=echange.get("code", ""),
            nom_fichier=echange.get("nom_fichier", ""),
            langage=echange.get("code_langage", ""),
            problemes=(echange.get("rapport") or {}).get("problemes"),
        )
    conv["id"] = stockage_conversations.enregistrer(conv)
    st.query_params["conversation"] = str(conv["id"])


def traiter_envoi(code, nom_importe, origine=None, langage=None):
    """Affiche la requête, puis l'indicateur d'analyse à l'endroit où arrivera la réponse."""
    conv = st.session_state.conv
    echanges = conv["echanges"]
    rang = origine if origine is not None else len(echanges)
    if origine is not None and not nom_importe:
        nom_importe = echanges[origine]["nom_fichier"]
    nb_lignes = len(code.splitlines())
    st.session_state.edition = None
    if origine is None:
        _, user_col = st.columns([1, 3], gap="small")
        with user_col:
            with st.container(key="pending-user-code", border=True):
                with st.chat_message("user"):
                    st.code(code, language=None)
    defiler_vers_le_bas()
    assistant_col, _ = st.columns([7, 1], gap="small")
    with assistant_col:
        with st.chat_message("assistant"):
            libelle = "La version modifiée" if origine is not None else "Votre code"
            with st.status("Préparation de l'analyse...", expanded=True) as statut:
                try:
                    rapport = analyser(code, nom_fichier=nom_importe or None, langage=langage,
                                       etape=lambda m: statut.update(
                                           label=ETIQUETTES_ANALYSE.get(m, m)))
                    echange = {"date": rapport["date"], "code": code, "nom_fichier": rapport["nom_fichier"],
                               "langage": rapport["langage"], "code_langage": rapport["code_langage"],
                               "nb_lignes": rapport["nb_lignes"], "rapport": rapport, "erreur": None}
                except ErreurAnalyse as erreur:
                    if isinstance(erreur, LangageNonReconnu) and not ressemble_a_du_code(code):
                        message = (
                            "Ce message ne semble pas contenir d'extrait de code. "
                            "CodeLens AI analyse du code; les questions générales ne sont pas prises en charge."
                        )
                    else:
                        message = str(erreur)
                    echange = _echange_erreur(
                        code, nb_lignes, message, nom_importe or "code")
                    echange["langage_a_choisir"] = (
                        isinstance(erreur, LangageNonReconnu)
                        and ressemble_a_du_code(code)
                    )
                except Exception:
                    logging.exception("Erreur inattendue pendant l'analyse locale")
                    echange = _echange_erreur(
                        code,
                        nb_lignes,
                        "Une erreur interne est survenue pendant l'analyse. "
                        "Aucune donnée interne n'a été exposée.",
                        nom_importe or "code",
                    )
                statut.update(label="Analyse terminée", state="complete", expanded=False)

    if origine is None:
        echange.update({"origine": None, "racine": rang, "version": 1})
        ajouter_echange(echange)
    else:
        precedent = echanges[origine]
        archive = {k: v for k, v in precedent.items() if k != "versions"}
        echange.update({
            "origine": precedent.get("origine"),
            "racine": racine_de(echanges, origine),
            "version": precedent.get("version", 1) + 1,
            "versions": [*precedent.get("versions", []), archive],
        })
        echanges[origine] = echange
        conv["id"] = stockage_conversations.enregistrer(conv)
        st.query_params["conversation"] = str(conv["id"])
    st.session_state.flash = "Analyse terminée."
    st.session_state.defiler = "resultat" if echange.get("langage_a_choisir") else "composer"
    st.rerun()   # la réponse s'affiche à sa place, avec les échanges précédents


def _echange_erreur(code, nb_lignes, message, nom_fichier="code"):
    from datetime import datetime
    return {"date": datetime.now().strftime("%d/%m/%Y %H:%M"), "code": code, "nom_fichier": nom_fichier,
            "langage": "", "code_langage": "", "nb_lignes": nb_lignes, "rapport": None, "erreur": message}


DEFILEMENT_JS = """
<script>
const target = "__TARGET__";
function defiler() {
  try {
    const doc = window.parent.document;
    const main = doc.querySelector('[data-testid="stMain"]');
    const edition = doc.querySelector('[class*="st-key-edition-zone"]');
    const composer = doc.querySelector('[data-testid="stChatInput"]');
    const messages = doc.querySelectorAll('[data-testid="stChatMessage"]');
    const dernierMessage = messages.length ? messages[messages.length - 1] : null;
    const destination = target === "edition" ? edition :
      (target === "composer" ? composer : dernierMessage);
    if (destination) destination.scrollIntoView({behavior: "smooth", block: "end"});
    if (main && target !== "edition") main.scrollTo({top: main.scrollHeight, behavior: "smooth"});
    if (target === "composer" && composer) {
      const zone = composer.querySelector("textarea");
      if (zone && !zone.disabled) zone.focus({preventScroll: true});
    }
    if (target === "edition" && edition) {
      const zone = edition.querySelector("textarea");
      if (zone) zone.focus({preventScroll: true});
    }
  } catch (e) {}
}
setTimeout(defiler, 80);
setTimeout(defiler, 300);
setTimeout(defiler, 700);
</script>
"""


def defiler_vers_le_bas(cible="resultat"):
    """Amène l'écran au dernier résultat, au formulaire d'édition ou à la zone de saisie."""
    html = DEFILEMENT_JS.replace("__TARGET__", cible)
    st.iframe(html, height=1)


def afficher_ligne_historique(conversation, actif):
    identifiant = conversation["id"]
    titre_affiche = conversation["titre"]
    if titre_affiche.startswith("Analyse ") and " — " in titre_affiche:
        titre_affiche = titre_affiche.removeprefix("Analyse ")
    if conversation.get("est_pr"):
        icone = ":material/merge_type:"
    else:
        langage = (conversation.get("langage") or "").lower()
        icone = {
            "python": ":material/terminal:",
            "javascript": ":material/data_object:",
            "java": ":material/data_object:",
            "php": ":material/web:",
            "c": ":material/memory:",
            "cpp": ":material/memory:",
        }.get(langage, ":material/code:")
    with st.container(key=f"history-item-{identifiant}"):
        ouvrir, actions = st.columns([1, 0.36], gap="small", vertical_alignment="top")
        with ouvrir:
            if st.button(
                titre_affiche, key=f"history-open-{identifiant}",
                icon=icone,
                type="primary" if actif else "tertiary",
                help=f"{conversation['date']} · {conversation['nb']} requête(s)",
                width="stretch", wrap=True,
            ):
                charger_conversation(identifiant)
                st.rerun()
            date_activite = historique.date_lisible(conversation)
            if date_activite:
                st.caption(date_activite)
        with actions:
            with st.popover(
                "", key=f"history-menu-{identifiant}", icon=":material/more_vert:",
                type="tertiary", help="Actions de la conversation",
            ):
                action = st.session_state.get("action_historique")
                action_en_cours = action and action.get("id") == identifiant
                if action_en_cours and action.get("type") == "renommer":
                    with st.form(f"rename-conversation-{identifiant}"):
                        nouveau_titre = st.text_input(
                            "Titre", value=conversation["titre"], max_chars=90,
                            key=f"history-title-input-{identifiant}",
                            placeholder="Ex. Revue de l'authentification PHP",
                        )
                        sauvegarder = st.form_submit_button(
                            "Enregistrer", type="primary", width="stretch")
                        annuler = st.form_submit_button("Annuler", width="stretch")
                    if sauvegarder:
                        valeur = nouveau_titre.strip()
                        nom_technique = (
                            re.fullmatch(
                                r"[\w.-]+\.(?:py|js|mjs|cjs|java|php|c|h|cpp|cc|cxx|hpp)",
                                valeur, flags=re.IGNORECASE)
                            or re.fullmatch(r"[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+", valeur)
                        )
                        if not valeur:
                            st.error("Le titre ne peut pas être vide.")
                        elif nom_technique:
                            st.error("Choisissez un titre descriptif plutôt qu'un nom de fichier ou de fonction.")
                        elif stockage_conversations.renommer(identifiant, valeur):
                            if st.session_state.conv.get("id") == identifiant:
                                st.session_state.conv["titre"] = valeur
                                st.session_state.conv["titre_personnalise"] = True
                            st.session_state.pop("action_historique", None)
                            st.session_state.flash = "Titre mis à jour."
                            st.rerun()
                        else:
                            st.error("Cette conversation n'existe plus.")
                    if annuler:
                        st.session_state.pop("action_historique", None)
                        st.rerun()
                elif action_en_cours and action.get("type") == "supprimer":
                    st.caption(
                        f"Supprimer « {conversation['titre']} » ? Les codes et rapports associés seront aussi supprimés.")
                    if st.button("Confirmer la suppression", key=f"history-confirm-delete-{identifiant}",
                                 type="primary", width="stretch"):
                        stockage_conversations.supprimer(identifiant)
                        st.session_state.pop("action_historique", None)
                        if st.session_state.conv.get("id") == identifiant:
                            st.session_state.conv = nouvelle_conversation()
                            st.session_state.edition = None
                            st.query_params.pop("conversation", None)
                        st.session_state.flash = "Conversation supprimée."
                        st.rerun()
                    if st.button("Annuler", key=f"history-cancel-delete-{identifiant}",
                                 width="stretch"):
                        st.session_state.pop("action_historique", None)
                        st.rerun()
                else:
                    if st.button("Renommer", key=f"history-rename-{identifiant}",
                                 icon=":material/edit:", width="stretch"):
                        st.session_state.action_historique = {
                            "id": identifiant, "type": "renommer"}
                        st.rerun()
                    action_epingle = "Désépingler" if conversation["epingle"] else "Épingler"
                    if st.button(action_epingle, key=f"history-pin-{identifiant}",
                                 icon=":material/push_pin:", width="stretch"):
                        stockage_conversations.basculer_epingle(identifiant)
                        st.rerun()
                    if st.button("Supprimer", key=f"history-delete-{identifiant}",
                                 icon=":material/delete:", type="tertiary", width="stretch"):
                        st.session_state.action_historique = {
                            "id": identifiant, "type": "supprimer"}
                        st.rerun()


def afficher_accueil():
    if st.session_state.interface_mode == "code":
        titre = "Collez votre code pour commencer"
        description = "Le langage sera détecté automatiquement ; importez un fichier avec le bouton +."
    else:
        titre = "Que souhaitez-vous analyser ?"
        description = (
            "Examinez votre code, détectez les vulnérabilités et passez en revue vos Pull Requests GitHub."
        )
    st.markdown(
        f'<div class="empty-state"><h1>{titre}</h1><p>{description}</p></div>',
        unsafe_allow_html=True,
    )
    if not utilisateur_connecte:
        connexion_disponible = auth0_configure and authlib_disponible
        ticket_transfert = st.session_state.get("_codelens_transfer_ticket")
        if ticket_transfert:
            st.warning(
                "Copiez ce code temporaire avant de continuer. Il expire dans 10 minutes "
                "et permet de transférer vos conversations vers un seul compte."
            )
            st.code(ticket_transfert)
            st.button(
                "J'ai copié le code — continuer vers Auth0",
                key="continue-auth0-transfer",
                on_click=poursuivre_connexion_auth0,
                type="primary",
                disabled=not connexion_disponible,
            )
        else:
            st.button(
                "Se connecter",
                key="main-login",
                on_click=ouvrir_connexion_auth0 if connexion_disponible else None,
                disabled=not connexion_disponible,
            )
        if st.session_state.get("_codelens_transfer_error"):
            st.warning(st.session_state.pop("_codelens_transfer_error"))
        if not connexion_disponible:
            st.caption("La connexion Auth0 n'est pas disponible sur cette installation.")
        st.caption(
            "Vous êtes en mode invité. Le chat est temporaire; une conversation en cours peut ne pas "
            "être conservée après la redirection vers Auth0."
        )
    if st.session_state.interface_mode != "home":
        afficher_options_analyse()
        return
    with st.container(key="home-cards"):
        code_card, pr_card = st.columns(2, gap="medium")
        with code_card:
            with st.container(key="home-code-card", border=True):
                st.markdown(
                    '<div class="home-card-heading"><span class="home-card-icon">&lt;/&gt;</span>'
                    '<h2>Analyser du code</h2></div>'
                    '<div class="home-card-description">Collez un extrait, importez un fichier '
                    'ou déposez un script à examiner localement.</div>'
                    '<div class="home-card-tags"><span>Audit de sécurité</span>'
                    '<span>Qualité et syntaxe</span><span>Corrections proposées</span></div>',
                    unsafe_allow_html=True,
                )
                if st.button(
                    "Démarrer l'analyse", key="home-code", icon=":material/arrow_forward:",
                    type="primary", width="stretch",
                ):
                    st.session_state.interface_mode = "code"
                    st.session_state.defiler = "composer"
                    st.rerun()
        with pr_card:
            with st.container(key="home-pr-card", border=True):
                st.markdown(
                    '<div class="home-card-heading"><span class="home-card-icon">PR</span>'
                    '<h2>Analyser une Pull Request GitHub</h2></div>'
                    '<div class="home-card-description">Saisissez l’URL d’une PR pour examiner '
                    'ses différences et analyser localement les fichiers pris en charge.</div>'
                    '<div class="home-card-tags"><span>Revue de différences</span>'
                    '<span>Analyse locale</span><span>Grandes PR par lots</span></div>',
                    unsafe_allow_html=True,
                )
                if st.button(
                    "Démarrer l'analyse", key="home-pr",
                    icon=":material/arrow_forward:", type="primary", width="stretch",
                ):
                    st.session_state.interface_mode = "pr"
                    st.session_state.pr_error = None
                    st.rerun()
    afficher_options_analyse()


# ------------------------------------------------------------------ message de confirmation
if st.session_state.get("flash"):
    st.toast(st.session_state.pop("flash"))

# ------------------------------------------------------------------ barre latérale : historique
conv = st.session_state.conv
with st.sidebar:
    logo_col, theme_col = st.columns([1, 0.18], vertical_alignment="center")
    with logo_col:
        st.markdown(
            f'<div class="logo-agent">{LOGO_SVG}<div><strong>CodeLens AI</strong>'
            '<small>Intelligent Code Review</small></div></div>',
            unsafe_allow_html=True,
        )
    theme_label = "Mode clair" if st.session_state.theme == "dark" else "Mode sombre"
    theme_icon = ":material/light_mode:" if st.session_state.theme == "dark" else ":material/dark_mode:"
    with theme_col:
        if st.button("", key="theme-toggle", icon=theme_icon, help=theme_label, type="tertiary",
                     width="content"):
            st.session_state.theme = "light" if st.session_state.theme == "dark" else "dark"
            st.query_params["theme"] = st.session_state.theme
            st.rerun()
    if st.button("Nouvelle analyse", type="primary", width="stretch", icon=":material/add:"):
        st.session_state.conv = nouvelle_conversation()
        st.session_state.pop("_codelens_transfer_ticket", None)
        st.session_state.pop("_codelens_transfer_error", None)
        st.query_params.pop("conversation", None)
        st.session_state.edition = None
        st.session_state.defiler = "composer"
        st.session_state.interface_mode = "home"
        st.session_state.pr_error = None
        st.rerun()
    st.markdown('<div class="sidebar-section">Historique</div>', unsafe_allow_html=True)
    conversations = stockage_conversations.lister()
    groupes = historique.grouper_conversations(conversations)
    with st.container(key="history-list"):
        if not conversations:
            st.caption("Aucune conversation pour le moment.")
        for nom_groupe, elements in groupes:
            if not elements:
                continue
            st.markdown(f'<div class="sidebar-section">{nom_groupe}</div>', unsafe_allow_html=True)
            for conversation in elements:
                afficher_ligne_historique(conversation, conversation["id"] == conv.get("id"))
    with st.container(key="sidebar-footer"):
        footer_profile, footer_action = st.columns([1, 0.28], vertical_alignment="center")
        with footer_profile:
            if utilisateur_connecte:
                nom_utilisateur = (
                    st.user.get("name")
                    or st.user.get("email")
                    or identite_utilisateur[1]
                )
            else:
                nom_utilisateur = "Invité · temporaire"
            st.markdown(
                '<div class="sidebar-profile"><span class="profile-avatar">CL</span>'
                f'<span>{html.escape(str(nom_utilisateur))}</span></div>',
                unsafe_allow_html=True,
            )
        with footer_action:
            if utilisateur_connecte:
                st.button(
                    "",
                    key="sidebar-logout",
                    icon=":material/logout:",
                    help="Se déconnecter",
                    type="tertiary",
                    on_click=deconnecter,
                )
            else:
                st.button(
                    "",
                    key="sidebar-login",
                    icon=":material/login:",
                    help="Se connecter / Créer un compte",
                    type="tertiary",
                    on_click=ouvrir_connexion_auth0 if auth0_configure and authlib_disponible else None,
                    disabled=not (auth0_configure and authlib_disponible),
                )

if utilisateur_connecte and stockage_conversations.avertissement:
    st.warning(stockage_conversations.avertissement)

# ------------------------------------------------------------------ contenu de la conversation
if st.session_state.pop("_codelens_clear_transfer_code", False):
    st.session_state.pop("guest-transfer-code", None)

if utilisateur_connecte:
    with st.expander("Importer des conversations invitées"):
        st.caption(
            "Collez le code temporaire copié avant la connexion. Il ne fonctionne "
            "qu'une fois, expire après 10 minutes et est lié à votre compte Auth0 "
            "dès la première tentative."
        )
        with st.form("guest-transfer-import"):
            code_transfert = st.text_input(
                "Code de transfert", type="password", key="guest-transfer-code"
            )
            lancer_transfert = st.form_submit_button("Transférer vers mon historique")
        if lancer_transfert:
            try:
                coffre = creer_coffre_transfert()
                nombre_transfere = coffre.importer(
                    code_transfert,
                    identite_utilisateur,
                    stockage_conversations.importer_conversation,
                )
            except ConversationStorageError as erreur:
                st.error(str(erreur))
            else:
                st.session_state["_codelens_clear_transfer_code"] = True
                st.success(
                    f"{nombre_transfere} conversation(s) transférée(s) vers votre historique."
                )
                st.rerun()

echanges = conv["echanges"]
limite_atteinte = len(echanges) >= MAX_REQUETES
mode_pr = st.session_state.interface_mode == "pr"
if mode_pr:
    afficher_formulaire_pull_request()
elif conv.get("github", {}).get("pr_review"):
    afficher_options_analyse()
    afficher_note_filtre()
    afficher_revue_pull_request(conv["github"]["pr_review"])
    for rang, echange in enumerate(echanges):
        afficher_echange(echange, rang, echanges)
elif echanges:
    st.markdown(
        f"<div class='titre-conversation'>{html.escape(conv['titre'])}</div>",
        unsafe_allow_html=True,
    )
    st.markdown(f"<span class='infos'>{len(echanges)} requête(s) sur {MAX_REQUETES} · "
                f"dernière activité : {echanges[-1]['date']}</span>", unsafe_allow_html=True)
    afficher_options_analyse()
    afficher_note_filtre()
    st.divider()
    for rang, echange in enumerate(echanges):
        afficher_echange(echange, rang, echanges)
else:
    afficher_accueil()

# ------------------------------------------------------------------ zone de saisie fixée en bas
if not mode_pr and st.session_state.edition is None:
    with st.bottom:
        if limite_atteinte:
            st.caption(f"Cette conversation a atteint la limite de {MAX_REQUETES} requêtes. "
                       "Vous pouvez modifier un code existant ou démarrer une nouvelle conversation.")
        saisie = st.chat_input(
            "Saisissez une URL de Pull Request GitHub ou collez votre code ici…",
            key="code-composer",
            disabled=limite_atteinte, accept_file=True, file_type=EXTENSIONS,
        )
        st.markdown(
            '<div class="composer-hint">Collez du code, ajoutez un fichier ou soumettez une URL de PR GitHub · '
            'Analyse locale multilangage</div>',
                    unsafe_allow_html=True)
else:
    saisie = None

# ------------------------------------------------------------------ envois
envoi = None
if saisie:
    if isinstance(saisie, str):
        if saisie.strip():
            envoi = {"code": saisie, "nom": "", "origine": None}
    elif saisie.files and saisie.text.strip():
        st.warning("Envoyez le fichier et le texte dans deux messages séparés.")
    elif saisie.files:
        fichier = saisie.files[0]
        envoi = {"code": fichier.getvalue().decode("utf-8", errors="replace"),
                 "nom": fichier.name, "origine": None}
    elif saisie.text.strip():
        envoi = {"code": saisie.text, "nom": "", "origine": None}

if envoi is not None and (not limite_atteinte or envoi.get("origine") is not None):
    if not envoi["code"].strip():
        st.warning("Collez du code ou importez un fichier avant de lancer l'analyse.")
    else:
        reference_pr = (
            reference_pr_depuis_saisie(envoi["code"])
            if not envoi.get("nom") and envoi.get("origine") is None
            else None
        )
        if reference_pr:
            traiter_reference_pr(reference_pr)
        else:
            traiter_envoi(envoi["code"], envoi["nom"], envoi["origine"])

# Après une analyse, la page descend vers la nouvelle réponse
cible_defilement = st.session_state.pop("defiler", None)
if cible_defilement:
    defiler_vers_le_bas(cible_defilement)
