# fusion.py
# Regroupe, compare et harmonise les résultats des deux cerveaux pour produire
# UN SEUL rapport. Le développeur ne voit jamais quel cerveau a trouvé quel problème.

from datetime import datetime

from agent.categories import CATEGORIES, GRAVITES, RANG_GRAVITE, gravite_valide


def dedoublonner(constats_regles, constats_modele):
    """Les règles sont plus précises (ligne exacte) : si le modèle signale la même catégorie
    dans le même bloc qu'une règle, on garde seulement le constat de la règle."""
    gardes = list(constats_regles)
    for c in constats_modele:
        debut, fin = c["bloc"]
        doublon = any(r["categorie"] == c["categorie"] and debut <= r["ligne"] <= fin for r in constats_regles)
        if not doublon:
            gardes.append(c)
    return gardes


def numeroter(constats):
    for i, c in enumerate(constats, start=1):
        c["id"] = f"C{i}"
    return constats


def _texte(valeur):
    return str(valeur).strip() if valeur not in (None, "") else ""


def _explication(probleme, cause, risque, solution):
    """Texte continu reprenant les rubriques (utilisé par les exports PDF et Markdown)."""
    morceaux = [probleme, f"Pourquoi : {cause}" if cause else "", f"Risque : {risque}" if risque else "",
                f"Solution : {solution}" if solution else ""]
    return "\n\n".join(m for m in morceaux if m)


def appliquer_verifications(constats, reponses):
    """Applique les vérifications du cerveau n°2 : fausses alertes retirées, explications et
    corrections ajoutées, problèmes supplémentaires intégrés."""
    verifications, envoyes = {}, set()
    supplementaires, optimisations, avis_tests, resumes = [], [], [], []
    for rep in reponses:
        if not isinstance(rep, dict):
            continue
        envoyes.update(rep.get("_ids", []))
        for v in rep.get("verifications") or []:
            if isinstance(v, dict) and v.get("id"):
                verifications[str(v["id"])] = v
        supplementaires += [p for p in rep.get("problemes_supplementaires") or [] if isinstance(p, dict)]
        optimisations += [o for o in rep.get("optimisations") or [] if isinstance(o, dict)]
        if isinstance(rep.get("tests"), dict):
            avis_tests.append(rep["tests"])
        if rep.get("resume"):
            resumes.append(_texte(rep["resume"]))

    problemes = []
    for c in constats:
        v = verifications.get(c["id"])
        if v is not None and v.get("confirme") is False:
            continue                                   # fausse alerte confirmée : retirée
        if c["source"] == "modele" and v is None and c["id"] in envoyes:
            continue                                   # constat du modèle ignoré par la vérification : retiré
        p = {k: c[k] for k in ("ligne", "categorie", "gravite", "titre", "explication", "extrait")}
        p.update({"probleme": c["explication"], "cause": "", "risque": "", "partie": "",
                  "solution": c["correction"], "conseil": c["correction"], "correction": ""})
        if v:
            p["gravite"] = gravite_valide(v.get("gravite"), c["gravite"])
            p["probleme"] = _texte(v.get("probleme")) or p["probleme"]
            p["cause"], p["risque"] = _texte(v.get("cause")), _texte(v.get("risque"))
            p["partie"], p["solution"] = _texte(v.get("partie")), _texte(v.get("solution"))
            p["correction"] = _texte(v.get("correction"))
            p["explication"] = _explication(p["probleme"], p["cause"], p["risque"], p["solution"])
        problemes.append(p)

    deja = {(p["ligne"], p["categorie"]) for p in problemes}
    for s in supplementaires[:6]:
        categorie = s.get("categorie") if s.get("categorie") in CATEGORIES else "autre"
        try:
            ligne = int(s.get("ligne") or 1)
        except (TypeError, ValueError):
            ligne = 1
        if (ligne, categorie) in deja:
            continue
        deja.add((ligne, categorie))
        probleme = _texte(s.get("probleme")) or CATEGORIES[categorie]["explication"]
        cause, risque = _texte(s.get("cause")), _texte(s.get("risque"))
        solution = _texte(s.get("solution")) or CATEGORIES[categorie]["correction"]
        problemes.append({
            "ligne": ligne, "categorie": categorie,
            "gravite": gravite_valide(s.get("gravite"), CATEGORIES[categorie]["gravite"]),
            "titre": _texte(s.get("titre")) or CATEGORIES[categorie]["libelle"],
            "probleme": probleme, "cause": cause, "risque": risque, "partie": "",
            "solution": solution, "explication": _explication(probleme, cause, risque, solution),
            "extrait": "", "conseil": solution, "correction": _texte(s.get("correction")),
        })

    problemes.sort(key=lambda p: (RANG_GRAVITE.get(p["gravite"], 9), p["ligne"]))
    optimisations = [{"ligne": o.get("ligne"), "description": _texte(o.get("description")),
                      "suggestion": _texte(o.get("suggestion"))} for o in optimisations[:5] if o.get("description")]
    return problemes, optimisations, avis_tests, resumes


def verdict(problemes, tests):
    gravites = {p["gravite"] for p in problemes}
    if "Critique" in gravites or "Élevé" in gravites or tests.get("statut") == "échoué":
        return "Corrections nécessaires"
    if "Moyen" in gravites:
        return "Améliorations recommandées"
    return "Prêt à être intégré"


def resume_general(problemes, tests, resumes_llm):
    compteurs = {g: sum(1 for p in problemes if p["gravite"] == g) for g in GRAVITES}
    if problemes:
        phrase = "Des points à corriger ont été relevés dans le code."
    else:
        phrase = "Aucun problème de sécurité ou de qualité détecté."
    if tests.get("statut") == "réussi":
        phrase += f" Tests : {tests['reussis']} réussi(s)."
    elif tests.get("statut") == "échoué":
        phrase += f" Tests : {tests['echoues']} échoué(s) sur {tests['reussis'] + tests['echoues']}."
    if resumes_llm:
        phrase += " " + resumes_llm[0]
    return phrase, compteurs


def construire_rapport(nom_fichier, langage, nb_lignes, constats, reponses, tests, analyse_complete):
    problemes, optimisations, avis_tests, resumes = appliquer_verifications(constats, reponses)
    tests = dict(tests)
    resume, compteurs = resume_general(problemes, tests, resumes)
    return {
        "date": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "nom_fichier": nom_fichier,
        "langage": langage.nom,
        "code_langage": langage.code,
        "nb_lignes": nb_lignes,
        "problemes": problemes,
        "optimisations": optimisations,
        "tests": tests,
        "resume": resume,
        "compteurs": compteurs,
        "verdict": verdict(problemes, tests),
        "analyse_complete": analyse_complete,
    }
