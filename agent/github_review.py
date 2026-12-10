"""Revue locale d'une Pull Request GitHub pour l'interface Streamlit."""

import requests

from agent import github_client
from agent.langages import LANGAGES, langage_depuis_nom
from agent.pipeline import ErreurAnalyse, analyser


def analyser_pull_request(reference, etape=lambda message: None):
    depot, numero = github_client.analyser_reference_pr(reference)
    etape("Récupération des informations de la Pull Request")
    pull_request = github_client.recuperer_pull_request(depot, numero)

    utilisateur = pull_request.get("user") or {}
    base = pull_request.get("base") or {}
    tete = pull_request.get("head") or {}
    resultat_pr = {
        "depot": depot,
        "numero": numero,
        "url": pull_request.get("html_url"),
        "titre": pull_request.get("title") or f"Pull Request #{numero}",
        "etat": pull_request.get("state", "unknown"),
        "auteur": utilisateur.get("login", "inconnu"),
        "branche_base": base.get("ref") or "inconnue",
        "branche_tete": tete.get("ref") or "inconnue",
        "description": pull_request.get("body") or "",
        "fichiers_modifies": pull_request.get("changed_files", 0),
        "fichiers": [],
    }

    nombre_fichiers = pull_request.get("changed_files")
    if isinstance(nombre_fichiers, int) and nombre_fichiers > github_client.MAX_FICHIERS_PR:
        resultat_pr["erreur"] = (
            f"Cette Pull Request modifie {nombre_fichiers} fichiers. "
            f"La limite d'analyse locale est de {github_client.MAX_FICHIERS_PR} fichiers; "
            "divisez-la en Pull Requests plus petites pour obtenir une revue complète.")
        return resultat_pr

    etape("Récupération des fichiers modifiés et de leurs différences")
    try:
        fichiers_api = github_client.recuperer_fichiers_modifies(depot, numero)
    except ValueError as erreur:
        resultat_pr["erreur"] = str(erreur)
        return resultat_pr

    fichiers_a_analyser = [
        fichier for fichier in fichiers_api
        if fichier.get("status") != "removed" and langage_depuis_nom(fichier.get("filename"))
    ]

    fichiers = []
    numero_analyse = 0
    for fichier in fichiers_api:
        nom = fichier.get("filename", "Fichier sans nom")
        code_langage = langage_depuis_nom(nom)
        resultat = {
            "nom": nom,
            "statut": fichier.get("status", "modifié"),
            "ajouts": fichier.get("additions", 0),
            "suppressions": fichier.get("deletions", 0),
            "changements": fichier.get("changes", 0),
            "diff": fichier.get("patch"),
            "langage": LANGAGES[code_langage].nom if code_langage else None,
            "rapport": None,
            "erreur": None,
        }

        if fichier.get("status") == "removed" or not code_langage:
            fichiers.append(resultat)
            continue

        numero_analyse += 1
        etape(f"Analyse du fichier {numero_analyse}/{len(fichiers_a_analyser)} : {nom}")
        raw_url = fichier.get("raw_url")
        if not raw_url:
            resultat["erreur"] = "Le contenu de ce fichier n'est pas disponible pour l'analyse."
        else:
            try:
                code = github_client.recuperer_contenu_fichier(raw_url)
                resultat["rapport"] = analyser(code, nom_fichier=nom, langage=code_langage)
            except ErreurAnalyse as erreur:
                resultat["erreur"] = str(erreur)
            except ValueError as erreur:
                resultat["erreur"] = str(erreur)
            except requests.HTTPError as erreur:
                status = erreur.response.status_code if erreur.response is not None else "inconnu"
                resultat["erreur"] = f"GitHub n'a pas permis de lire ce fichier (HTTP {status})."
            except requests.RequestException:
                resultat["erreur"] = "Le contenu de ce fichier n'a pas pu être récupéré depuis GitHub."
        fichiers.append(resultat)

    resultat_pr["fichiers_modifies"] = pull_request.get("changed_files", len(fichiers_api))
    resultat_pr["fichiers"] = fichiers
    return resultat_pr
