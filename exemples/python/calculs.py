import os
import hashlib

MOT_DE_PASSE = "admin123"


def calculer_somme(liste):
    total = 0
    for i in range(len(liste)):
        total = total + liste[i]
    return total


def executer(commande):
    os.system(commande)


def evaluer(expression):
    return eval(expression)


def hacher(texte):
    return hashlib.md5(texte.encode()).hexdigest()
