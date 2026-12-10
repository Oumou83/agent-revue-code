# app.py
# Interface web de l'agent de revue de code, organisée comme une conversation :
# - les échanges (code envoyé + réponse de l'agent) s'empilent dans la partie centrale ;
# - le code envoyé peut être modifié dans son message ; les versions précédentes restent archivées ;
# - le compositeur en bas accepte le code collé et les fichiers importés ;
# - une conversation accepte jusqu'à 12 requêtes, se supprime après confirmation, et reste
#   disponible dans l'historique classé par dernière activité.
# Lancement :  streamlit run app.py

import html
import json
import os
import re

import requests
import streamlit as st

from agent import historique
from agent.langages import LANGAGES
from agent.github_review import analyser_pull_request as examiner_pull_request
from agent.pipeline import ErreurAnalyse, LangageNonReconnu, analyser
from agent.rapport_pdf import generer_pdf

MAX_REQUETES = 12
ETIQUETTES_ANALYSE = {
    "Chargement du code": "Préparation de l'analyse...",
    "Analyse en cours": "Analyse du code en cours...",
    "Vérification de la syntaxe": "Vérification des problèmes détectés...",
    "Génération du rapport": "Génération du rapport...",
}

st.set_page_config(page_title="CodeLens AI", layout="wide")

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
       --muted:#64748B; --border:#E2E8F0;}
