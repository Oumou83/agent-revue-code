# app.py
# Interface web de l'agent de revue de code, organisée comme une conversation :
# - les échanges (code envoyé + réponse de l'agent) s'empilent dans la partie centrale ;
# - le code envoyé peut être modifié : la version modifiée donne un nouveau rapport,
#   et l'ancien échange reste dans la conversation ;
# - la zone de saisie est fixée en bas, avec le bouton « + » pour importer un fichier ;
# - une conversation accepte jusqu'à 12 requêtes, se supprime après confirmation, et reste
#   disponible dans l'historique classé par dernière activité.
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

# Couleurs de gravité : utilisées uniquement à l'intérieur des rapports
GRAVITE_COULEUR = {"Critique": "#B42318", "Élevé": "#C4320A", "Moyen": "#B54708", "Faible": "#067647"}

st.markdown("""
<style>
.block-container {max-width: 840px; padding-top: 1.5rem; padding-bottom: 1rem;}
@media (max-width: 640px) {
    .block-container {padding-left: 0.75rem; padding-right: 0.75rem;}
}
.titre-conversation {font-size: 1.15rem; font-weight: 700; color: #1F4E79; margin-bottom: 0;}
.infos {color: #667085; font-size: 0.85rem;}
.badge {display: inline-block; padding: 1px 9px; border-radius: 10px; color: #FFFFFF;
        font-size: 0.78rem; font-weight: 600; margin-right: 6px;}
.version {display: inline-block; padding: 1px 9px; border-radius: 10px; background: #E8F0FA;
          color: #1F4E79; font-size: 0.78rem; font-weight: 600; margin-bottom: 4px;}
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
    return {"id": None, "titre": "", "echanges": []}


# ------------------------------------------------------------------ état de la page
if "conv" not in st.session_state:
    st.session_state.conv = nouvelle_conversation()
if "edition" not in st.session_state:
    st.session_state.edition = None          # {"origine": rang} pendant une modification


def fichier_importe():
    """Dès qu'un fichier est choisi avec le bouton « + », son envoi démarre."""
    fichier = st.session_state.get("import_fichier")
    if fichier is not None:
        st.session_state.a_envoyer = {"code": fichier.getvalue().decode("utf-8", errors="replace"),
                                      "nom": fichier.name, "origine": None}


def demarrer_edition(rang):
    """Le code original réapparaît dans une zone modifiable. L'échange d'origine n'est pas touché."""
    st.session_state.edition = {"origine": rang}
    st.session_state["texte_edition"] = st.session_state.conv["echanges"][rang]["code"]


def annuler_edition():
    st.session_state.edition = None


def charger_conversation(identifiant):
    st.session_state.conv = historique.charger(identifiant)
    st.session_state.edition = None


def racine_de(echanges, rang):
    """Rang de la requête d'origine dont est issue une version (une version = une requête modifiée)."""
    return echanges[rang].get("racine", rang)


# ------------------------------------------------------------------ affichage du rapport
def afficher_rapport(r, cle):
    """Le rapport se lit comme une réponse : introduction, puis chaque faille en rubriques."""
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


def afficher_echange(echange, rang, echanges):
    racine = racine_de(echanges, rang)
    with st.chat_message("user"):
        if echange.get("version", 1) > 1:
            st.markdown(f"<span class='version'>Version {echange['version']} du code · modifiée à partir "
                        f"de la requête {racine + 1}</span>", unsafe_allow_html=True)
        with st.expander(f"Code soumis : {echange['nom_fichier']} · {echange['langage'] or 'langage inconnu'}"
                         f" · {echange['nb_lignes']} lignes"):
            st.code(echange["code"], language=echange["code_langage"] or None)
        st.button("Modifier", key=f"edit_{rang}", icon=":material/edit:", type="tertiary",
                  on_click=demarrer_edition, args=(rang,), help="Modifier ce code et relancer l'analyse")
    with st.chat_message("assistant"):
        if echange.get("erreur"):
            st.error(echange["erreur"])
        else:
            afficher_rapport(dict(echange["rapport"], code_source=echange["code"]), rang)


def ajouter_echange(echange):
    conv = st.session_state.conv
    conv["echanges"].append(echange)
    if not conv["titre"]:
        conv["titre"] = echange["nom_fichier"]
    conv["id"] = historique.enregistrer(conv)


def traiter_envoi(code, nom_importe, origine=None):
    """Affiche la requête, puis l'indicateur d'analyse à l'endroit où arrivera la réponse."""
    conv = st.session_state.conv
    echanges = conv["echanges"]
    rang = len(echanges)
    nb_lignes = len(code.splitlines())
    st.session_state.edition = None
    with st.chat_message("user"):
        if origine is not None:
            st.markdown("<span class='version'>Version modifiée du code</span>", unsafe_allow_html=True)
        st.code(code, language=None)
    defiler_vers_le_bas()
    with st.chat_message("assistant"):
        libelle = "La version modifiée" if origine is not None else "Votre code"
        with st.status(f"{libelle} est en cours d'analyse…", expanded=True) as statut:
            try:
                rapport = analyser(code, nom_fichier=nom_importe or None, tests=None,
                                   executer_les_tests=False,
                                   etape=lambda m: statut.update(
                                       label=f"{libelle} est en cours d'analyse : {m.lower()}…"))
                echange = {"date": rapport["date"], "code": code, "nom_fichier": rapport["nom_fichier"],
                           "langage": rapport["langage"], "code_langage": rapport["code_langage"],
                           "nb_lignes": rapport["nb_lignes"], "rapport": rapport, "erreur": None}
            except ErreurAnalyse as erreur:
                echange = _echange_erreur(code, nb_lignes, str(erreur))
            except Exception as erreur:   # erreur inattendue : message simple
                echange = _echange_erreur(code, nb_lignes, f"Une erreur inattendue est survenue : {erreur}")
            statut.update(label="Analyse terminée", state="complete", expanded=False)

    # Lien avec la requête d'origine : une version modifiée garde la trace de son ancêtre
    if origine is None:
        echange.update({"origine": None, "racine": rang, "version": 1})
    else:
        racine = racine_de(echanges, origine)
        deja = sum(1 for i in range(len(echanges)) if racine_de(echanges, i) == racine)
        echange.update({"origine": origine, "racine": racine, "version": deja + 1})
    ajouter_echange(echange)
    st.session_state.flash = ("Version modifiée analysée : un nouveau rapport a été ajouté."
                              if origine is not None else "Analyse terminée.")
    st.session_state.defiler = True
    st.rerun()   # la réponse s'affiche à sa place, avec les échanges précédents


def _echange_erreur(code, nb_lignes, message):
    from datetime import datetime
    return {"date": datetime.now().strftime("%d/%m/%Y %H:%M"), "code": code, "nom_fichier": "code",
            "langage": "", "code_langage": "", "nb_lignes": nb_lignes, "rapport": None, "erreur": message}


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


@st.dialog("Supprimer cette conversation ?")
def confirmer_suppression(identifiant, titre):
    st.write(f"« {titre} » sera supprimée définitivement, avec toutes ses requêtes, ses codes et ses rapports. "
             "Les autres conversations ne sont pas touchées.")
    c1, c2 = st.columns(2)
    if c1.button("Supprimer", type="primary", width="stretch"):
        historique.supprimer(identifiant)
        if st.session_state.conv.get("id") == identifiant:
            st.session_state.conv = nouvelle_conversation()
            st.session_state.edition = None
        st.session_state.flash = "Conversation supprimée."
        st.rerun()
    if c2.button("Annuler", width="stretch"):
        st.rerun()


# ------------------------------------------------------------------ message de confirmation
if st.session_state.get("flash"):
    st.toast(st.session_state.pop("flash"))

# ------------------------------------------------------------------ barre latérale : historique
conv = st.session_state.conv
with st.sidebar:
    if st.button("Nouvelle conversation", type="primary", width="stretch", icon=":material/add:"):
        st.session_state.conv = nouvelle_conversation()
        st.session_state.edition = None
        st.rerun()
    st.caption("Historique · les plus récentes en premier")
    conversations = historique.lister(50)
    if not conversations:
        st.caption("Aucune conversation pour le moment.")
    for c in conversations:
        actif = c["id"] == conv.get("id")
        col_ouvrir, col_supprimer = st.columns([6, 1], vertical_alignment="center")
        with col_ouvrir:
            if st.button(("● " if actif else "") + c["titre"], key=f"h{c['id']}",
                         type="primary" if actif else "secondary", help=f"{c['date']} · {c['nb']} requête(s)",
                         width="stretch"):
                charger_conversation(c["id"])
                st.rerun()
        with col_supprimer:
            if st.button("", key=f"s{c['id']}", icon=":material/delete:", type="tertiary",
                         help="Supprimer cette conversation"):
                confirmer_suppression(c["id"], c["titre"])

# ------------------------------------------------------------------ contenu de la conversation
echanges = conv["echanges"]
limite_atteinte = len(echanges) >= MAX_REQUETES
if not echanges:
    st.title("Revue de code")
    st.caption("Collez votre code dans la zone de saisie en bas de page, ou importez un fichier avec le "
               "bouton +. Le langage est détecté automatiquement. Votre code n'est jamais modifié.")
else:
    st.markdown(f"<div class='titre-conversation'>{conv['titre']}</div>", unsafe_allow_html=True)
    st.markdown(f"<span class='infos'>{len(echanges)} requête(s) sur {MAX_REQUETES} · "
                f"dernière activité : {echanges[-1]['date']}</span>", unsafe_allow_html=True)
    st.divider()
for rang, echange in enumerate(echanges):
    afficher_echange(echange, rang, echanges)

# ------------------------------------------------------------------ modification d'un code envoyé
envoi_modification = None
edition = st.session_state.edition
if edition is not None and edition["origine"] < len(echanges):
    origine = edition["origine"]
    with st.container(border=True):
        st.markdown(f"**Modifier le code de la requête {origine + 1}**")
        st.markdown("<span class='infos'>Le code d'origine reste conservé dans la conversation. "
                    "La version modifiée donnera un nouveau rapport.</span>", unsafe_allow_html=True)
        st.text_area("Code modifié", key="texte_edition", height=260, label_visibility="collapsed")
        c1, c2 = st.columns(2)
        if c1.button("Analyser cette version", type="primary", width="stretch", disabled=limite_atteinte):
            envoi_modification = {"code": st.session_state["texte_edition"], "origine": origine}
        c2.button("Annuler", width="stretch", on_click=annuler_edition)

# ------------------------------------------------------------------ zone de saisie fixée en bas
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

# ------------------------------------------------------------------ envois
envoi = st.session_state.pop("a_envoyer", None)
if saisie and saisie.strip():
    envoi = {"code": saisie, "nom": "", "origine": None}
if envoi_modification is not None:
    envoi = {"code": envoi_modification["code"], "nom": "", "origine": envoi_modification["origine"]}

if envoi is not None and not limite_atteinte:
    if not envoi["code"].strip():
        st.warning("Collez du code ou importez un fichier avant de lancer l'analyse.")
    else:
        traiter_envoi(envoi["code"], envoi["nom"], envoi["origine"])

# Après une analyse, la page descend vers la nouvelle réponse
if st.session_state.pop("defiler", False):
    defiler_vers_le_bas()
