# app.py
# Interface web de l'agent de revue de code (une seule interface pour tous les langages).
# Lancement :  streamlit run app.py

import os

import streamlit as st

from agent import historique
from agent.langages import LANGAGES, detecter_langage
from agent.pipeline import ErreurAnalyse, analyser
from agent.rapport_pdf import generer_pdf
from agent.rapport_texte import en_markdown

st.set_page_config(page_title="Revue de code", layout="wide")

# La clé de l'API est lue dans .streamlit/secrets.toml (jamais écrite dans le code)
if "GEMINI_API_KEY" not in os.environ:
    try:
        os.environ["GEMINI_API_KEY"] = st.secrets["GEMINI_API_KEY"]
    except Exception:
        pass

COULEURS = {"Critique": "#B71C1C", "Élevé": "#E65100", "Moyen": "#B7791F", "Faible": "#2E7D32"}
COULEURS_VERDICT = {"Corrections nécessaires": "#B71C1C", "Améliorations recommandées": "#B7791F",
                    "Prêt à être intégré": "#2E7D32"}

st.markdown("""
<style>
.block-container {max-width: 1150px; padding-top: 2rem;}
.etiquette {display:inline-block; padding:2px 10px; border-radius:12px; color:white;
            font-size:0.8rem; font-weight:600; margin-right:6px;}
.verdict {padding:10px 16px; border-radius:8px; color:white; font-weight:600; display:inline-block;}
.infos {color:#6B7280; font-size:0.9rem;}
textarea {font-family: 'Consolas', 'Courier New', monospace !important; font-size: 0.85rem !important;}
</style>
""", unsafe_allow_html=True)


def etiquette(texte, couleur):
    return f'<span class="etiquette" style="background:{couleur}">{texte}</span>'


# ------------------------------------------------------------------ état de la page
if "code" not in st.session_state:
    st.session_state.code = ""
    st.session_state.nom_importe = ""
if "rapport" not in st.session_state:
    dernieres = historique.lister(1)
    st.session_state.rapport = historique.charger(dernieres[0]["id"]) if dernieres else None


def fichier_importe():
    """Quand un fichier est importé : son contenu est placé dans la zone de code."""
    fichier = st.session_state.get("fichier")
    if fichier is not None:
        st.session_state.code = fichier.getvalue().decode("utf-8", errors="replace")
        st.session_state.nom_importe = fichier.name


# ------------------------------------------------------------------ historique (barre latérale)
with st.sidebar:
    st.subheader("Historique")
    if st.button("Nouvelle analyse", use_container_width=True):
        st.session_state.rapport = None
        st.session_state.code = ""
        st.session_state.nom_importe = ""
        st.rerun()
    analyses = historique.lister(30)
    if not analyses:
        st.caption("Aucune analyse pour le moment.")
    for a in analyses:
        if st.button(f"{a['nom_fichier']}  ·  {a['langage']}\n\n{a['date']}", key=f"h{a['id']}",
                     use_container_width=True):
            st.session_state.rapport = historique.charger(a["id"])
            st.rerun()

# ------------------------------------------------------------------ saisie
st.title("Revue de code")
st.caption("Collez votre code ou importez un fichier, puis lancez l'analyse. "
           "Les corrections sont proposées : votre code n'est jamais modifié.")

colonne_code, colonne_fichier = st.columns([3, 1])
with colonne_code:
    st.text_area("Code", key="code", height=320, label_visibility="collapsed",
                 placeholder="Collez votre code ici...")
with colonne_fichier:
    st.file_uploader("Importer un fichier", key="fichier", on_change=fichier_importe,
                     type=[e.lstrip(".") for l in LANGAGES.values() for e in l.extensions])
    code_actuel = st.session_state.code
    if code_actuel.strip():
        langage_vu = detecter_langage(code_actuel, st.session_state.nom_importe or None)
        st.caption(f"Langage détecté : {LANGAGES[langage_vu].nom if langage_vu else 'non reconnu'}")

with st.expander("Options (facultatif)"):
    o1, o2 = st.columns(2)
    nom_saisi = o1.text_input("Nom du fichier", value=st.session_state.nom_importe,
                              help="Facultatif. Utile si vos tests importent le code sous un nom précis.")
    choix_langage = o2.selectbox("Langage", ["Automatique"] + [l.nom for l in LANGAGES.values()])
    fichiers_tests = st.file_uploader("Fichiers de tests", accept_multiple_files=True,
                                      type=[e.lstrip(".") for l in LANGAGES.values() for e in l.extensions])
    executer_les_tests = st.checkbox("Exécuter les tests dans un environnement isolé", value=True)

