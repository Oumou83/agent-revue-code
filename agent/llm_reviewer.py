# llm_reviewer.py
# Cerveau n°2 : LLM pré-entraîné utilisé via son API (Gemini).
# Il reçoit les constats du cerveau n°1 et répond en JSON (structure fixe).
# Si l'API est indisponible, la fonction renvoie None et l'agent continue sans lui.

import json
import os
import re
import time

from agent.prompts import CONSIGNE

# Mettez ici le nom du modèle qui fonctionne déjà avec votre clé (voir guide)
MODELE = "gemini-3.5-flash"
TENTATIVES = 3


def llm_disponible():
    return bool(os.environ.get("GEMINI_API_KEY"))


def _lire_json(texte):
    """Extrait l'objet JSON de la réponse (même si elle est entourée de ```json ... ```)."""
    texte = (texte or "").strip()
    texte = re.sub(r"^```(?:json)?\s*|\s*```$", "", texte)
    debut, fin = texte.find("{"), texte.rfind("}")
    if debut == -1 or fin == -1:
        raise ValueError("Réponse sans JSON")
    return json.loads(texte[debut:fin + 1])


def construire_message(nom_langage, nom_fichier, bloc, constats, resultats_tests=None):
    liste = [{"id": c["id"], "ligne": c["ligne"], "categorie": c["categorie"],
              "gravite": c["gravite"], "titre": c["titre"]} for c in constats]
    message = (
        f"Langage : {nom_langage}\nFichier : {nom_fichier}\n"
        f"Lignes {bloc.debut} à {bloc.fin} :\n```\n{bloc.avec_numeros()}\n```\n\n"
        f"Constats du premier système :\n{json.dumps(liste, ensure_ascii=False, indent=1) if liste else 'aucun'}\n"
    )
    if resultats_tests:
        message += f"\nRésultats des tests :\n{resultats_tests[:3000]}\n"
    return message


def analyser_bloc(nom_langage, nom_fichier, bloc, constats, resultats_tests=None):
    """Interroge le LLM pour un bloc. Retourne un dictionnaire, ou None en cas d'échec."""
    if not llm_disponible():
        return None
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    message = construire_message(nom_langage, nom_fichier, bloc, constats, resultats_tests)
    for tentative in range(1, TENTATIVES + 1):
        try:
            reponse = client.models.generate_content(
                model=MODELE,
                contents=message,
                config=types.GenerateContentConfig(
                    system_instruction=CONSIGNE,
                    response_mime_type="application/json",
                    temperature=0.2,
                ),
            )
            return _lire_json(reponse.text)
        except Exception as erreur:   # quota dépassé, réseau, JSON invalide...
            print(f"[LLM] tentative {tentative} échouée : {erreur}")
            if tentative < TENTATIVES:
                time.sleep(4 * tentative)
    return None
