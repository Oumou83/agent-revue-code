# llm_reviewer.py
# "Cerveau n°2" de l'agent : Gemini, un LLM pré-entraîné utilisé via son API.
# Il reçoit la consigne + le code + le verdict de notre modèle, et rédige la revue.
 
import os
from google import genai
from google.genai import types
 
from agent.prompts import CONSIGNE
 
# Nom du modèle Gemini utilisé.
# Si une erreur dit que le modèle n'existe pas, remplacez ce nom
# par un modèle affiché dans Google AI Studio.
MODELE = "gemini-3.5-flash"
 
 
def analyser_code(code_modifie, resultats_tests, verdict_modele, source="la pull request"):    
    """Envoie le code à Gemini et retourne sa revue (texte)."""
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
 
    message = (
        f"Voici le code à analyser ({source}) :\n\n"
        f"{code_modifie}\n\n"
        "Voici les résultats des tests automatiques :\n\n"
        f"{resultats_tests}\n\n"
        "Voici le verdict de notre modèle de détection :\n\n"
        f"{verdict_modele}"
    )
 
    reponse = client.models.generate_content(
        model=MODELE,
        contents=message,
        config=types.GenerateContentConfig(system_instruction=CONSIGNE),
    )
    return reponse.text
