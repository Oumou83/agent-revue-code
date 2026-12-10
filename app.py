# app.py
# Interface web de l'agent de revue de code, organisée comme une conversation :
# - les échanges (code envoyé + réponse de l'agent) s'empilent dans la partie centrale ;
# - la zone de saisie est fixée en bas, avec le bouton « + » pour importer un fichier ;
# - une conversation accepte jusqu'à 12 requêtes et reste disponible dans l'historique.
# Lancement :  streamlit run app.py

import os

import streamlit as st

from agent import historique
from agent.langages import LANGAGES
from agent.pipeline import ErreurAnalyse, analyser
from agent.rapport_pdf import generer_pdf
from agent.rapport_texte import en_markdown

MAX_REQUETES = 12

st.set_page_config(page_title="Revue de code", layout="centered")

# La clé de l'API est lue dans .streamlit/secrets.toml (jamais écrite dans le code)
if "GEMINI_API_KEY" not in os.environ:
    try:
        os.environ["GEMINI_API_KEY"] = st.secrets["GEMINI_API_KEY"]
    except Exception:
        pass

EXTENSIONS = [e.lstrip(".") for langage in LANGAGES.values() for e in langage.extensions]

st.markdown("""
<style>
.block-container {max-width: 820px; padding-top: 2rem; padding-bottom: 1rem;}
@media (max-width: 640px) {
    .block-container {padding-left: 0.75rem; padding-right: 0.75rem;}
}
</style>
""", unsafe_allow_html=True)

INTRODUCTIONS = {
    "Corrections nécessaires": "J'ai analysé votre code : il contient des failles ou des erreurs "
                               "à corriger avant de l'intégrer.",
    "Améliorations recommandées": "J'ai analysé votre code : il semble fonctionnel, mais quelques "
                                  "améliorations sont recommandées.",
    "Prêt à être intégré": "J'ai analysé votre code : je n'ai relevé aucun problème bloquant.",
}


DEFILEMENT_JS = """
<script>
try {
    const doc = window.parent.document;
    const zones = [doc.querySelector('[data-testid="stMain"]'),
                   doc.querySelector('[data-testid="stAppViewContainer"]'),
                   doc.querySelector('section.main')];
    zones.forEach(z => { if (z) z.scrollTo({top: z.scrollHeight, behavior: 'smooth'}); });
    window.parent.scrollTo({top: doc.body.scrollHeight, behavior: 'smooth'});
} catch (e) {}
</script>
"""


def defiler_vers_le_bas():
    """Fait défiler la page jusqu'au bas, où apparaissent l'indicateur et la réponse."""
    st.iframe(DEFILEMENT_JS, height=1)


def nouvelle_conversation():
    return {"id": None, "titre": "", "echanges": []}


# ------------------------------------------------------------------ état de la page
if "conv" not in st.session_state:
    st.session_state.conv = nouvelle_conversation()


def fichier_importe():
    """Dès qu'un fichier est choisi avec le bouton « + », son envoi démarre."""
    fichier = st.session_state.get("import_fichier")
    if fichier is not None:
        st.session_state.a_envoyer = {"code": fichier.getvalue().decode("utf-8", errors="replace"),
                                      "nom": fichier.name}


# ------------------------------------------------------------------ affichage
def afficher_rapport(r, cle):
    """Le rapport se lit comme une réponse : introduction, puis chaque faille en rubriques."""
    st.markdown(INTRODUCTIONS.get(r["verdict"], "J'ai analysé votre code."))

    for i, p in enumerate(r["problemes"], start=1):
        st.markdown(f"#### {i}. {p['titre']}")
        niveau = f"**Gravité :** {p['gravite']}"
        if p.get("ligne"):
            niveau += f"  ·  **Ligne :** {p['ligne']}"
        st.markdown(niveau)
        if p.get("probleme"):
            st.markdown(f"**Le problème :** {p['probleme']}")
        if p.get("cause"):
            st.markdown(f"**Pourquoi cela arrive :** {p['cause']}")
        if p.get("risque"):
            st.markdown(f"**Risque :** {p['risque']}")
        if p.get("partie"):
            st.markdown(f"**Partie concernée :** {p['partie']}")
        if p.get("extrait"):
            st.code(p["extrait"], language=r["code_langage"] or None)
        if p.get("solution"):
            st.markdown(f"**Comment le corriger :** {p['solution']}")
        if p.get("correction"):
            st.markdown("**Exemple de code corrigé :**")
            st.code(p["correction"], language=r["code_langage"] or None)

    if not r["problemes"]:
        st.write("Aucun problème à signaler.")

    if r.get("optimisations"):
        st.markdown("#### Optimisations possibles")
        for o in r["optimisations"]:
            ligne = f" (ligne {o['ligne']})" if o.get("ligne") else ""
            st.markdown(f"- {o['description']}{ligne}")
            if o.get("suggestion"):
                st.code(o["suggestion"], language=r["code_langage"] or None)

    if not r.get("analyse_complete"):
        st.caption("Les explications détaillées sont momentanément indisponibles : "
                   "ce rapport repose sur l'analyse locale.")

    base = os.path.splitext(r["nom_fichier"])[0]
    e1, e2, _ = st.columns([1, 1, 2])
    e1.download_button("Exporter en PDF", data=generer_pdf(r), file_name=f"revue_{base}.pdf",
                       mime="application/pdf", width="stretch", key=f"pdf_{cle}")
    e2.download_button("Exporter en Markdown", data=en_markdown(r), file_name=f"revue_{base}.md",
                       mime="text/markdown", width="stretch", key=f"md_{cle}")


