# detecteur.py
# "Cerveau n°1" de l'agent : notre propre modèle, entraîné avec un dataset.
# Il donne, pour chaque fichier Python modifié, la probabilité que le code soit vulnérable.
 
import os
 
import joblib
CHEMIN_MODELE = os.path.join(os.path.dirname(__file__), "..", "modele", "detecteur_failles.joblib")
SEUIL = 0.5  # au-dessus de 50 %, on considère le code comme vulnérable
 
 
def _lignes_ajoutees(patch):
    """Garde seulement les lignes ajoutées (celles qui commencent par +)."""
    return "\n".join(
        ligne[1:] for ligne in patch.splitlines()
        if ligne.startswith("+") and not ligne.startswith("+++")
    )
 
 
def analyser_fichiers(fichiers):
    """Retourne la liste des résultats du modèle, fichier par fichier."""
    if not os.path.exists(CHEMIN_MODELE):
        return None  # le modèle n'a pas encore été entraîné
 
    modele = joblib.load(CHEMIN_MODELE)
    resultats = []
    for fichier in fichiers:
        if not fichier["filename"].endswith(".py") or "patch" not in fichier:
            continue
        code = _lignes_ajoutees(fichier["patch"])
        if not code.strip():
            continue
        probabilite = float(modele.predict_proba([code])[0][1])
        resultats.append({
            "fichier": fichier["filename"],
            "probabilite": probabilite,
            "vulnerable": probabilite >= SEUIL,
        })
    return resultats
 
 
def resumer(resultats):
    """Transforme les résultats en texte lisible (Markdown)."""
    if resultats is None:
        return "Modèle de détection non disponible (fichier du modèle introuvable)."
    if not resultats:
        return "Aucun fichier Python à analyser."
    lignes = []
    for r in resultats:
        etat = "⚠️ potentiellement vulnérable" if r["vulnerable"] else "✅ aucune faille détectée"
        lignes.append(f"- `{r['fichier']}` : {etat} (probabilité de faille : {r['probabilite']:.0%})")
    return "\n".join(lignes)


def analyser_texte(code):
    """Pour l'interface Streamlit : probabilité de faille pour un code complet.
    Retourne None si le modèle n'a pas encore été entraîné."""
    if not os.path.exists(CHEMIN_MODELE):
        return None
    modele = joblib.load(CHEMIN_MODELE)
    return float(modele.predict_proba([code])[0][1])
    