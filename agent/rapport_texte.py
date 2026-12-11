# rapport_texte.py
# Mise en forme du rapport unique en Markdown : utilisé pour le commentaire GitHub
# et pour l'export .md. (L'export PDF est dans rapport_pdf.py.)
# Le rapport ne contient aucune rubrique de tests.

import re

from agent.fusion import (
    bilan_final, categorie_libelle, position_probleme, preparer_rapport_affichage,
)


def _bloc_code(code):
    if not code:
        return ""
    occurrences = re.findall(r"`+", code)
    fence = "`" * max(3, max((len(run) for run in occurrences), default=0) + 1)
    return f"\n{fence}\n{code}\n{fence}\n"


def en_markdown(rapport, titre_niveau="##"):
    r = preparer_rapport_affichage(rapport, rapport.get("code_source"))
    l = [f"{titre_niveau} Revue de code : {r['nom_fichier']}",
         f"**Lignes :** {r['nb_lignes']} · **Date :** {r['date']}",
         f"**Verdict : {r['verdict']}**", "", r["resume"], ""]
    if r.get("points_positifs"):
        l += ["### Points positifs observés", *[f"- {point}" for point in r["points_positifs"]], ""]
    if r.get("structure"):
        l += ["### Repères structurels du source", r["structure"], ""]
    for note in r.get("notes_validation", []):
        l += [f"### Validation à compléter\n\n{note['message']}"]
        if note.get("correction"):
            l.append("\n*Exemple de commande :*" + _bloc_code(note["correction"]))
        if note.get("correction_note"):
            l.append(f"\n{note['correction_note']}")
        l.append("")

    l.append(f"{titre_niveau}# Problèmes détectés")
    if not r["problemes"]:
        l.append("Aucun constat confirmé n'a été relevé par les contrôles exécutés.")
    for i, p in enumerate(r["problemes"], start=1):
        l.append(
            f"**{i}. [{p['gravite']}] {p['titre']}**  \n"
            f"**Catégorie :** {categorie_libelle(p['categorie'])} · "
            f"**Fichier :** {r['nom_fichier']} · "
            f"**Localisation :** {position_probleme(p)}"
        )
        if p.get("extrait"):
            l.append("\n*Preuve dans le code analysé :*" + _bloc_code(p["extrait"]))
        l.append(f"\n{p['explication']}")
        if p.get("cause"):
            l.append(f"\n**Cause technique :** {p['cause']}")
        if p.get("risque"):
            l.append(f"\n**Risque potentiel :** {p['risque']}")
        if p.get("correction"):
            l.append("\n### Code corrigé proposé")
            explication_correction = p.get("solution") or p.get("conseil")
            if explication_correction:
                l.append(explication_correction)
            l.append(_bloc_code(p["correction"]))
        elif p.get("solution") or p.get("conseil"):
            l.append(f"\n**Correction recommandée :** {p.get('solution') or p['conseil']}")
        if p.get("correction_note"):
            l.append(f"\n{p['correction_note']}")
        l.append("")

    if r.get("optimisations"):
        l.append(f"{titre_niveau}# Optimisations proposées")
        for o in r["optimisations"]:
            ligne = f" (ligne {o['ligne']})" if o.get("ligne") else ""
            l.append(
                f"- {o['description']}{ligne}" +
                _bloc_code(o.get("suggestion")))
        l.append("")

    l += ["### Bilan final", bilan_final(r), ""]
    l.append("\n_L'agent propose des corrections : il ne modifie jamais le code._")
    return "\n".join(l)