def afficher_echange(echange, rang):
    with st.chat_message("user"):
        with st.expander(f"Code soumis : {echange['nom_fichier']} · {echange['langage'] or 'langage inconnu'}"
                         f" · {echange['nb_lignes']} lignes"):
            st.code(echange["code"], language=echange["code_langage"] or None)
    with st.chat_message("assistant"):
        if echange.get("erreur"):
            st.error(echange["erreur"])
        else:
            rapport = dict(echange["rapport"], code_source=echange["code"])
            afficher_rapport(rapport, rang)


def ajouter_echange(echange):
    conv = st.session_state.conv
    conv["echanges"].append(echange)
    if not conv["titre"]:
        conv["titre"] = echange["nom_fichier"]
    conv["id"] = historique.enregistrer(conv)


def traiter_envoi(code, nom_importe):
    """Affiche la requête, puis l'indicateur d'analyse à l'endroit où arrivera la réponse."""
    nb_lignes = len(code.splitlines())
    with st.chat_message("user"):
        st.code(code, language=None)
    defiler_vers_le_bas()
    with st.chat_message("assistant"):
        with st.status("Votre code est en cours d'analyse…", expanded=True) as statut:
            try:
                rapport = analyser(code, nom_fichier=nom_importe or None, tests=None,
                                   executer_les_tests=False,
                                   etape=lambda m: statut.update(
                                       label=f"Votre code est en cours d'analyse : {m.lower()}…"))
                echange = {"date": rapport["date"], "code": code, "nom_fichier": rapport["nom_fichier"],
                           "langage": rapport["langage"], "code_langage": rapport["code_langage"],
                           "nb_lignes": rapport["nb_lignes"], "rapport": rapport, "erreur": None}
            except ErreurAnalyse as erreur:
                echange = _echange_erreur(code, nb_lignes, str(erreur))
            except Exception as erreur:   # erreur inattendue : message simple
                echange = _echange_erreur(code, nb_lignes, f"Une erreur inattendue est survenue : {erreur}")
            statut.update(label="Analyse terminée", state="complete", expanded=False)
    ajouter_echange(echange)
    st.session_state.defiler = True
    st.rerun()   # la réponse s'affiche à sa place, avec les échanges précédents


def _echange_erreur(code, nb_lignes, message):
    return {"date": "", "code": code, "nom_fichier": "code", "langage": "", "code_langage": "",
            "nb_lignes": nb_lignes, "rapport": None, "erreur": message}


# ------------------------------------------------------------------ barre latérale : historique
with st.sidebar:
    if st.button("Nouvelle conversation", width="stretch"):
        st.session_state.conv = nouvelle_conversation()
        st.rerun()
    st.caption("Historique")
    conversations = historique.lister(30)
    if not conversations:
        st.caption("Aucune conversation pour le moment.")
    for c in conversations:
        if st.button(f"{c['titre']} · {c['nb']} requête(s)", key=f"h{c['id']}",
                     help=c["date"], width="stretch"):
            st.session_state.conv = historique.charger(c["id"])
            st.rerun()

# ------------------------------------------------------------------ contenu de la conversation
conv = st.session_state.conv
if not conv["echanges"]:
    st.title("Revue de code")
    st.caption("Collez votre code dans la zone de saisie en bas de page, ou importez un fichier avec le "
               "bouton +. Le langage est détecté automatiquement. Votre code n'est jamais modifié.")
for rang, echange in enumerate(conv["echanges"]):
    afficher_echange(echange, rang)

# ------------------------------------------------------------------ zone de saisie fixée en bas
limite_atteinte = len(conv["echanges"]) >= MAX_REQUETES
with st.bottom:
    if limite_atteinte:
        st.caption(f"Cette conversation a atteint la limite de {MAX_REQUETES} requêtes. "
                   "Démarrez une nouvelle conversation pour continuer.")
    colonne_plus, colonne_saisie = st.columns([1, 12], vertical_alignment="bottom")
    with colonne_plus:
        with st.popover("+", help="Importer un fichier de code", disabled=limite_atteinte):
            st.file_uploader("Fichier de code", type=EXTENSIONS, key="import_fichier",
                             on_change=fichier_importe)
    with colonne_saisie:
        saisie = st.chat_input("Collez votre code ici…", disabled=limite_atteinte)

# ------------------------------------------------------------------ envoi
envoi = st.session_state.pop("a_envoyer", None)
if saisie and saisie.strip():
    envoi = {"code": saisie, "nom": ""}

if envoi is not None and not limite_atteinte:
    if not envoi["code"].strip():
        st.warning("Collez du code ou importez un fichier avant de lancer l'analyse.")
    else:
        traiter_envoi(envoi["code"], envoi["nom"])

# Après une analyse, la page descend vers la nouvelle réponse
if st.session_state.pop("defiler", False):
    defiler_vers_le_bas()
