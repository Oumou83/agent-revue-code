# entrainer_modele.py
# Entraîne le "cerveau n°1" de l'agent : un modèle qui détecte si un code Python
# est vulnérable (1) ou sain (0).
# À lancer UNE SEULE FOIS sur votre PC, depuis la racine du projet :
#     python entrainement/entrainer_modele.py

import os
import re

import joblib
import pandas as pd
import sklearn
from datasets import load_dataset
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline

NOM_DATASET = "CyberNative/Code_Vulnerability_Security_DPO"
DOSSIER_MODELE = "modele"
FICHIER_MODELE = os.path.join(DOSSIER_MODELE, "detecteur_failles.joblib")
FICHIER_RESULTATS = os.path.join(DOSSIER_MODELE, "resultats_entrainement.txt")


def extraire_code(texte):
    """Garde uniquement le code (le texte entre ``` et ```), s'il y en a."""
    blocs = re.findall(r"```(?:\w+)?\n(.*?)```", texte, re.S)
    return "\n".join(blocs) if blocs else texte


def charger_paires():
    """Télécharge le dataset et garde uniquement les exemples en Python."""
    print("Téléchargement du dataset...")
    df = load_dataset(NOM_DATASET, split="train").to_pandas()
    df = df[df["lang"].str.lower() == "python"].reset_index(drop=True)
    print(f"{len(df)} paires de code Python trouvées.")
    return df


def paires_vers_exemples(paires):
    """Chaque paire donne 2 exemples : le code vulnérable (1) et le code corrigé (0)."""
    vulnerables = pd.DataFrame({"code": paires["rejected"].apply(extraire_code), "label": 1})
    sains = pd.DataFrame({"code": paires["chosen"].apply(extraire_code), "label": 0})
    return pd.concat([vulnerables, sains]).drop_duplicates("code").reset_index(drop=True)


def creer_modele(classifieur):
    """Pipeline : transformer le code en nombres (TF-IDF), puis classer."""
    return Pipeline([
        ("tfidf", TfidfVectorizer(
            token_pattern=r"[A-Za-z_]\w*|[^\sA-Za-z_\d]",  # mots du code + symboles
            ngram_range=(1, 2),
            lowercase=False,
            min_df=2,
            max_features=20000,
            sublinear_tf=True,
        )),
        ("classifieur", classifieur),
    ])


def main():
    paires = charger_paires()

    # On sépare les PAIRES (et pas les exemples) : ainsi, la version vulnérable et
    # la version corrigée d'un même code restent du même côté (pas de triche).
    paires_train, paires_test = train_test_split(paires, test_size=0.2, random_state=42)
    train = paires_vers_exemples(paires_train)
    test = paires_vers_exemples(paires_test)
    print(f"Entraînement : {len(train)} exemples | Test : {len(test)} exemples")

    candidats = {
        "Régression logistique": LogisticRegression(max_iter=2000),
        "Random Forest": RandomForestClassifier(n_estimators=200, random_state=42),
    }

    rapport = [f"Version de scikit-learn : {sklearn.__version__}\n"]
    meilleur_nom, meilleur_modele, meilleur_f1 = None, None, -1.0

    for nom, classifieur in candidats.items():
        modele = creer_modele(classifieur)
        modele.fit(train["code"], train["label"])
        predictions = modele.predict(test["code"])
        f1 = f1_score(test["label"], predictions)

        texte = (
            f"===== {nom} =====\n"
            f"{classification_report(test['label'], predictions, target_names=['sain', 'vulnérable'])}\n"
            f"Matrice de confusion (lignes = réalité, colonnes = prédiction) :\n"
            f"{confusion_matrix(test['label'], predictions)}\n"
        )
        print(texte)
        rapport.append(texte)

        if f1 > meilleur_f1:
            meilleur_nom, meilleur_modele, meilleur_f1 = nom, modele, f1

    conclusion = f"Meilleur modèle : {meilleur_nom} (F1 = {meilleur_f1:.2f})"
    print(conclusion)
    rapport.append(conclusion)

    os.makedirs(DOSSIER_MODELE, exist_ok=True)
    joblib.dump(meilleur_modele, FICHIER_MODELE)
    with open(FICHIER_RESULTATS, "w", encoding="utf-8") as f:
        f.write("\n".join(rapport))

    print(f"Modèle enregistré dans : {FICHIER_MODELE}")
    print(f"Résultats enregistrés dans : {FICHIER_RESULTATS}")
    print(f"IMPORTANT : écrivez scikit-learn=={sklearn.__version__} dans requirements.txt")


if __name__ == "__main__":
    main()