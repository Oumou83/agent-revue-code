# github_client.py
# Ce fichier est le "corps" de l'agent du côté GitHub :
# il récupère le code de la pull request et publie le commentaire.
 
import os
import requests
 
API_GITHUB = "https://api.github.com"
 
 
def _entetes():
    """Prépare les informations d'identification envoyées à GitHub."""
    return {
        "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
        "Accept": "application/vnd.github+json",
    }
 
 
def recuperer_fichiers_modifies(depot, numero_pr):
    """Retourne la liste des fichiers modifiés dans la pull request."""
    url = f"{API_GITHUB}/repos/{depot}/pulls/{numero_pr}/files"
    reponse = requests.get(url, headers=_entetes(), params={"per_page": 100})
    reponse.raise_for_status()  # arrête le programme si GitHub renvoie une erreur
    return reponse.json()
 
 
def publier_commentaire(depot, numero_pr, texte):
    """Publie un commentaire sur la pull request."""
    url = f"{API_GITHUB}/repos/{depot}/issues/{numero_pr}/comments"
    reponse = requests.post(url, headers=_entetes(), json={"body": texte})
    reponse.raise_for_status()
