# main.py
# Point de départ de l'agent : il relie toutes les parties.
# Étapes : lire la PR -> cerveau n°1 (notre modèle) -> cerveau n°2 (Gemini) -> publier le commentaire.
 
import os
 
from agent.github_client import recuperer_fichiers_modifies, publier_commentaire
from agent.detecteur import analyser_fichiers, resumer
from agent.llm_reviewer import analyser_code
 
TAILLE_MAX = 30000  # limite de caractères envoyés à Gemini (évite les PR trop grosses)
def preparer_code(fichiers):
    """Rassemble les modifications de tous les fichiers en un seul texte."""
    morceaux = []
    for fichier in fichiers:
        if "patch" in fichier:  # "patch" = les lignes modifiées du fichier
            morceaux.append(
                f"### Fichier : {fichier['filename']}\n```diff\n{fichier['patch']}\n```"
            )
    return "\n\n".join(morceaux)[:TAILLE_MAX]
 
 
def lire_resultats_tests():
    """Lit le fichier produit par pytest dans GitHub Actions."""
    if os.path.exists("resultats_tests.txt"):
        with open("resultats_tests.txt", encoding="utf-8", errors="ignore") as f:
            return f.read()[-5000:]  # on garde la fin, là où se trouve le résumé
    return "Aucun résultat de test disponible."
 
 
def main():
    depot = os.environ["GITHUB_REPOSITORY"]  # ex. : oumou-coulibaly/agent-revue-code
    numero_pr = os.environ["PR_NUMBER"]
 
    print(f"Analyse de la pull request n°{numero_pr} du dépôt {depot}...")
    fichiers = recuperer_fichiers_modifies(depot, numero_pr)
    code = preparer_code(fichiers)
 
    if not code:
        publier_commentaire(depot, numero_pr, "🤖 Aucun code à analyser dans cette pull request.")
        return
 
    # Cerveau n°1 : notre modèle entraîné détecte les fichiers à risque
    verdict_modele = resumer(analyser_fichiers(fichiers))
 
    # Cerveau n°2 : Gemini explique, corrige, optimise et commente les tests
    revue = analyser_code(code, lire_resultats_tests(), verdict_modele)
 
    commentaire = (
        "## 🤖 Revue automatique de l'agent\n\n"
        "### 🧠 Détection par notre modèle \n"
        f"{verdict_modele}\n\n"
        "### 💬 Analyse détaillée (Gemini)\n\n"
        f"{revue}"
    )
    publier_commentaire(depot, numero_pr, commentaire)
    print("Commentaire publié avec succès.")
 
 
if __name__ == "__main__":
    main()
