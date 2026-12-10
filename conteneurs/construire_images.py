# construire_images.py
# Construit les environnements isolés (images Docker), un par langage.
# Lancement (depuis la racine du projet) :  python conteneurs/construire_images.py
# Option : construire un seul langage, ex. :  python conteneurs/construire_images.py python

import os
import subprocess
import sys

DOSSIER = os.path.dirname(os.path.abspath(__file__))
IMAGES = {
    "python": "agent-revue/python",
    "javascript": "agent-revue/javascript",
    "java": "agent-revue/java",
    "php": "agent-revue/php",
    "c-cpp": "agent-revue/c-cpp",
}


def main():
    choix = sys.argv[1:] or list(IMAGES)
    bilan = {}
    for dossier in choix:
        image = IMAGES[dossier]
        print(f"\n=== Construction de {image} ===")
        resultat = subprocess.run(["docker", "build", "-t", image, os.path.join(DOSSIER, dossier)])
        bilan[image] = "OK" if resultat.returncode == 0 else "ÉCHEC"
    print("\nBilan :")
    for image, etat in bilan.items():
        print(f"  {image:28s} {etat}")


if __name__ == "__main__":
    main()
