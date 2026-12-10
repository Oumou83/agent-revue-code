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
        p["conseil"] = c["correction"]
        p["correction"] = ""
        if v:
            p["gravite"] = gravite_valide(v.get("gravite"), c["gravite"])
            p["explication"] = _texte(v.get("explication")) or p["explication"]
            p["correction"] = _texte(v.get("correction"))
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
        problemes.append({
            "ligne": ligne, "categorie": categorie,
            "gravite": gravite_valide(s.get("gravite"), CATEGORIES[categorie]["gravite"]),
            "titre": _texte(s.get("titre")) or CATEGORIES[categorie]["libelle"],
            "explication": _texte(s.get("explication")) or CATEGORIES[categorie]["explication"],
            "extrait": "", "conseil": "", "correction": _texte(s.get("correction")),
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
        details = ", ".join(f"{n} {g.lower()}" for g, n in compteurs.items() if n)
        phrase = f"{len(problemes)} problème(s) détecté(s) : {details}."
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
    if avis_tests:
        tests["avis"] = _texte(avis_tests[0].get("avis"))
        tests["tests_suggeres"] = _texte(avis_tests[0].get("tests_suggeres"))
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
