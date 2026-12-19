# github_client.py
# Ce module lit les informations des pull requests GitHub sans modifier le dépôt.

import os
import re
from urllib.parse import urlsplit

import requests

API_GITHUB = "https://api.github.com"
HOTES_GITHUB_FICHIERS = {"raw.githubusercontent.com"}
TAILLE_MAX_FICHIER = 2 * 1024 * 1024
TAILLE_PAGE_PR = 100
MAX_FICHIERS_PR = 100


def _entetes():
    """Construit des en-têtes de lecture; l'authentification est facultative pour les dépôts publics."""
    jeton = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    entetes = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "agent-revue-code",
    }
    if jeton:
        entetes["Authorization"] = f"Bearer {jeton}"
    return entetes


def analyser_reference_pr(reference):
    """Accepte owner/repo#123 ou une URL GitHub complète."""
    texte = (reference or "").strip()
    if "://" in texte:
        url = urlsplit(texte)
        if url.scheme != "https" or (url.hostname or "").lower() != "github.com":
            raise ValueError("L'URL doit appartenir à https://github.com.")
        correspondance = re.fullmatch(
            r"/([^/\s]+)/([^/\s#]+)/(?:pull|pulls)/([1-9]\d*)/?", url.path)
        if correspondance:
            depot = f"{correspondance.group(1)}/{correspondance.group(2)}"
            return depot, int(correspondance.group(3))
        raise ValueError(
            "Renseignez owner/repo#numero ou le lien complet d'une Pull Request GitHub.")

    correspondance = re.fullmatch(r"([^/\s]+)/([^#\s]+)#([1-9]\d*)", texte)
    if correspondance:
        return f"{correspondance.group(1)}/{correspondance.group(2)}", int(correspondance.group(3))
    correspondance = re.fullmatch(r"([^/\s]+)/([^#\s]+)\s+([1-9]\d*)", texte)
    if correspondance:
        return f"{correspondance.group(1)}/{correspondance.group(2)}", int(correspondance.group(3))
    raise ValueError("Renseignez owner/repo#numero ou le lien complet de la Pull Request.")


def recuperer_pull_request(depot, numero_pr):
    reponse = requests.get(f"{API_GITHUB}/repos/{depot}/pulls/{numero_pr}",
                           headers=_entetes(), timeout=20)
    reponse.raise_for_status()
    return reponse.json()


def recuperer_fichiers_modifies(depot, numero_pr, limite=None):
    """Retourne les fichiers modifiés, sans dépasser une limite locale explicite."""
    url = f"{API_GITHUB}/repos/{depot}/pulls/{numero_pr}/files"
    limite = MAX_FICHIERS_PR if limite is None else max(1, int(limite))
    fichiers = []
    page = 1
    while True:
        reponse = requests.get(
            url, headers=_entetes(), params={"per_page": 100, "page": page}, timeout=20)
        reponse.raise_for_status()
        resultat = reponse.json()
        if not isinstance(resultat, list):
            raise ValueError("GitHub a renvoyé une liste de fichiers invalide.")
        if len(fichiers) + len(resultat) > limite:
            raise ValueError(
                f"La Pull Request dépasse la limite de {limite} fichiers par analyse locale.")
        fichiers.extend(resultat)
        if len(resultat) < TAILLE_PAGE_PR:
            return fichiers
        page += 1


def recuperer_contenu_fichier(raw_url):
    """Lit un fichier depuis un hôte GitHub officiel, avec une limite de taille."""
    url = urlsplit(raw_url or "")
    hote = (url.hostname or "").lower()
    if url.scheme != "https" or hote not in HOTES_GITHUB_FICHIERS:
        raise ValueError("Le contenu doit provenir d'une URL HTTPS officielle de GitHub.")

    reponse = requests.get(raw_url, headers=_entetes(), timeout=20, stream=True)
    try:
        reponse.raise_for_status()
        contenu = bytearray()
        for morceau in reponse.iter_content(chunk_size=64 * 1024):
            if len(contenu) + len(morceau) > TAILLE_MAX_FICHIER:
                raise ValueError(
                    f"Le fichier dépasse la limite de lecture de "
                    f"{TAILLE_MAX_FICHIER // (1024 * 1024)} Mio.")
            contenu.extend(morceau)
        return contenu.decode(reponse.encoding or "utf-8", errors="replace")
    finally:
        reponse.close()
