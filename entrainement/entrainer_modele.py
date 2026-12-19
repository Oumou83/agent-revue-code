# entrainer_modele.py
# Entraîne le cerveau n°1 (partie B) : un modèle MULTILANGAGE et MULTICLASSE.
# Il ne dit plus seulement « vulnérable / sain » : il prédit la CATÉGORIE de la faille
# (injection SQL, injection de commande, XSS, secret en clair, mémoire...) ou « aucune ».
#
# Lancement (depuis la racine du projet) :
#     python entrainement/entrainer_modele.py

import glob
import json
import os
import re
import sys

import joblib
import pandas as pd
import sklearn
from sklearn.calibration import CalibratedClassifierCV
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, f1_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC
from sklearn.feature_extraction.text import TfidfVectorizer

# Permet d'importer le dossier agent/ (vocabulaire commun aux deux cerveaux)
RACINE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, RACINE)
from agent.categories import categoriser, preparer_texte  # noqa: E402

NOM_DATASET = "CyberNative/Code_Vulnerability_Security_DPO"
DOSSIER_SUPPLEMENTS = os.path.join(RACINE, "entrainement", "donnees_supplementaires")
DOSSIER_MODELE = os.path.join(RACINE, "modele")
FICHIER_MODELE = os.path.join(DOSSIER_MODELE, "detecteur_failles.joblib")
FICHIER_RESULTATS = os.path.join(DOSSIER_MODELE, "resultats_entrainement.txt")
MIN_EXEMPLES = 8   # nombre minimal d'exemples pour garder une catégorie à part

# Langages du dataset -> codes internes (les autres langages servent aussi à l'apprentissage)
LANGAGES_DATASET = {"python": "python", "java": "java", "javascript": "javascript", "php": "php",
                    "c++": "cpp", "c": "c", "c#": "csharp", "ruby": "ruby", "go": "go",
                    "kotlin": "kotlin", "swift": "swift", "fortran": "fortran"}


def extraire_code(texte):
    """Garde uniquement le code (le texte entre ``` et ```), s'il y en a."""
    blocs = re.findall(r"```(?:[\w+#-]+)?\n(.*?)```", texte or "", re.S)
    return "\n".join(blocs) if blocs else (texte or "")


def charger_dataset_principal():
    from datasets import load_dataset
    print("Téléchargement du dataset principal...")
    df = load_dataset(NOM_DATASET, split="train").to_pandas()
    df["langage"] = df["lang"].str.lower().map(LANGAGES_DATASET).fillna("autre")
    df["categorie"] = df["vulnerability"].apply(categoriser)
    df["paire"] = range(len(df))
    print(f"{len(df)} paires de code chargées.")
    return df


def charger_supplements():
    """Exemples ajoutés par l'équipe : fichiers .jsonl dans entrainement/donnees_supplementaires/.
    Une ligne = {"langage": "python", "code": "...", "categorie": "injection_sql"} (ou "aucune")."""
    lignes = []
    for chemin in glob.glob(os.path.join(DOSSIER_SUPPLEMENTS, "*.jsonl")):
        with open(chemin, encoding="utf-8") as f:
            lignes += [json.loads(l) for l in f if l.strip()]
    if lignes:
        print(f"{len(lignes)} exemples supplémentaires chargés.")
    return pd.DataFrame(lignes, columns=["langage", "code", "categorie"])


def paires_vers_exemples(paires):
    """Chaque paire donne 2 exemples : le code vulnérable (sa catégorie) et le code corrigé (« aucune »)."""
    vulnerables = pd.DataFrame({"langage": paires["langage"], "code": paires["rejected"].apply(extraire_code),
                                "categorie": paires["categorie"]})
    corriges = pd.DataFrame({"langage": paires["langage"], "code": paires["chosen"].apply(extraire_code),
                             "categorie": "aucune"})
    return pd.concat([vulnerables, corriges]).drop_duplicates("code")


def creer_modele(classifieur):
    """TF-IDF sur les mots du code + TF-IDF sur des morceaux de caractères, puis classifieur."""
    return Pipeline([
        ("variables", FeatureUnion([
            ("mots", TfidfVectorizer(token_pattern=r"[A-Za-z_]\w*|[^\sA-Za-z_\d]", ngram_range=(1, 2),
                                     lowercase=False, min_df=2, max_features=40000, sublinear_tf=True)),
            ("caracteres", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=2,
                                           max_features=60000, sublinear_tf=True)),
        ])),
        ("classifieur", classifieur),
    ])


