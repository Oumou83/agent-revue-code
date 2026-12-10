# github_client.py
# Ce fichier est le "corps" de l'agent du côté GitHub :
# il récupère le code de la pull request et publie le commentaire.

import os
import requests
import re

API_GITHUB = "https://api.github.com"


def _entetes():
    """Prépare les informations d'identification envoyées à GitHub."""
    jeton = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not jeton:
        raise ValueError("Jeton GitHub manquant. Configurez GITHUB_TOKEN ou GH_TOKEN.")
    return {
        "Authorization": f"Bearer {jeton}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "agent-revue-code",
    }


def analyser_reference_pr(reference):
    """Accepte owner/repo#123 ou une URL GitHub complète."""
    texte = (reference or "").strip()
    correspondance = re.search(r"github\.com/([^/\s]+)/([^/\s#]+)/(?:pull|pulls)/(\d+)", texte)
    if correspondance:
        depot = f"{correspondance.group(1)}/{correspondance.group(2)}"
        return depot, int(correspondance.group(3))
    correspondance = re.match(r"^([^/\s]+)/([^#\s]+)#(\d+)$", texte)
    if correspondance:
        return f"{correspondance.group(1)}/{correspondance.group(2)}", int(correspondance.group(3))
    correspondance = re.match(r"^([^/\s]+)/([^#\s]+)\s+(\d+)$", texte)
    if correspondance:
        return f"{correspondance.group(1)}/{correspondance.group(2)}", int(correspondance.group(3))
    raise ValueError("Renseignez owner/repo#numero ou le lien complet de la Pull Request.")


def recuperer_pull_request(depot, numero_pr):
    reponse = requests.get(f"{API_GITHUB}/repos/{depot}/pulls/{numero_pr}",
                           headers=_entetes(), timeout=20)
    reponse.raise_for_status()
    return reponse.json()


def recuperer_fichiers_modifies(depot, numero_pr):
    """Retourne toutes les pages de fichiers modifiés, avec leurs différences."""
    url = f"{API_GITHUB}/repos/{depot}/pulls/{numero_pr}/files"
    fichiers = []
    page = 1
    while True:
        reponse = requests.get(
            url, headers=_entetes(), params={"per_page": 100, "page": page}, timeout=20)
        reponse.raise_for_status()
        resultat = reponse.json()
        if not isinstance(resultat, list):
            raise ValueError("GitHub a renvoyé une liste de fichiers invalide.")
        fichiers.extend(resultat)
        if len(resultat) < 100:
            return fichiers
        page += 1


def recuperer_contenu_fichier(raw_url):
    reponse = requests.get(raw_url, headers=_entetes(), timeout=20)
    reponse.raise_for_status()
    return reponse.text


def publier_commentaire(depot, numero_pr, texte):
    """Publie un commentaire sur la pull request."""
    url = f"{API_GITHUB}/repos/{depot}/issues/{numero_pr}/comments"
    reponse = requests.post(url, headers=_entetes(), json={"body": texte}, timeout=20)
    reponse.raise_for_status()