html, body, [class*="css"] {font-family: Inter, ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;}
[data-testid="stAppViewContainer"] {background:var(--white);}
[data-testid="stHeader"] {background:transparent;}
.block-container {max-width:1080px; padding:2rem 2rem 1rem;}
[data-testid="stMainBlockContainer"] {padding-bottom:12rem !important;}
[data-testid="stSidebar"] {background:var(--canvas); border-right:1px solid var(--border);}
[data-testid="stSidebarUserContent"] {padding-top:1rem;}
[data-testid="stSidebar"] [data-testid="stButton"] button {border-radius:10px;}
[data-testid="stBaseButton-primary"] {background:var(--teal); border-color:var(--teal);}
[data-testid="stBaseButton-primary"]:hover {background:#116B64; border-color:#116B64;}
.logo-agent {display:flex; align-items:center; gap:13px; margin:-.15rem 0 .85rem; color:var(--navy);}
.logo-mark {width:54px; height:54px; flex:none;}
.logo-agent strong {display:block; font-size:1.42rem; line-height:1.1; letter-spacing:-.025em;}
.logo-agent small {display:block; margin-top:5px; color:var(--muted); font-size:.78rem; font-weight:450;}
.sidebar-section {margin:.85rem 0 .35rem; color:var(--muted); font-size:.72rem;
                  font-weight:700; letter-spacing:.08em; text-transform:uppercase;}
.empty-state {max-width:780px; margin:8vh auto 0; text-align:center;}
.empty-state h1 {color:var(--navy); font-size:2.55rem; letter-spacing:-.045em; font-weight:720;}
.empty-state p {color:var(--muted); font-size:1.05rem; line-height:1.65;}
.home-cards {max-width:760px; margin:2rem auto 0;}
[class*="st-key-home-code-card"], [class*="st-key-home-pr-card"] {
    min-height:150px; padding:1rem 1rem .75rem; border:1px solid var(--border);
    border-radius:16px; background:#fff; transition:border-color .15s, box-shadow .15s;
}
[class*="st-key-home-code-card"]:hover, [class*="st-key-home-pr-card"]:hover {
    border-color:#B8D7D3; box-shadow:0 4px 16px #142D4E0A;
}
[class*="st-key-home-code-card"] [data-testid="stButton"] button,
[class*="st-key-home-pr-card"] [data-testid="stButton"] button {
    min-height:2.8rem; justify-content:flex-start; border:0; background:transparent;
    color:var(--navy); font-weight:650; padding:.4rem .2rem;
}
[class*="st-key-home-code-card"] [data-testid="stButton"] button:hover,
[class*="st-key-home-pr-card"] [data-testid="stButton"] button:hover {background:#F1F7F6;}
[class*="st-key-home-code-card"] [data-testid="stMarkdownContainer"] p,
[class*="st-key-home-pr-card"] [data-testid="stMarkdownContainer"] p {
    color:var(--muted); font-size:.88rem; line-height:1.5;
}
[data-testid="stChatInput"] {max-width:900px; margin:0 auto;}
[data-testid="stChatInput"] textarea {min-height:58px; border-radius:14px !important;}
[data-testid="stChatInput"] > div {border:1px solid #D7E0E8; border-radius:16px;
    box-shadow:0 3px 12px #142D4E0A; background:#fff;}
[data-testid="stChatInput"] > div:focus-within {border-color:var(--teal);
    box-shadow:0 0 0 1px var(--teal), 0 3px 12px #142D4E0A;}
.composer-hint {max-width:900px; margin:.2rem auto 0; color:var(--muted); font-size:.74rem; text-align:center;}
.titre-conversation {color:var(--navy); font-size:1.05rem; font-weight:680; margin:0 0 .25rem;}
.infos {color:var(--muted); font-size:.82rem;}
[data-testid="stChatMessage"] {border:0; padding:.7rem 0;}
[data-testid="stChatMessage"] [data-testid="stMarkdown"] {line-height:1.65;}
[data-testid="stChatMessage"] [data-testid="stCode"] {border-radius:12px;}
[data-testid="stChatMessage"] [data-testid="stChatMessageContent"] {border-radius:16px;}
[class*="st-key-user-bubble"] [data-testid="stChatMessage"] {
    background:#F4F7FA; border:1px solid var(--border); border-radius:16px;
    padding:.55rem .75rem; margin-left:auto;
}
[class*="st-key-history-item"] {
    box-sizing:border-box; margin:.16rem 0; padding:.16rem .22rem .08rem;
    background:#fff; border:1px solid var(--border); border-radius:12px;
    transition:border-color .15s, box-shadow .15s;
}
[class*="st-key-history-item"]:hover {
    border-color:#CBD5E1; box-shadow:0 2px 8px #142D4E0A;
}
[class*="st-key-history-item"] [data-testid="stColumn"] > [data-testid="stVerticalBlock"] {
    gap:.08rem !important;
}
[class*="st-key-history-item"] [data-testid="stPopover"] > button {
    min-width:2.2rem; width:2.2rem; height:2.2rem; border:0; color:var(--muted);
    background:transparent; border-radius:9px; padding:0;
}
[class*="st-key-history-item"] [data-testid="stHorizontalBlock"] {flex-wrap:nowrap !important;}
[class*="st-key-history-item"] [data-testid="stColumn"]:first-child {
    flex:1 1 0% !important; width:0 !important; min-width:0 !important;}
[class*="st-key-history-item"] [data-testid="stColumn"]:last-child {
    flex:0 0 42px !important; width:42px !important; min-width:42px !important;}
[class*="st-key-history-item"] [data-testid="stPopover"] button:hover {background:#E7EEF3; color:var(--teal);}
[data-testid="stPopoverBody"] {width:176px !important; min-width:176px !important;
    padding:.35rem !important; border-radius:13px !important; box-shadow:0 8px 22px #142D4E18 !important;}
[data-testid="stPopoverBody"] [data-testid="stButton"] {width:100%;}
[data-testid="stPopoverBody"] [data-testid="stButton"] button {width:100%; min-height:2.1rem;
    justify-content:flex-start; border:0; padding:.35rem .55rem; white-space:nowrap; font-size:.88rem;}
[class*="st-key-history-item"] [data-testid="stButton"] button {justify-content:flex-start;
    text-align:left; white-space:normal; overflow-wrap:anywhere; line-height:1.35;
    height:auto; border:0; min-height:2.05rem; padding:.32rem .55rem;}
[class*="st-key-history-item"] [data-testid="stButton"] button[kind="tertiary"] {
    color:var(--navy); background:transparent;}
[class*="st-key-history-item"] [data-testid="stCaptionContainer"] p {
    margin:-.2rem .55rem .08rem; color:var(--muted); font-size:.68rem; line-height:1.15;}
.st-key-history-list {
    max-height:min(54vh, 560px); overflow-y:auto; overflow-x:hidden;
    padding-right:.18rem; scrollbar-width:thin; scrollbar-color:#AAB8C8 transparent;
}
.st-key-history-list::-webkit-scrollbar {width:6px;}
.st-key-history-list::-webkit-scrollbar-thumb {background:#AAB8C8; border-radius:8px;}
[class*="st-key-code-block-"] {position:relative;}
[class*="st-key-code-block-"] button[aria-label="Copy to clipboard"] {display:none !important;}
[class*="st-key-code-block-"] [data-testid="stCode"] pre {
    padding-right:3rem !important; padding-bottom:2.5rem !important;
}
[class*="st-key-code-actions-"] {
    position:absolute !important; right:.55rem; bottom:.55rem; z-index:3;
    width:max-content; opacity:0; pointer-events:none; transition:opacity .15s ease;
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
.st-key-theme-toggle {display:flex; justify-content:flex-end; margin-top:.25rem;}
.st-key-theme-toggle button {
    width:2.5rem; height:2.5rem; min-height:2.5rem; padding:0;
    justify-content:center; border-radius:50%;
}
[class*="st-key-history-item"] [data-testid="stButton"] button[kind="primary"] {
    background:var(--teal) !important; color:#fff !important; font-weight:650;}
[class*="st-key-history-item"] [data-testid="stButton"] button[kind="primary"]:hover {
    background:#116B64 !important;}
[data-testid="stExpander"] {border:1px solid var(--border); border-radius:12px; background:#fff;}
[data-testid="stDownloadButton"] button {background:transparent; border:0; color:var(--muted);
    font-size:.82rem; padding:.35rem .6rem;}
[data-testid="stDownloadButton"] button:hover {background:#F1F5F9; color:var(--navy);}
div[class*="st-key-message-actions"] [data-testid="stButton"] button {
    background:#fff; border:1px solid var(--border); border-radius:9px; color:var(--muted);
    font-size:.82rem; padding:.35rem .6rem; min-height:2.25rem;}
div[class*="st-key-message-actions"] [data-testid="stButton"] button:hover {
    background:#EFF7F6; border-color:#B8D7D3; color:var(--teal);}
div[class*="st-key-edition-zone"] [data-testid="stButton"] button {
    min-height:2.25rem; border-radius:10px; white-space:nowrap;}
.pr-header {padding:1.25rem 1.4rem; border:1px solid var(--border); border-radius:16px;
    background:#fff; margin:.75rem 0 1.5rem;}
.pr-header h2 {color:var(--navy); font-size:1.35rem; margin:.2rem 0 .65rem;}
.pr-meta {color:var(--muted); font-size:.88rem; line-height:1.7;}
.pr-file-title {color:var(--navy); font-weight:620;}
[class*="st-key-pr-form"] {max-width:720px; margin:2rem auto; padding:1.5rem;
    background:#fff; border:1px solid var(--border); border-radius:18px;}
@media (max-width: 700px) {
    .block-container {padding:1.2rem .85rem .75rem;}
    .empty-state {margin:4vh auto 0;}
    .empty-state h1 {font-size:1.9rem;}
    .empty-state p {font-size:.96rem;}
    .home-cards {margin-top:.9rem;}
    [class*="st-key-home-code-card"], [class*="st-key-home-pr-card"] {min-height:126px; padding:.7rem;}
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

# The URL query parameter persists the appearance choice across reloads and navigation.
if "theme" not in st.session_state:
    st.session_state.theme = "dark" if st.query_params.get("theme") == "dark" else "light"
if st.session_state.theme == "dark":
    st.markdown("""
    <style>
    :root {
        color-scheme: dark;
        --navy:#E2E8F0; --teal:#2DD4BF; --canvas:#111B2E; --white:#0B1220;
        --muted:#A7B4C7; --border:#29384E;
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
    [class*="st-key-user-bubble"] [data-testid="stChatMessage"] {
        background:#111B2E !important; border-color:#29384E !important; color:#E2E8F0;
    }
    [data-testid="stPopoverBody"], [data-testid="stPopoverBody"] > div {
        background:#162235 !important; border-color:#35465E !important; color:#E2E8F0;
    }
    [data-testid="stBaseButton-secondary"], [data-testid="stBaseButton-tertiary"],
    [data-testid="stDownloadButton"] button,
    div[class*="st-key-message-actions"] [data-testid="stButton"] button {
        background:#162235 !important; border-color:#35465E !important; color:#D7E0EC !important;
    }
    [class*="st-key-code-actions-"] [data-testid="stButton"] button,
    .copy-control button {
        background:#162235 !important; border-color:#35465E !important; color:#D7E0EC !important;
    }
    [data-testid="stBaseButton-secondary"]:hover,
    [data-testid="stBaseButton-tertiary"]:hover {background:#20334A !important;}
    [class*="st-key-home-code-card"] [data-testid="stButton"] button,
    [class*="st-key-home-pr-card"] [data-testid="stButton"] button {color:#E2E8F0;}
    [class*="st-key-home-code-card"] [data-testid="stMarkdownContainer"] p,
    [class*="st-key-home-pr-card"] [data-testid="stMarkdownContainer"] p {color:#A7B4C7;}
    [data-testid="stCode"], pre, code {background:#101827 !important; color:#D7E0EC;}
    .empty-state h1, .titre-conversation, .pr-header h2, .pr-file-title {color:#E2E8F0;}
    .empty-state p, .infos, .pr-meta, .composer-hint {color:#A7B4C7;}
    [data-testid="stAlert"] {background:#162235; color:#E2E8F0;}
    [data-testid="stHorizontalBlock"] hr {border-color:#29384E;}
    .st-key-history-list {scrollbar-color:#52657E transparent;}
    .st-key-history-list::-webkit-scrollbar-thumb {background:#52657E;}
    </style>
    """, unsafe_allow_html=True)

INTRODUCTIONS = {
    "Corrections nécessaires": "J'ai analysé votre code : il contient des failles ou des erreurs "
                               "à corriger avant de l'intégrer.",
    "Améliorations recommandées": "J'ai analysé votre code : il semble fonctionnel, mais quelques "
                                  "améliorations sont recommandées.",
    "Prêt à être intégré": "J'ai analysé votre code : je n'ai relevé aucun problème bloquant.",
}


def nouvelle_conversation():
    return {"id": None, "titre": "", "echanges": [], "epingle": False, "github": {}}


def conversation_depuis_url():
    identifiant = st.query_params.get("conversation")
    if identifiant is None:
        return nouvelle_conversation()
    try:
        conversation = historique.charger(int(identifiant))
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
    st.session_state.interface_mode = "home"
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
    conversation = historique.charger(identifiant)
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
def afficher_rapport(r, cle):
    """Le rapport se lit comme une réponse : introduction, puis chaque faille en rubriques."""
    if r["verdict"] == "Prêt à être intégré":
        st.markdown("Les contrôles locaux n'ont pas relevé de problème. Cette analyse statique ne prouve pas "
                    "l'absence de défauts et ne remplace pas l'exécution des tests.")
    else:
        st.markdown(INTRODUCTIONS.get(r["verdict"], "J'ai analysé votre code."))

    for i, p in enumerate(r["problemes"], start=1):
        couleur = GRAVITE_COULEUR.get(p["gravite"], "#667085")
        st.markdown(f"#### {i}. {p['titre']}")
        niveau = f"<span class='badge' style='background:{couleur}'>{p['gravite']}</span>"
        if p.get("ligne"):
            niveau += f"<span class='infos'>Ligne {p['ligne']}</span>"
        st.markdown(niveau, unsafe_allow_html=True)
        if p.get("probleme"):
            st.markdown(f"**Le problème :** {p['probleme']}")
        if p.get("cause"):
            st.markdown(f"**Pourquoi cela arrive :** {p['cause']}")
        if p.get("risque"):
            st.markdown(f"**Risque :** {p['risque']}")
        if p.get("partie"):
            st.markdown(f"**Partie concernée :** {p['partie']}")
        if p.get("extrait"):
            afficher_bloc_code(
                p["extrait"], f"finding-{cle}-{i}-excerpt", r["code_langage"] or None)
        if p.get("solution"):
            st.markdown(f"**Comment le corriger :** {p['solution']}")
        if p.get("correction"):
            st.markdown("**Exemple de code corrigé :**")
            afficher_bloc_code(
                p["correction"], f"finding-{cle}-{i}-fix", r["code_langage"] or None)

    if r.get("optimisations"):
        st.markdown("#### Optimisations possibles")
        for i, o in enumerate(r["optimisations"], start=1):
            ligne = f" (ligne {o['ligne']})" if o.get("ligne") else ""
            st.markdown(f"- {o['description']}{ligne}")
            if o.get("suggestion"):
                afficher_bloc_code(
                    o["suggestion"], f"optimization-{cle}-{i}", r["code_langage"] or None)

    st.caption("Les tests du projet n'ont pas été exécutés.")


def afficher_bouton_copier(code, cle):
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
      .copy-control button{{cursor:pointer}}
    </style>
    <script>
      (() => {{
      const codeToCopy = {contenu};
      const button = document.getElementById("copier-{cle}");
      button.addEventListener("click", async () => {{
        try {{
          await navigator.clipboard.writeText(codeToCopy);
        }} catch (error) {{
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


def afficher_bloc_code(code, cle, langage=None, rang_a_modifier=None):
    with st.container(key=f"code-block-{cle}"):
        st.code(code, language=langage)
        with st.container(key=f"code-actions-{cle}"):
            colonnes = st.columns([1, 1] if rang_a_modifier is not None else [1])
            with colonnes[0]:
                afficher_bouton_copier(code, cle)
            if rang_a_modifier is not None:
                with colonnes[1]:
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
    constats = sum(len(f["rapport"]["problemes"]) for f in analyses)
    if revue.get("erreur"):
        st.warning(revue["erreur"])
    elif not fichiers:
        st.info("Cette Pull Request ne contient aucun fichier modifié.")
    elif not analyses:
        st.info("Les changements et leurs différences sont affichés ci-dessous.")
    elif constats:
        st.markdown(f"La revue a relevé des points à vérifier dans **{sum(bool(f['rapport']['problemes']) for f in analyses)}** fichier(s).")
    else:
        st.markdown(f"La revue a examiné **{len(analyses)}** fichier(s) de code sans relever de problème dans les contrôles effectués.")

    st.markdown(f"#### Fichiers modifiés · {revue.get('fichiers_modifies', len(fichiers))}")
    for index, fichier in enumerate(fichiers):
        libelle = (f"{fichier['nom']} · +{fichier['ajouts']} −{fichier['suppressions']}"
                   if fichier.get("statut") != "removed" else f"{fichier['nom']} · supprimé")
        with st.expander(libelle, expanded=False):
            st.caption(f"{fichier.get('statut', 'modifié')} · {fichier.get('langage') or 'fichier non pris en charge'}")
            if fichier.get("diff"):
                st.markdown("**Diff de la Pull Request**")
                afficher_bloc_code(fichier["diff"], f"pr-diff-{index}", "diff")
            else:
                st.caption("Aucune différence textuelle disponible pour ce fichier.")
            if fichier.get("rapport"):
                st.markdown("**Analyse du fichier**")
                afficher_rapport(fichier["rapport"], f"pr-{index}")
                base = os.path.splitext(fichier["nom"])[0].replace("/", "_")
                st.download_button(
                    "Exporter l'analyse en PDF", data=generer_pdf(fichier["rapport"]),
                    file_name=f"revue_{base}.pdf", mime="application/pdf",
                    key=f"pr-pdf-{index}", icon=":material/download:",
                )
            elif fichier.get("erreur"):
                st.warning(fichier["erreur"])
            elif not fichier.get("langage"):
                st.caption("Ce type de fichier est présenté pour référence, sans analyse automatique.")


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
        try:
            with st.status("Préparation de l'analyse…", expanded=True) as statut:
                revue = examiner_pull_request(
                    reference, etape=lambda message: statut.update(label=message, expanded=True))
                statut.update(label="Analyse terminée", state="complete", expanded=False)
        except (ValueError, requests.RequestException) as erreur:
            st.session_state.pr_error = f"Impossible de charger cette Pull Request : {erreur}"
            st.rerun()
        conversation = nouvelle_conversation()
        conversation["titre"] = historique.generer_titre(
            pr_numero=revue["numero"], pr_titre=revue.get("titre"))
        conversation["github"] = {"pr_review": revue}
        conversation["id"] = historique.enregistrer(conversation)
        st.session_state.conv = conversation
        st.query_params["conversation"] = str(conversation["id"])
        st.session_state.interface_mode = "home"
        st.session_state.pr_error = None
        st.rerun()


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
                        st.text_area("Code", key=f"texte_edition_{rang}", height=220,
                                     placeholder="Modifiez directement votre code ici…",
                                     label_visibility="collapsed")
                        actions = st.columns([5, 1, 1], vertical_alignment="center")
                        actions[1].button("Annuler", key=f"cancel_edit_{rang}", type="tertiary",
                                          width="stretch", on_click=annuler_edition)
                        if actions[2].button("Analyser", key=f"save_edit_{rang}", type="primary",
                                             icon=":material/arrow_upward:", width="stretch"):
                            st.session_state.a_modifier = {
                                "code": st.session_state[f"texte_edition_{rang}"], "origine": rang}
                            st.session_state.edition = None
                else:
                    entete_code = (f"{echange['nom_fichier']} · {echange['langage'] or 'Code'}"
                                   f" · {echange['nb_lignes']} lignes")
                    with st.expander(entete_code, expanded=False):
                        afficher_bloc_code(
                            echange["code"], f"source-{rang}", echange["code_langage"] or None,
                            rang_a_modifier=rang,
                        )
    assistant_col, droite_vide = st.columns([3, 1], gap="small")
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
                afficher_rapport(dict(echange["rapport"], code_source=echange["code"]), rang)
                base = os.path.splitext(echange["nom_fichier"])[0]
                with st.container(key=f"message-actions-assistant-{rang}"):
                    st.download_button("Exporter en PDF", data=generer_pdf(echange["rapport"]),
                                       file_name=f"revue_{base}.pdf", mime="application/pdf",
                                       key=f"pdf_{rang}", icon=":material/download:", width="content")


def ajouter_echange(echange):
    conv = st.session_state.conv
    conv["echanges"].append(echange)
    if not conv["titre"]:
        conv["titre"] = historique.generer_titre(
            code=echange.get("code", ""),
            nom_fichier=echange.get("nom_fichier", ""),
            langage=echange.get("code_langage", ""),
        )
    conv["id"] = historique.enregistrer(conv)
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
    assistant_col, _ = st.columns([3, 1], gap="small")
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
                    echange = _echange_erreur(code, nb_lignes, str(erreur), nom_importe or "code")
                    echange["langage_a_choisir"] = isinstance(erreur, LangageNonReconnu)
                except Exception as erreur:   # erreur inattendue : message simple
                    echange = _echange_erreur(
                        code, nb_lignes, f"Une erreur inattendue est survenue : {erreur}", nom_importe or "code")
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
        conv["id"] = historique.enregistrer(conv)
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
    with st.container(key=f"history-item-{identifiant}"):
        ouvrir, actions = st.columns([1, 0.36], gap="small", vertical_alignment="top")
        with ouvrir:
            if st.button(
                titre_affiche, key=f"history-open-{identifiant}",
                icon=":material/merge_type:" if conversation.get("est_pr") else ":material/code:",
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
                            placeholder="Ex. Analyse Python — Authentification",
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
                        elif historique.renommer(identifiant, valeur):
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
                        historique.supprimer(identifiant)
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
                        historique.basculer_epingle(identifiant)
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
        description = ("Examinez votre code, détectez les vulnérabilités et améliorez sa qualité "
                       "grâce à l'intelligence artificielle.")
    st.markdown(
        f'<div class="empty-state"><h1>{titre}</h1><p>{description}</p></div>',
        unsafe_allow_html=True,
    )
    if st.session_state.interface_mode != "home":
        return
    with st.container(key="home-cards"):
        code_card, pr_card = st.columns(2, gap="medium")
        with code_card:
            with st.container(key="home-code-card", border=True):
                if st.button(
                    "Analyser du code", key="home-code", icon=":material/code:",
                    type="secondary", width="stretch",
                ):
                    st.session_state.interface_mode = "code"
                    st.session_state.defiler = "composer"
                    st.rerun()
                st.caption("Collez un extrait ou importez un fichier à examiner.")
        with pr_card:
            with st.container(key="home-pr-card", border=True):
                if st.button(
                    "Analyser une Pull Request GitHub", key="home-pr",
                    icon=":material/merge_type:", type="secondary", width="stretch",
                ):
                    st.session_state.interface_mode = "pr"
                    st.session_state.pr_error = None
                    st.rerun()
                st.caption("Consultez les changements et l'analyse des fichiers de la PR.")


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
    if st.button("Nouvelle conversation", type="primary", width="stretch", icon=":material/add:"):
        st.session_state.conv = nouvelle_conversation()
        st.query_params.pop("conversation", None)
        st.session_state.edition = None
        st.session_state.defiler = "composer"
        st.session_state.interface_mode = "home"
        st.session_state.pr_error = None
        st.rerun()
    if st.button(
        "Analyser une Pull Request", key="sidebar-pr", type="secondary",
        width="stretch", icon=":material/merge_type:",
    ):
        st.session_state.interface_mode = "pr"
        st.session_state.pr_error = None
        st.rerun()
    conversations = historique.lister()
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

# ------------------------------------------------------------------ contenu de la conversation
echanges = conv["echanges"]
limite_atteinte = len(echanges) >= MAX_REQUETES
mode_pr = st.session_state.interface_mode == "pr"
if mode_pr:
    afficher_formulaire_pull_request()
elif conv.get("github", {}).get("pr_review"):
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
    st.divider()
    for rang, echange in enumerate(echanges):
        afficher_echange(echange, rang, echanges)
else:
    afficher_accueil()

# ------------------------------------------------------------------ zone de saisie fixée en bas
if not mode_pr:
    with st.bottom:
        if limite_atteinte:
            st.caption(f"Cette conversation a atteint la limite de {MAX_REQUETES} requêtes. "
                       "Vous pouvez modifier un code existant ou démarrer une nouvelle conversation.")
        saisie = st.chat_input("Collez votre code ou ajoutez un fichier…", key="code-composer",
                               disabled=limite_atteinte, accept_file=True, file_type=EXTENSIONS)
        st.markdown('<div class="composer-hint">Analyse multilangage · Détection automatique du langage</div>',
                    unsafe_allow_html=True)
else:
    saisie = None

# ------------------------------------------------------------------ envois
envoi = st.session_state.pop("a_modifier", None)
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
        traiter_envoi(envoi["code"], envoi["nom"], envoi["origine"])

# Après une analyse, la page descend vers la nouvelle réponse
cible_defilement = st.session_state.pop("defiler", None)
if cible_defilement:
    defiler_vers_le_bas(cible_defilement)