def textes(df):
    return [preparer_texte(c, l) for c, l in zip(df["code"], df["langage"])]


def main():
    paires = charger_dataset_principal()
    print("\nRépartition des catégories (codes vulnérables) :")
    print(paires["categorie"].value_counts().to_string())

    # Séparation par PAIRES : un code et sa version corrigée restent du même côté (pas de fuite)
    paires_train, paires_test = train_test_split(paires, test_size=0.2, random_state=42,
                                                 stratify=paires["langage"])
    train = paires_vers_exemples(paires_train)
    test = paires_vers_exemples(paires_test)
    supplements = charger_supplements()
    if len(supplements):
        train = pd.concat([train, supplements], ignore_index=True)

    # Catégories trop rares (moins de MIN_EXEMPLES) : regroupées dans « autre », sinon le modèle
    # ne peut pas les apprendre correctement
    comptes = train["categorie"].value_counts()
    rares = [c for c in comptes.index if comptes[c] < MIN_EXEMPLES and c not in ("aucune", "autre")]
    if rares:
        print(f"Catégories trop rares regroupées dans « autre » : {', '.join(rares)}")
        train["categorie"] = train["categorie"].replace(rares, "autre")
        test["categorie"] = test["categorie"].replace(rares, "autre")
    comptes = train["categorie"].value_counts()
    train = train[train["categorie"].isin(comptes[comptes >= 3].index)]
    print(f"\nEntraînement : {len(train)} exemples | Test : {len(test)} exemples")

    candidats = {
        "Régression logistique": LogisticRegression(max_iter=3000, C=4.0, class_weight="balanced"),
        "SVM linéaire calibré": CalibratedClassifierCV(LinearSVC(C=0.5, class_weight="balanced"), cv=3),
    }

    rapport = [f"Version de scikit-learn : {sklearn.__version__}",
               f"Exemples d'entraînement : {len(train)} | exemples de test : {len(test)}\n"]
    meilleur = (None, None, -1.0)
    vrai_binaire = (test["categorie"] != "aucune").astype(int)

    for nom, classifieur in candidats.items():
        print(f"\nEntraînement : {nom}...")
        modele = creer_modele(classifieur)
        modele.fit(textes(train), train["categorie"])
        predictions = modele.predict(textes(test))

        f1_macro = f1_score(test["categorie"], predictions, average="macro")
        predit_binaire = (pd.Series(predictions, index=test.index) != "aucune").astype(int)
        par_langage = (test.assign(ok=(test["categorie"].values == predictions))
                       .groupby("langage")["ok"].mean().sort_values(ascending=False))

        texte = (
            f"===== {nom} =====\n"
            f"F1 macro (toutes catégories) : {f1_macro:.3f}\n"
            f"Exactitude (catégorie exacte) : {accuracy_score(test['categorie'], predictions):.3f}\n"
            f"Détection vulnérable / sain : exactitude {accuracy_score(vrai_binaire, predit_binaire):.3f}, "
            f"F1 {f1_score(vrai_binaire, predit_binaire):.3f}\n\n"
            f"Détail par catégorie :\n{classification_report(test['categorie'], predictions, zero_division=0)}\n"
            f"Exactitude par langage :\n{par_langage.round(3).to_string()}\n"
        )
        print(texte)
        rapport.append(texte)
        if f1_macro > meilleur[2]:
            meilleur = (nom, modele, f1_macro)

    conclusion = f"Meilleur modèle : {meilleur[0]} (F1 macro = {meilleur[2]:.3f})"
    print(conclusion)
    rapport.append(conclusion)

    os.makedirs(DOSSIER_MODELE, exist_ok=True)
    joblib.dump({"pipeline": meilleur[1], "nom": meilleur[0], "sklearn": sklearn.__version__}, FICHIER_MODELE)
    with open(FICHIER_RESULTATS, "w", encoding="utf-8") as f:
        f.write("\n".join(rapport))
    print(f"\nModèle enregistré : {FICHIER_MODELE}")
    print(f"IMPORTANT : écrivez scikit-learn=={sklearn.__version__} dans requirements.txt")


if __name__ == "__main__":
    main()
