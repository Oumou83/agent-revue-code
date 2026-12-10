# rapport_texte.py
# Mise en forme du rapport unique en Markdown : utilisé pour le commentaire GitHub
# et pour l'export .md. (L'export PDF est dans rapport_pdf.py.)


def _bloc_code(code, langage=""):
    code = (code or "").strip()
    if not code:
        return ""
    code = code.replace("```", "'''")
    return f"\n```{langage}\n{code}\n```\n"


def en_markdown(rapport, titre_niveau="##"):
    r = rapport
    l = [f"{titre_niveau} Revue de code : {r['nom_fichier']}",
         f"**Langage :** {r['langage']} · **Lignes :** {r['nb_lignes']} · **Date :** {r['date']}",
         f"**Verdict : {r['verdict']}**", "", r["resume"], ""]

    l.append(f"{titre_niveau}# Problèmes détectés")
    if not r["problemes"]:
        l.append("Aucun problème détecté.")
    for i, p in enumerate(r["problemes"], start=1):
        l.append(f"**{i}. [{p['gravite']}] {p['titre']}** — ligne {p['ligne']}")
        if p.get("extrait"):
            l.append(f"`{p['extrait'][:150]}`")
        l.append(f"\n{p['explication']}")
        if p.get("correction"):
            l.append("\n*Correction proposée :*" + _bloc_code(p["correction"], r.get("code_langage", "")))
        elif p.get("conseil"):
            l.append(f"\n*Correction proposée :* {p['conseil']}")
        l.append("")

    if r.get("optimisations"):
        l.append(f"{titre_niveau}# Optimisations proposées")
        for o in r["optimisations"]:
            ligne = f" (ligne {o['ligne']})" if o.get("ligne") else ""
            l.append(f"- {o['description']}{ligne}" + _bloc_code(o.get("suggestion"), r.get("code_langage", "")))
        l.append("")

    t = r["tests"]
    l.append(f"{titre_niveau}# Tests")
    if t["statut"] == "non exécuté":
        l.append(f"Non exécutés : {t['message']}")
    else:
        l.append(f"Statut : **{t['statut']}** — réussis : {t['reussis']}, échoués : {t['echoues']}, "
                 f"non exécutés : {t['non_executes']}")
    if t.get("avis"):
        l.append(f"\n{t['avis']}")
    if t.get("tests_suggeres"):
        l.append("\n*Tests suggérés :*" + _bloc_code(t["tests_suggeres"], r.get("code_langage", "")))

    if not r.get("analyse_complete"):
        l.append("\n_Rapport produit avec l'analyse locale uniquement (explications détaillées momentanément indisponibles)._")
    l.append("\n_L'agent propose des corrections : il ne modifie jamais le code._")
    return "\n".join(l)
