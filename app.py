# app.py
# Interface web (Streamlit) de l'agent de revue de code.
# Le développeur colle ou dépose son code, et l'agent applique le même mécanisme
# que sur GitHub : cerveau n°1 (notre modèle) + cerveau n°2 (Gemini).
# Gemini ne modifie jamais le code : il PROPOSE des corrections et explique.
#
# Lancement :  streamlit run app.py

import os
import subprocess
import sys
import tempfile

import streamlit as st

from agent.detecteur import SEUIL, analyser_texte
from agent.llm_reviewer import analyser_code

# ------------------------------------------------------------------
# 1. Configuration de la page
# ------------------------------------------------------------------
st.set_page_config(page_title="Agent de revue de code", page_icon="🤖", layout="wide")

# La clé Gemini est lue dans .streamlit/secrets.toml (jamais écrite dans le code)
if "GEMINI_API_KEY" not in os.environ:
    try:
        os.environ["GEMINI_API_KEY"] = st.secrets["GEMINI_API_KEY"]
    except Exception:
        pass


# ------------------------------------------------------------------
# 2. Fonctions utiles
# ------------------------------------------------------------------
def lancer_tests(nom_code, code, nom_test, code_test):
    """Copie le code et ses tests dans un dossier temporaire, puis lance pytest."""
    if not nom_test.startswith("test_"):
        nom_test = "test_" + nom_test
    with tempfile.TemporaryDirectory() as dossier:
        with open(os.path.join(dossier, nom_code), "w", encoding="utf-8") as f:
            f.write(code)
        with open(os.path.join(dossier, nom_test), "w", encoding="utf-8") as f:
            f.write(code_test)
        try:
            resultat = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
                cwd=dossier, capture_output=True, text=True, timeout=60,
            )
            return (resultat.stdout + resultat.stderr)[-5000:]
        except subprocess.TimeoutExpired:
            return "Les tests ont dépassé le temps limite (60 secondes)."


def preparer_message(nom_code, code, nom_test, code_test):
    """Met en forme le code (et les tests) pour Gemini."""
    texte = f"### Fichier : {nom_code}\n```python\n{code}\n```"
    if code_test:
        texte += f"\n\n### Fichier de tests : {nom_test}\n```python\n{code_test}\n```"
    return texte[:30000]


def verdict_en_texte(nom_code, probabilite):
    """Écrit le verdict du modèle sous la même forme que sur GitHub."""
    if probabilite is None:
        return "Modèle de détection non disponible (fichier du modèle introuvable)."
    etat = "⚠️ potentiellement vulnérable" if probabilite >= SEUIL else "✅ aucune faille détectée"
    return f"- `{nom_code}` : {etat} (probabilité de faille : {probabilite:.0%})"


# ------------------------------------------------------------------
# 3. En-tête de la page
# ------------------------------------------------------------------
st.title("🤖 Agent de revue de code")
st.write(
    "Collez ou déposez votre code Python. L'agent détecte les failles de sécurité, "
    "propose des optimisations et commente les tests. **Il ne modifie jamais votre code** : "
    "il propose des corrections que vous restez libre d'appliquer."
)
st.caption("Groupe 9 — Cerveau n°1 : modèle entraîné (Scikit-learn) · Cerveau n°2 : Gemini (API)")

# ------------------------------------------------------------------
# 4. Saisie du code
# ------------------------------------------------------------------
st.header("1. Votre code")
onglet_coller, onglet_fichier = st.tabs(["✍️ Coller le code", "📁 Déposer un fichier"])

with onglet_coller:
    nom_colle = st.text_input("Nom du fichier", value="mon_code.py")
    code_colle = st.text_area("Code Python", height=300, placeholder="Collez votre code ici...")

with onglet_fichier:
    fichier = st.file_uploader("Fichier Python (.py)", type=["py"])

# Le fichier déposé est prioritaire sur le code collé
if fichier is not None:
    nom_code = fichier.name
    code = fichier.getvalue().decode("utf-8", errors="ignore")
else:
    nom_code = nom_colle.strip() or "mon_code.py"
    if not nom_code.endswith(".py"):
        nom_code += ".py"
    code = code_colle

st.header("2. Vos tests (facultatif)")
fichier_test = st.file_uploader("Fichier de tests (ex. : test_calculs.py)", type=["py"], key="tests")
executer = st.checkbox(
    "Exécuter les tests avec pytest",
    value=False,
    help="Le code et les tests seront exécutés sur cet ordinateur : à utiliser uniquement avec du code de confiance.",
)

nom_test, code_test = "", ""
if fichier_test is not None:
    nom_test = fichier_test.name
    code_test = fichier_test.getvalue().decode("utf-8", errors="ignore")

# ------------------------------------------------------------------
# 5. Analyse
# ------------------------------------------------------------------
st.header("3. Analyse")
if st.button("🔍 Analyser le code", type="primary"):
    if not code.strip():
        st.warning("Veuillez coller du code ou déposer un fichier avant de lancer l'analyse.")
        st.stop()
    if "GEMINI_API_KEY" not in os.environ:
        st.error("Clé Gemini introuvable : créez le fichier .streamlit/secrets.toml (voir le guide).")
        st.stop()

    # --- Tests ---
    if code_test and executer:
        with st.spinner("Exécution des tests..."):
            resultats_tests = lancer_tests(nom_code, code, nom_test, code_test)
    elif code_test:
        resultats_tests = "Tests fournis mais non exécutés : analyse le contenu des tests uniquement."
    else:
        resultats_tests = "Aucun test fourni par le développeur."

    # --- Cerveau n°1 : notre modèle ---
    probabilite = analyser_texte(code)
    verdict = verdict_en_texte(nom_code, probabilite)

    # --- Cerveau n°2 : Gemini ---
    with st.spinner("Gemini analyse le code (environ 30 secondes)..."):
        try:
            revue = analyser_code(
                preparer_message(nom_code, code, nom_test, code_test),
                resultats_tests,
                verdict,
                source="soumis via l'interface web",
            )
        except Exception as erreur:
            st.error(f"Erreur lors de l'appel à Gemini : {erreur}")
            st.stop()

    # ------------------------------------------------------------------
    # 6. Affichage des résultats
    # ------------------------------------------------------------------
    st.subheader("🧠 Cerveau n°1 : notre modèle de détection")
    if probabilite is None:
        st.info("Modèle de détection non disponible : entraînez-le d'abord (dossier modele/).")
    else:
        colonne1, colonne2 = st.columns([1, 3])
        colonne1.metric("Probabilité de faille", f"{probabilite:.0%}")
        with colonne2:
            st.progress(probabilite)
            if probabilite >= SEUIL:
                st.error("⚠️ Le modèle considère ce code comme potentiellement vulnérable.")
            else:
                st.success("✅ Le modèle ne détecte pas de faille.")

    if code_test and executer:
        with st.expander("🧪 Résultats bruts des tests (pytest)"):
            st.code(resultats_tests, language="text")

    st.subheader("💬 Cerveau n°2 : analyse détaillée de Gemini")
    st.markdown(revue)

    rapport = (
        f"# Revue automatique de {nom_code}\n\n"
        f"## Détection par notre modèle\n{verdict}\n\n"
        f"## Analyse détaillée (Gemini)\n\n{revue}\n"
    )
    st.download_button(
        "📥 Télécharger le rapport (.md)",
        data=rapport,
        file_name=f"revue_{nom_code.replace('.py', '')}.md",
        mime="text/markdown",
    )
