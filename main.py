# main.py
# Mode GitHub : lancé par GitHub Actions à chaque pull request.
# Il analyse localement chaque fichier de code modifié avec le pipeline de l'interface
# et affiche le rapport dans les logs, sans publier ni modifier le dépôt.

import os

from agent.github_client import recuperer_fichiers_modifies
from agent.langages import langage_depuis_nom
from agent.pipeline import ErreurAnalyse, analyser
from agent.rapport_texte import en_markdown

def main():
    depot = os.environ["GITHUB_REPOSITORY"]
    numero_pr = os.environ["PR_NUMBER"]
    print(f"Analyse de la pull request n°{numero_pr} du dépôt {depot}...")

    fichiers = recuperer_fichiers_modifies(depot, numero_pr, limite=500)
    a_analyser = [f["filename"] for f in fichiers
                  if f.get("status") != "removed" and langage_depuis_nom(f["filename"])
                  and os.path.exists(f["filename"])]

    if not a_analyser:
        print("Aucun fichier de code à analyser.")
        return

    sections, verdicts = [], []
    for chemin in a_analyser:
        print(f"  - {chemin}")
        with open(chemin, encoding="utf-8", errors="replace") as f:
            code = f.read()
        langage = langage_depuis_nom(chemin)
        try:
            rapport = analyser(code, nom_fichier=os.path.basename(chemin), langage=langage)
            rapport["nom_fichier"] = chemin
            rapport["code_source"] = code
            verdicts.append(rapport["verdict"])
            sections.append(en_markdown(rapport, titre_niveau="###"))
        except ErreurAnalyse as erreur:
            sections.append(f"### {chemin}\n\nAnalyse impossible : {erreur}")

    global_verdict = ("Corrections nécessaires" if "Corrections nécessaires" in verdicts else
                      "Améliorations recommandées" if "Améliorations recommandées" in verdicts else
                      "Prêt à être intégré")
    rapport_pr = (f"## Revue locale de la pull request\n\n**Verdict global : {global_verdict}** "
                  f"({len(a_analyser)} fichier(s) analysé(s))\n\n" + "\n\n---\n\n".join(sections))
    print(rapport_pr)
    print("Analyse terminée ; aucun commentaire n'a été publié.")


if __name__ == "__main__":
    main()