lancer = st.button("Analyser", type="primary")

# ------------------------------------------------------------------ analyse
if lancer:
    if not st.session_state.code.strip():
        st.warning("Collez du code ou importez un fichier avant de lancer l'analyse.")
    else:
        langage = None if choix_langage == "Automatique" else \
            next(l.code for l in LANGAGES.values() if l.nom == choix_langage)
        tests = {f.name: f.getvalue().decode("utf-8", errors="replace") for f in (fichiers_tests or [])}
        with st.status("Chargement", expanded=True) as statut:
            vues = []

            def etape(message):
                if message not in vues:
                    vues.append(message)
                    statut.update(label=message)
                    st.write(message)

            try:
                rapport = analyser(st.session_state.code, nom_fichier=nom_saisi.strip() or None,
                                   langage=langage, tests=tests, executer_les_tests=executer_les_tests,
                                   etape=etape)
                historique.enregistrer(rapport)
                st.session_state.rapport = rapport
                statut.update(label="Analyse terminée", state="complete", expanded=False)
                st.rerun()   # met à jour l'historique de la barre latérale
            except ErreurAnalyse as erreur:
                statut.update(label="Analyse impossible", state="error")
                st.error(str(erreur))
            except Exception as erreur:   # erreur inattendue : message simple
                statut.update(label="Analyse impossible", state="error")
                st.error(f"Une erreur inattendue est survenue : {erreur}")

# ------------------------------------------------------------------ rapport unique
r = st.session_state.rapport
if r:
    st.divider()
    st.subheader(f"Rapport : {r['nom_fichier']}")
    st.markdown(f'<span class="infos">{r["langage"]} · {r["nb_lignes"]} lignes · {r["date"]}</span>',
                unsafe_allow_html=True)
    st.markdown(f'<div class="verdict" style="background:{COULEURS_VERDICT.get(r["verdict"], "#374151")}">'
                f'{r["verdict"]}</div>', unsafe_allow_html=True)
    st.write("")
    st.write(r["resume"])
    st.markdown(" ".join(etiquette(f"{g} : {n}", COULEURS[g]) for g, n in r["compteurs"].items() if n),
                unsafe_allow_html=True)

    st.markdown("#### Problèmes détectés")
    if not r["problemes"]:
        st.success("Aucun problème détecté.")
    for i, p in enumerate(r["problemes"], start=1):
        with st.expander(f"{i}. [{p['gravite']}]  {p['titre']}  —  ligne {p['ligne']}",
                         expanded=p["gravite"] == "Critique"):
            st.markdown(etiquette(p["gravite"], COULEURS.get(p["gravite"], "#374151")), unsafe_allow_html=True)
            if p.get("extrait"):
                st.caption("Code concerné")
                st.code(p["extrait"], language=r["code_langage"])
            st.write(p["explication"])
            if p.get("correction"):
                st.caption("Correction proposée (bouton en haut à droite pour copier)")
                st.code(p["correction"], language=r["code_langage"])
            elif p.get("conseil"):
                st.caption("Correction proposée")
                st.write(p["conseil"])

    if r.get("optimisations"):
        st.markdown("#### Optimisations proposées")
        for o in r["optimisations"]:
            st.write(f"- {o['description']}" + (f" (ligne {o['ligne']})" if o.get("ligne") else ""))
            if o.get("suggestion"):
                st.code(o["suggestion"], language=r["code_langage"])

    st.markdown("#### Tests")
    t = r["tests"]
    c1, c2, c3 = st.columns(3)
    c1.metric("Réussis", t["reussis"])
    c2.metric("Échoués", t["echoues"])
    c3.metric("Non exécutés", t["non_executes"])
    st.caption(t.get("message", ""))
    if t.get("avis"):
        st.write(t["avis"])
    if t.get("tests_suggeres"):
        st.caption("Tests suggérés")
        st.code(t["tests_suggeres"], language=r["code_langage"])
    if t.get("sortie"):
        with st.expander("Détail de l'exécution des tests"):
            st.code(t["sortie"], language="text")

    if not r.get("analyse_complete"):
        st.info("Les explications détaillées sont momentanément indisponibles : "
                "ce rapport repose sur l'analyse locale.")

    st.divider()
    e1, e2, _ = st.columns([1, 1, 3])
    base = os.path.splitext(r["nom_fichier"])[0]
    e1.download_button("Exporter en PDF", data=generer_pdf(r), file_name=f"revue_{base}.pdf",
                       mime="application/pdf", use_container_width=True)
    e2.download_button("Exporter en Markdown", data=en_markdown(r), file_name=f"revue_{base}.md",
                       mime="text/markdown", use_container_width=True)
