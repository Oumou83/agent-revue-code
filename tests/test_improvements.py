import json
import os
import sqlite3
import tempfile
from contextlib import closing
from datetime import date, datetime, timedelta

from agent import fusion, historique, rapport_texte
from agent.github_client import analyser_reference_pr
from agent.langages import deduire_nom, detecter_langage, ressemble_a_du_code


def test_detection_langage_depuis_indice():
    assert detecter_langage("const nombre = 1;\nconsole.log(nombre);", "snippet.txt") == "javascript"
    assert detecter_langage("def addition(a, b):\n    return a + b", None) == "python"
    assert detecter_langage("print('ok')") == "python"
    assert detecter_langage("value = 1") is None
    assert deduire_nom("python", "def test_detection_langage_depuis_indice():\n    pass") == (
        "test_detection_langage_depuis_indice.py")
    assert deduire_nom("python", "print('ok')") == "extrait_python.py"
    assert deduire_nom(
        "php", "<?php\nclass DepenseController extends Controller {}\n"
    ) == "DepenseController.php"


def test_texte_general_ne_ressemble_pas_a_un_extrait_de_code():
    assert not ressemble_a_du_code(
        "Explique la différence entre Auth0 et Supabase."
    )
    assert ressemble_a_du_code("value = 1")
    assert ressemble_a_du_code("function run() { return true; }")


def test_reference_pull_request_accepte_url_et_forme_courte():
    assert analyser_reference_pr("https://github.com/Oumou83/agent-revue-code/pull/42") == (
        "Oumou83/agent-revue-code", 42)
    assert analyser_reference_pr("Oumou83/agent-revue-code#7") == (
        "Oumou83/agent-revue-code", 7)


def test_reference_pull_request_refuse_les_hotes_non_github():
    for reference in (
        "http://github.com/org/repo/pull/12",
        "https://github.com.evil.example/org/repo/pull/12",
        "https://evil.example/github.com/org/repo/pull/12",
    ):
        try:
            analyser_reference_pr(reference)
        except ValueError:
            continue
        raise AssertionError(f"URL GitHub non valide acceptée : {reference}")


def test_entetes_github_autorisent_les_repertoires_publics_sans_jeton(monkeypatch):
    from agent import github_client

    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    assert "Authorization" not in github_client._entetes()

    monkeypatch.setenv("GH_TOKEN", "test-token")
    assert github_client._entetes()["Authorization"] == "Bearer test-token"


def test_recuperation_contenu_pr_limite_la_taille_et_n_envoie_pas_de_jeton(monkeypatch):
    from agent import github_client

    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    appels = []

    class Reponse:
        encoding = "utf-8"
        fermee = False

        def raise_for_status(self):
            return None

        def iter_content(self, chunk_size):
            assert chunk_size == 64 * 1024
            yield b"print('ok')"

        def close(self):
            self.fermee = True

    reponse = Reponse()

    def get(url, headers, timeout, stream):
        appels.append((url, headers, timeout, stream))
        return reponse

    monkeypatch.setattr(github_client.requests, "get", get)
    assert github_client.recuperer_contenu_fichier(
        "https://raw.githubusercontent.com/org/repo/main/exemple.py") == "print('ok')"
    assert appels[0][3] is True
    assert "Authorization" not in appels[0][1]
    assert reponse.fermee is True


def test_recuperation_contenu_pr_refuse_hote_externe_et_fichier_trop_volumineux(monkeypatch):
    from agent import github_client

    appels = []
    monkeypatch.setattr(github_client.requests, "get", lambda *args, **kwargs: appels.append(args))
    try:
        github_client.recuperer_contenu_fichier("https://example.invalid/code.py")
    except ValueError:
        pass
    else:
        raise AssertionError("Une URL de fichier non GitHub a été acceptée.")
    try:
        github_client.recuperer_contenu_fichier(
            "https://github.com/org/repo/raw/main/exemple.py")
    except ValueError:
        pass
    else:
        raise AssertionError("Une URL GitHub non brute a été acceptée.")
    assert appels == []

    class Reponse:
        encoding = "utf-8"
        fermee = False

        def raise_for_status(self):
            return None

        def iter_content(self, chunk_size):
            yield b"123"

        def close(self):
            self.fermee = True

    reponse = Reponse()
    monkeypatch.setattr(github_client, "TAILLE_MAX_FICHIER", 2)
    monkeypatch.setattr(github_client.requests, "get", lambda *args, **kwargs: reponse)
    try:
        github_client.recuperer_contenu_fichier(
            "https://raw.githubusercontent.com/org/repo/main/exemple.py")
    except ValueError as erreur:
        assert "limite de lecture" in str(erreur)
    else:
        raise AssertionError("Un fichier dépassant la limite a été lu.")
    assert reponse.fermee is True


def test_client_github_ne_dispose_d_aucune_operation_de_publication():
    from agent import github_client

    assert not hasattr(github_client, "publier_commentaire")


def test_recuperation_des_fichiers_pr_par_pages(monkeypatch):
    from agent import github_client

    pages = []

    class Reponse:
        def __init__(self, fichiers):
            self.fichiers = fichiers

        def raise_for_status(self):
            return None

        def json(self):
            return self.fichiers

    def get_fichiers(url, headers, params, timeout):
        pages.append(params["page"])
        return Reponse([{"filename": f"fichier-{i}.py"} for i in range(100)] if params["page"] == 1
                       else [{"filename": "dernier.py"}])

    monkeypatch.setattr(github_client, "_entetes", lambda: {})
    monkeypatch.setattr(github_client.requests, "get", get_fichiers)
    monkeypatch.setattr(github_client, "MAX_FICHIERS_PR", 200)
    fichiers = github_client.recuperer_fichiers_modifies("org/repo", 12)
    assert len(fichiers) == 101
    assert pages == [1, 2]


def test_limite_de_recuperation_pr_peut_etre_augmentee(monkeypatch):
    from agent import github_client

    pages = []

    class Reponse:
        def __init__(self, fichiers):
            self.fichiers = fichiers

        def raise_for_status(self):
            return None

        def json(self):
            return self.fichiers

    def get_fichiers(url, headers, params, timeout):
        pages.append(params["page"])
        if params["page"] > 5:
            return Reponse([])
        return Reponse([{"filename": f"fichier-{i}.py"} for i in range(100)])

    monkeypatch.setattr(github_client, "_entetes", lambda: {})
    monkeypatch.setattr(github_client.requests, "get", get_fichiers)
    fichiers = github_client.recuperer_fichiers_modifies("org/repo", 12, limite=500)

    assert len(fichiers) == 500
    assert pages == [1, 2, 3, 4, 5, 6]


def test_analyse_pr_au_dela_des_100_fichiers_recupere_les_fichiers(monkeypatch):
    from agent import github_review

    monkeypatch.setattr(github_review.github_client, "analyser_reference_pr",
                        lambda reference: ("org/repo", 12))
    monkeypatch.setattr(github_review.github_client, "recuperer_pull_request", lambda depot, numero: {
        "title": "Mise à jour massive", "changed_files": 12169,
        "user": {"login": "dev"}, "base": {"ref": "main"}, "head": {"ref": "feature"},
    })
    monkeypatch.setattr(github_review, "_recuperer_fichiers_pr_pagine",
                        lambda depot, numero: [])
    revue = github_review.analyser_pull_request("org/repo#12")
    assert revue["fichiers"] == []
    assert revue["fichiers_modifies"] == 12169
    assert revue["bilan_fichiers"]["fichiers_non_recuperes"] == 12169
    assert not revue["analyse_complete"]
    assert "erreur" not in revue


def test_recuperation_fichiers_pr_interrompt_la_pagination_a_la_limite(monkeypatch):
    from agent import github_client

    pages = []

    class Reponse:
        def raise_for_status(self):
            return None

        def json(self):
            return [{"filename": f"fichier-{len(pages)}-{i}.py"} for i in range(100)]

    def get_fichiers(url, headers, params, timeout):
        pages.append(params["page"])
        return Reponse()

    monkeypatch.setattr(github_client, "_entetes", lambda: {})
    monkeypatch.setattr(github_client.requests, "get", get_fichiers)
    monkeypatch.setattr(github_client, "MAX_FICHIERS_PR", 150)
    try:
        github_client.recuperer_fichiers_modifies("org/repo", 12)
    except ValueError as erreur:
        assert "dépasse la limite" in str(erreur)
    else:
        raise AssertionError("La pagination a dépassé la limite configurée.")
    assert pages == [1, 2]


def test_recuperation_pr_volumineuse_pagine_les_fichiers_au_dela_de_100(monkeypatch):
    from agent import github_review, github_client

    pages = []

    class Reponse:
        def __init__(self, fichiers):
            self.fichiers = fichiers

        def raise_for_status(self):
            return None

        def json(self):
            return self.fichiers

    def get_fichiers(url, headers, params, timeout):
        pages.append(params["page"])
        count = 100 if params["page"] == 1 else 21
        start = (params["page"] - 1) * 100
        return Reponse([
            {"filename": f"src/fichier-{index}.py"}
            for index in range(start, start + count)
        ])

    monkeypatch.setattr(github_client, "_entetes", lambda: {})
    monkeypatch.setattr(github_client.requests, "get", get_fichiers)

    fichiers = github_review._recuperer_fichiers_pr_pagine("org/repo", 12)

    assert len(fichiers) == 121
    assert pages == [1, 2]


def test_analyse_pr_affiche_metadata_diff_et_analyse(monkeypatch):
    from agent import github_review

    monkeypatch.setattr(github_review.github_client, "analyser_reference_pr",
                        lambda reference: ("org/repo", 12))
    monkeypatch.setattr(github_review.github_client, "recuperer_pull_request", lambda depot, numero: {
        "title": "Amélioration", "state": "open", "html_url": "https://github.com/org/repo/pull/12",
        "user": {"login": "dev"}, "base": {"ref": "main"}, "head": {"ref": "feature"},
        "changed_files": 2,
    })
    monkeypatch.setattr(github_review.github_client, "recuperer_fichiers_modifies", lambda depot, numero: [
        {"filename": "src/main.py", "status": "modified", "additions": 2, "deletions": 1,
         "changes": 3, "patch": "@@ -1 +1 @@", "raw_url": "https://raw.example/main.py"},
        {"filename": "README.md", "status": "modified", "additions": 1, "deletions": 0,
         "changes": 1, "patch": "@@ -1 +1 @@"},
    ])
    monkeypatch.setattr(github_review.github_client, "recuperer_contenu_fichier",
                        lambda url: "print('ok')")
    monkeypatch.setattr(github_review, "analyser", lambda code, nom_fichier, langage: {
        "problemes": [], "optimisations": [], "analyse_complete": True,
    })

    revue = github_review.analyser_pull_request("https://github.com/org/repo/pull/12")
    assert revue["titre"] == "Amélioration"
    assert revue["branche_base"] == "main"
    assert revue["fichiers"][0]["rapport"]["problemes"] == []
    assert revue["fichiers"][0]["rapport"]["code_source"] == "print('ok')"
    assert revue["fichiers"][0]["diff"] == "@@ -1 +1 @@"
    assert revue["fichiers"][1]["langage"] is None
    assert revue["bilan_fichiers"]["fichiers_analyses"] == 1
    assert revue["bilan_fichiers"]["fichiers_ignores"] == 1
    assert not revue["analyse_complete"]


def test_analyse_pr_a_deux_fichiers_conserve_le_parcours_habituel(monkeypatch):
    from agent import github_review

    fichiers = [
        {"filename": f"src/fichier-{index}.py", "status": "modified",
         "raw_url": f"https://raw.githubusercontent.com/org/repo/{index}.py"}
        for index in range(2)
    ]
    monkeypatch.setattr(github_review.github_client, "analyser_reference_pr",
                        lambda reference: ("org/repo", 12))
    monkeypatch.setattr(github_review.github_client, "recuperer_pull_request", lambda depot, numero: {
        "changed_files": 2,
    })
    monkeypatch.setattr(github_review.github_client, "recuperer_fichiers_modifies",
                        lambda depot, numero: fichiers)
    monkeypatch.setattr(github_review.github_client, "recuperer_contenu_fichier",
                        lambda url: "print('ok')")
    analyses = []
    monkeypatch.setattr(github_review, "analyser", lambda code, nom_fichier, langage: (
        analyses.append(nom_fichier) or {
            "problemes": [], "optimisations": [], "analyse_complete": True,
        }))

    revue = github_review.analyser_pull_request("org/repo#12")

    assert analyses == ["src/fichier-0.py", "src/fichier-1.py"]
    assert revue["bilan_fichiers"]["fichiers_analyses"] == 2
    assert revue["bilan_fichiers"]["fichiers_ignores"] == 0
    assert revue["analyse_complete"]


def test_analyse_pr_volumineuse_par_lots_et_exclusions_transparentes(monkeypatch):
    from agent import github_review

    fichiers = [
        {"filename": f"src/fichier-{index}.py", "status": "modified",
         "raw_url": f"https://raw.githubusercontent.com/org/repo/fichier-{index}.py"}
        for index in range(120)
    ]
    fichiers.extend([
        {"filename": "vendor/lib/outils.py", "status": "modified",
         "raw_url": "https://raw.githubusercontent.com/org/repo/vendor.py"},
        {"filename": "src/app.min.js", "status": "modified",
         "raw_url": "https://raw.githubusercontent.com/org/repo/app.min.js"},
        {"filename": "docs/guide.md", "status": "modified"},
    ])
    monkeypatch.setattr(github_review.github_client, "analyser_reference_pr",
                        lambda reference: ("org/repo", 12))
    monkeypatch.setattr(github_review.github_client, "recuperer_pull_request", lambda depot, numero: {
        "title": "Refonte importante", "changed_files": len(fichiers),
        "user": {"login": "dev"}, "base": {"ref": "main"}, "head": {"ref": "feature"},
    })
    monkeypatch.setattr(github_review, "_recuperer_fichiers_pr_pagine",
                        lambda depot, numero: fichiers)
    monkeypatch.setattr(github_review.github_client, "recuperer_contenu_fichier",
                        lambda url: "print('ok')")
    appels_analyse = []
    monkeypatch.setattr(github_review, "analyser", lambda code, nom_fichier, langage: (
        appels_analyse.append(nom_fichier) or {
            "problemes": [], "optimisations": [], "analyse_complete": True,
        }))
    etapes = []

    revue = github_review.analyser_pull_request("org/repo#12", etapes.append)

    assert len(appels_analyse) == 120
    assert sum(etape.startswith("Analyse du lot ") for etape in etapes) == 5
    assert revue["bilan_fichiers"] == {
        "fichiers_declares": 123,
        "fichiers_recuperes": 123,
        "fichiers_analyses": 120,
        "fichiers_ignores": 3,
        "fichiers_indisponibles": 0,
        "fichiers_non_recuperes": 0,
        "limite_analyse": 500,
        "analyse_complete": False,
    }
    assert not revue["analyse_complete"]
    assert "build" in revue["fichiers"][120]["motif_non_analyse"]
    assert "minifié" in revue["fichiers"][121]["motif_non_analyse"]
    assert "non pris en charge" in revue["fichiers"][122]["motif_non_analyse"]


def test_analyse_pr_respecte_le_budget_et_indique_les_fichiers_non_analyses(monkeypatch):
    from agent import github_review

    fichiers = [
        {"filename": f"src/fichier-{index}.py", "status": "modified",
         "raw_url": f"https://raw.githubusercontent.com/org/repo/{index}.py"}
        for index in range(4)
    ]
    monkeypatch.setattr(github_review, "MAX_FICHIERS_A_ANALYSER", 2)
    monkeypatch.setattr(github_review.github_client, "MAX_FICHIERS_PR", 2)
    monkeypatch.setattr(github_review.github_client, "analyser_reference_pr",
                        lambda reference: ("org/repo", 12))
    monkeypatch.setattr(github_review.github_client, "recuperer_pull_request", lambda depot, numero: {
        "changed_files": 4,
    })
    monkeypatch.setattr(github_review, "_recuperer_fichiers_pr_pagine",
                        lambda depot, numero: fichiers)
    monkeypatch.setattr(github_review.github_client, "recuperer_contenu_fichier",
                        lambda url: "print('ok')")
    monkeypatch.setattr(github_review, "analyser", lambda code, nom_fichier, langage: {
        "problemes": [], "optimisations": [], "analyse_complete": True,
    })

    revue = github_review.analyser_pull_request("org/repo#12")

    assert revue["bilan_fichiers"]["fichiers_analyses"] == 2
    assert revue["bilan_fichiers"]["fichiers_ignores"] == 2
    assert "Limite locale de 2" in revue["fichiers"][2]["motif_non_analyse"]
    assert "Limite locale de 2" in revue["fichiers"][3]["motif_non_analyse"]
    assert not revue["analyse_complete"]


def test_rapport_ne_contient_aucune_donnee_de_tests():
    rapport = fusion.construire_rapport(
        "exemple.py", type("Langage", (), {"nom": "Python", "code": "python"})(),
        3, [], False)
    assert "tests" not in rapport
    assert "compteurs" not in rapport
    assert rapport["resume"] == (
        "Les contrôles statiques exécutés n'ont relevé aucun constat dans le code soumis."
    )
    texte = rapport_texte.en_markdown(rapport)
    assert "tests" not in texte.lower()
    assert "Langage :" not in texte
    assert "```python" not in texte


def test_preuve_regle_secret_masque_la_valeur_et_propose_un_secret_d_environnement():
    from agent.langages import LANGAGES
    from agent.regles import analyser_regles

    secret = "API_KEY = \"valeur-secrete-ne-pas-afficher\""
    constats = analyser_regles(secret, "python")
    rapport = fusion.construire_rapport(
        "config.py", LANGAGES["python"], 1, constats, True, code_source=secret)
    probleme = rapport["problemes"][0]

    assert probleme["ligne"] == 1
    assert probleme["regle"] == "SEC-001"
    assert probleme["partie_problematique"] == "API_KEY"
    assert "[valeur masquée]" in probleme["extrait"]
    assert secret.split('"')[1] not in json.dumps(rapport, ensure_ascii=False)
    assert 'os.environ.get("API_KEY")' in probleme["correction"]


def test_secret_sans_ligne_localisee_est_rapportee_sans_ligne_inventee():
    from agent.langages import LANGAGES

    extrait = 'API_KEY = "valeur-secrete"'
    constat = {
        "source": "modele", "ligne": None, "categorie": "secret_en_clair",
        "gravite": "Élevé", "titre": "Secret écrit en clair",
        "explication": "", "correction": "", "extrait": extrait,
        "partie_problematique": "API_KEY",
    }
    rapport = fusion.construire_rapport(
        "config.py", LANGAGES["python"], 1, [constat], True, code_source=extrait)
    probleme = rapport["problemes"][0]

    assert probleme["ligne"] is None
    assert "valeur-secrete" not in json.dumps(rapport, ensure_ascii=False)
    assert "[valeur masquée]" in probleme["extrait"]


def test_preuve_execution_dynamique_explique_le_risque_conditionnel():
    from agent.langages import LANGAGES
    from agent.regles import analyser_regles

    code = "resultat = eval(expression)"
    rapport = fusion.construire_rapport(
        "exemple.py", LANGAGES["python"], 1, analyser_regles(code, "python"),
        True, code_source=code)
    probleme = rapport["problemes"][0]

    assert probleme["ligne"] == 1
    assert probleme["extrait"] == code
    assert probleme["partie_problematique"] == "eval("
    assert "ne montre pas" in probleme["explication"]
    assert "source non fiable" in probleme["risque"]
    assert "ast.literal_eval(expression)" in probleme["correction"]
    assert probleme["correction"].startswith("import ast\n\n")


def test_correction_eval_preserve_le_bloc_python_contenant_l_appel():
    from agent.langages import LANGAGES
    from agent.regles import analyser_regles

    code = "def evaluer(expression):\n    return eval(expression)"
    rapport = fusion.construire_rapport(
        "exemple.py", LANGAGES["python"], 2, analyser_regles(code, "python"),
        True, code_source=code)
    correction = rapport["problemes"][0]["correction"]

    assert correction == (
        "import ast\n\n"
        "def evaluer(expression):\n    return ast.literal_eval(expression)"
    )
    compile(correction, "correction.py", "exec")


def test_preuve_injection_commande_propose_un_appel_sans_shell():
    from agent.langages import LANGAGES
    from agent.regles import analyser_regles

    code = "def lancer(argument):\n    os.system('outil ' + argument)"
    rapport = fusion.construire_rapport(
        "exemple.py", LANGAGES["python"], 2, analyser_regles(code, "python"),
        True, code_source=code)
    probleme = rapport["problemes"][0]

    assert probleme["ligne"] == 2
    assert "donnée contrôlable" in probleme["risque"]
    assert "shell=False" in probleme["solution"]
    assert "subprocess.run" in probleme["correction"]
    assert "import subprocess" in probleme["correction"]
    assert "def lancer(argument):" in probleme["correction"]
    compile(probleme["correction"], "correction.py", "exec")


def test_corrections_xss_sont_contextuelles_et_reutilisent_les_expressions_source():
    from agent.langages import LANGAGES
    from agent.regles import analyser_regles

    code_js = "element.innerHTML = message;"
    rapport_js = fusion.construire_rapport(
        "formulaire.js", LANGAGES["javascript"], 1,
        analyser_regles(code_js, "javascript"), True, code_source=code_js)
    assert rapport_js["problemes"][0]["correction"] == "element.textContent = message;"

    code_php = "echo $_GET['nom'];"
    rapport_php = fusion.construire_rapport(
        "formulaire.php", LANGAGES["php"], 1,
        analyser_regles(code_php, "php"), True, code_source=code_php)
    assert rapport_php["problemes"][0]["correction"] == (
        "echo htmlspecialchars($_GET['nom'], ENT_QUOTES, 'UTF-8');"
    )


def test_retrait_accepte_par_decouvert_met_a_jour_le_solde_et_propose_un_correctif():
    from agent.langages import LANGAGES
    from agent.regles import analyser_regles

    code = """public class CompteCourant extends Compte {
    public void RetirerArgent(double montant) {
        if (super.getSolde() < montant) {
            if (getDecouvert() + getSolde() >= montant) {
                double Solde = super.getSolde() + getDecouvert();
                System.out.println("Retrait effectué avec succès " + montant);
            } else {
                System.out.println("Retrait refusé");
            }
        } else {
            double nouveauSolde = super.getSolde() - montant;
            super.setSolde(nouveauSolde);
        }
    }
}"""
    rapport = fusion.construire_rapport(
        "CompteCourant.java", LANGAGES["java"], len(code.splitlines()),
        analyser_regles(code, "java"), True, code_source=code)

    probleme = rapport["problemes"][0]
    assert probleme["categorie"] == "retrait_decouvert_non_persistant"
    assert probleme["ligne"] == 5
    assert "solde du compte reste inchangé" in probleme["explication"]
    assert "retrai" in probleme["risque"]
    assert "nouveauSolde = super.getSolde() - montant" in probleme["correction"]
    assert "super.setSolde(nouveauSolde)" in probleme["correction"]
    assert "Retrait effectué avec succès" in probleme["correction"]
    assert len(rapport["points_positifs"]) == 2
    assert "montant" in rapport["points_positifs"][1]


def test_controleur_ressource_laravel_vide_est_explique_action_par_action():
    from agent.langages import LANGAGES
    from agent.regles import analyser_regles

    code = """<?php
namespace App\\Http\\Controllers;
use Illuminate\\Http\\Request;

class AgenceController extends Controller
{
    public function index()
    {
        // Liste des agences
    }

    public function create()
    {
        // Formulaire de création
    }

    public function store(Request $request)
    {
        // Enregistrement
    }

    public function show(int $id)
    {
        // Affichage
    }

    public function edit(int $id)
    {
        // Formulaire de modification
    }

    public function update(Request $request, int $id)
    {
        // Mise à jour
    }

    public function destroy(int $id)
    {
        // Suppression
    }
}
"""
    rapport = fusion.construire_rapport(
        "AgenceController.php", LANGAGES["php"], len(code.splitlines()),
        analyser_regles(code, "php"), True, code_source=code)
    problemes = rapport["problemes"]

    assert len(problemes) == 7
    assert {probleme["methode"] for probleme in problemes} == {
        "index", "create", "store", "show", "edit", "update", "destroy",
    }
    for probleme in problemes:
        assert probleme["ligne"] == code[:code.index(f"public function {probleme['methode']}")].count("\n") + 1
        assert f"function {probleme['methode']}" in probleme["extrait"]
        assert probleme["partie_problematique"].startswith("//")
        assert probleme["correction_note"]
        assert probleme["gravite"] == "Moyen"
        assert "vulnérabilité" not in probleme["titre"].lower()
    assert "Méthodes incomplètes" in rapport["structure"]
    assert "squelette" not in rapport["structure"]
    assert "corps présent, logique non évaluée" not in rapport["structure"]
    assert any("structure conventionnelle" in point for point in rapport["points_positifs"])
    index = next(probleme for probleme in problemes if probleme["methode"] == "index")
    store = next(probleme for probleme in problemes if probleme["methode"] == "store")
    destroy = next(probleme for probleme in problemes if probleme["methode"] == "destroy")
    assert "liste des ressources" in index["risque"]
    assert "ni validées ni enregistrées" in store["risque"]
    assert "n'est pas supprimée" in destroy["risque"]
    assert "Charger la collection" in index["solution"]
    assert "liste explicite de champs" in store["solution"]
    assert "autoriser la ressource demandée avant de la supprimer" in destroy["solution"]
    assert "schéma ni les règles métier" in store["correction_note"]


def test_controleur_ressource_laravel_n_est_pas_signale_si_les_actions_sont_implementees():
    from agent.regles import analyser_regles

    code = """<?php
class AgenceController extends Controller
{
    public function index() { return view('agences.index'); }
    public function create() { return view('agences.create'); }
    public function store(Request $request) { return redirect('/agences'); }
    public function show(int $id) { return view('agences.show'); }
    public function edit(int $id) { return view('agences.edit'); }
    public function update(Request $request, int $id) { return redirect('/agences'); }
    public function destroy(int $id) { return redirect('/agences'); }
}
"""
    assert not any(
        constat["categorie"] == "controleur_ressource_incomplet"
        for constat in analyser_regles(code, "php")
    )


def test_historique_php_est_rafraichi_en_memoire_sans_modifier_rapport_stocke():
    from agent.langages import LANGAGES
    from agent.rapport_pdf import generer_pdf
    from agent.rapport_texte import en_markdown
    from agent.regles import analyser_regles

    code = """<?php
class AgenceController extends Controller
{
    public function index() { // TODO
    }
    public function create() { // TODO
    }
    public function store(Request $request) { // TODO
    }
    public function show(int $id) { // TODO
    }
    public function edit(int $id) { // TODO
    }
    public function update(Request $request, int $id) { // TODO
    }
    public function destroy(int $id) { // TODO
    }
}
"""
    ancien = fusion.construire_rapport(
        "AgenceController.php", LANGAGES["php"], len(code.splitlines()),
        [], True)
    ancien["code_source"] = code
    resultat = fusion.preparer_rapport_affichage(ancien, code)

    assert ancien["problemes"] == []
    assert len(resultat["problemes"]) == 7
    assert len(fusion.preparer_rapport_affichage(resultat, code)["problemes"]) == 7
    markdown = en_markdown(ancien)
    assert markdown.count("[Moyen]") == 7
    assert "7 constat(s)" in markdown
    assert generer_pdf(ancien).startswith(b"%PDF")


def test_retrait_decouvert_deja_persiste_n_est_pas_signale():
    from agent.regles import analyser_regles

    code = """class CompteCourant extends Compte {
    void RetirerArgent(double montant) {
        if (super.getSolde() < montant) {
            if (getDecouvert() + getSolde() >= montant) {
                double nouveauSolde = super.getSolde() - montant;
                super.setSolde(nouveauSolde);
            } else {
                return;
            }
        }
    }
}"""

    assert not any(
        p["categorie"] == "retrait_decouvert_non_persistant"
        for p in analyser_regles(code, "java")
    )


def test_resume_general_n_exagere_pas_l_absence_de_constats():
    from agent.langages import LANGAGES
    from agent.regles import analyser_regles

    rapport = fusion.construire_rapport(
        "exemple.py", LANGAGES["python"], 1, [], True, code_source="x = 1")
    assert "n'ont relevé aucun constat" in rapport["resume"]
    assert "absence de vulnérabilité" not in rapport["resume"].lower()

    code = "resultat = eval(expression)"
    rapport_avec_constat = fusion.construire_rapport(
        "exemple.py", LANGAGES["python"], 1, analyser_regles(code, "python"),
        True, code_source=code)
    assert "1 constat(s)" in rapport_avec_constat["resume"]
    assert "critique" in rapport_avec_constat["resume"]


def test_resume_structurel_reste_source_et_prend_en_charge_six_langages():
    exemples = {
        "python": ("def authentifier():\n    return a + b", "authentifier"),
        "java": ("class Session { public void connecter() {} }", "Session"),
        "javascript": ("function connecter() {}", "connecter"),
        "php": ("<?php function connecter() {}", "connecter"),
        "c": ("int calculer(void) { return 1; }", "calculer"),
        "cpp": ("class Session {}; int calculer() { return 1; }", "Session"),
    }

    for langage, (code, symbole) in exemples.items():
        resume = fusion.resume_structure(code, langage)
        assert f"`{symbole}`" in resume
        assert "comportement métier complet" in resume
    assert "`a + b`" in fusion.resume_structure(exemples["python"][0], "python")


def test_resume_structurel_ne_revele_pas_les_litteraux_secrets():
    structure = fusion.resume_structure(
        'def obtenir_cle():\n    return "valeur-secrete-ne-pas-afficher"', "python")
    assert "valeur-secrete-ne-pas-afficher" not in structure
    assert "[valeur masquée]" in structure


def test_classifieur_ne_fabrique_pas_une_ligne_sans_indice_localise():
    from types import SimpleNamespace

    from agent.detecteur import _ligne_probable

    bloc = SimpleNamespace(debut=10, texte="def traiter():\n    return valeur\n")
    assert _ligne_probable(bloc, "execution_code") == (None, "", "")

    bloc = SimpleNamespace(debut=10, texte="def traiter():\n    return eval(valeur)\n")
    assert _ligne_probable(bloc, "execution_code") == (11, "return eval(valeur)", "eval")


def test_pipeline_signale_une_erreur_de_syntaxe_python(monkeypatch):
    from agent import pipeline

    monkeypatch.setattr(pipeline, "analyser_blocs", lambda blocs, langage: [])
    rapport = pipeline.analyser("def cassée(:\n    pass", nom_fichier="exemple.py", langage="python")
    assert rapport["problemes"][0]["titre"] == "Erreur de syntaxe"
    assert rapport["analyse_complete"] is True


def test_syntaxe_java_distingue_un_symbole_manquant_d_une_erreur_de_grammaire(monkeypatch):
    from agent import syntaxe

    monkeypatch.setattr(syntaxe.shutil, "which", lambda outil: outil)

    def compiler(arguments, **options):
        sortie = (
            f"{arguments[-1]}:1: error: cannot find symbol\n"
            "public class CompteCourant extends Compte {\n"
            "symbol: class Compte\n"
        )
        return type("Resultat", (), {"returncode": 1, "stdout": "", "stderr": sortie})()

    monkeypatch.setattr(syntaxe.subprocess, "run", compiler)
    resultat = syntaxe.verifier_syntaxe(
        "java", "CompteCourant.java", "public class CompteCourant extends Compte {}")

    assert resultat["type"] == "validation_incomplete"
    assert "ne prouve pas une erreur de syntaxe" in resultat["message"]
    assert resultat["correction"] == "javac Compte.java CompteCourant.java"


def test_syntaxe_java_conserve_les_erreurs_de_grammaire(monkeypatch):
    from agent import syntaxe

    monkeypatch.setattr(syntaxe.shutil, "which", lambda outil: outil)
    monkeypatch.setattr(
        syntaxe.subprocess, "run",
        lambda arguments, **options: type(
            "Resultat", (), {
                "returncode": 1, "stdout": "",
                "stderr": f"{arguments[-1]}:3: error: ';' expected",
            })(),
    )

    resultat = syntaxe.verifier_syntaxe("java", "Exemple.java", "class Exemple {}")

    assert resultat["type"] == "syntaxe"
    assert resultat["ligne"] == 3
    assert "';' expected" in resultat["message"]


def test_pipeline_presente_une_limite_de_compilation_sans_faux_probleme_syntaxique(monkeypatch):
    from agent import pipeline

    monkeypatch.setattr(pipeline, "analyser_blocs", lambda blocs, langage: [])
    monkeypatch.setattr(pipeline, "verifier_syntaxe", lambda langage, nom, code: {
        "type": "validation_incomplete",
        "message": "Une dépendance Java n'est pas résolue.",
        "correction": "javac Compte.java CompteCourant.java",
        "correction_note": "Compilez le module complet.",
    })

    rapport = pipeline.analyser(
        "public class CompteCourant extends Compte {}", "CompteCourant.java", "java")

    assert rapport["problemes"] == []
    assert rapport["notes_validation"][0]["message"] == "Une dépendance Java n'est pas résolue."
    assert rapport["notes_validation"][0]["correction"] == "javac Compte.java CompteCourant.java"
    assert rapport["verdict"] == "Validation à compléter"


def test_ancien_rapport_java_est_adapte_a_l_affichage_sans_modifier_l_historique():
    code = """public class CompteCourant extends Compte {
    public void RetirerArgent(double montant) {
        if (super.getSolde() < montant) {
            if (getDecouvert() + getSolde() >= montant) {
                double Solde = super.getSolde() + getDecouvert();
                System.out.println("Retrait effectué avec succès " + montant);
            } else {
                System.out.println("Retrait refusé");
            }
        } else {
            double nouveauSolde = super.getSolde() - montant;
            super.setSolde(nouveauSolde);
        }
    }
}"""
    rapport = {
        "nom_fichier": "CompteCourant.java",
        "code_langage": "java",
        "resume": "1 constat(s) ont été relevés.",
        "verdict": "Corrections nécessaires",
        "problemes": [{
            "ligne": 1, "categorie": "syntaxe", "titre": "Erreur de syntaxe",
            "explication": "Message : CompteCourant.java:1: error: cannot find symbol",
            "extrait": "public class CompteCourant extends Compte{",
        }],
    }

    affichage = fusion.preparer_rapport_affichage(
        rapport, code)

    assert affichage["problemes"][0]["categorie"] == "retrait_decouvert_non_persistant"
    assert "super.setSolde(nouveauSolde)" in affichage["problemes"][0]["correction"]
    assert len(affichage["points_positifs"]) == 2
    assert affichage["notes_validation"][0]["correction"] == (
        "javac Compte.java CompteCourant.java")
    assert affichage["verdict"] == "Corrections nécessaires"
    assert len(rapport["problemes"]) == 1


def test_pipeline_demande_un_langage_pour_un_extrait_ambiguous():
    from agent.pipeline import LangageNonReconnu, analyser

    try:
        analyser("value = 1", nom_fichier="snippet.txt")
    except LangageNonReconnu as erreur:
        assert "Sélectionnez-le manuellement" in str(erreur)
    else:
        raise AssertionError("A language-ambiguous snippet must request a manual selection.")


def test_modele_existant_est_charge_et_utilise_sans_avertissement(monkeypatch):
    import warnings

    from sklearn.exceptions import InconsistentVersionWarning

    from agent import detecteur
    from agent.decoupage import Bloc

    monkeypatch.setattr(detecteur, "_cache", {})
    with warnings.catch_warnings():
        warnings.simplefilter("error", InconsistentVersionWarning)
        paquet = detecteur.charger_modele()
        constats = detecteur.analyser_blocs([Bloc(1, 1, "eval(expression)")], "python")
    assert paquet["sklearn"] == "1.9.1"
    assert constats[0]["categorie"] == "execution_code"


def test_detecteur_accepte_uniquement_la_transition_de_version_verifiee(monkeypatch):
    from agent import detecteur

    monkeypatch.setattr(detecteur, "_cache", {})
    monkeypatch.setattr(detecteur.sklearn, "__version__", "1.10.0")
    monkeypatch.setattr(
        detecteur.joblib, "load", lambda chemin: {"pipeline": object(), "sklearn": "1.9.1"})
    assert detecteur.charger_modele()["sklearn"] == "1.9.1"

    monkeypatch.setattr(detecteur, "_cache", {})
    monkeypatch.setattr(
        detecteur.joblib, "load", lambda chemin: {"pipeline": object(), "sklearn": "1.8.2"})
    try:
        detecteur.charger_modele()
    except RuntimeError as erreur:
        assert "sérialisé avec scikit-learn 1.8.2" in str(erreur)
    else:
        raise AssertionError("Une version de modèle non vérifiée a été acceptée.")


def test_pipeline_utilise_le_langage_fourni_manuellement(monkeypatch):
    from agent import pipeline

    monkeypatch.setattr(pipeline, "analyser_blocs", lambda blocs, langage: [])
    monkeypatch.setattr(pipeline, "verifier_syntaxe", lambda langage, nom, code: None)
    rapport = pipeline.analyser("value = 1", nom_fichier="snippet.txt", langage="python")
    assert rapport["code_langage"] == "python"


def test_pipeline_produit_un_rapport_local_sans_generateur(monkeypatch):
    from agent import pipeline

    monkeypatch.setattr(pipeline, "analyser_blocs", lambda blocs, langage: [])
    monkeypatch.setattr(pipeline, "verifier_syntaxe", lambda langage, nom, code: None)
    etapes = []
    rapport = pipeline.analyser(
        "print('ok')", nom_fichier="exemple.py", langage="python", etape=etapes.append)
    assert rapport["nom_fichier"] == "exemple.py"
    assert rapport["problemes"] == []
    assert rapport["resume"] == (
        "Les contrôles statiques exécutés n'ont relevé aucun constat dans le code soumis."
    )
    assert rapport["analyse_complete"] is True
    assert etapes[-1] == "Génération du rapport"


def test_workflow_pr_affiche_le_rapport_sans_publication(monkeypatch, tmp_path, capsys):
    import main

    fichier = tmp_path / "exemple.py"
    fichier.write_text("print('ok')", encoding="utf-8")
    rapport = {
        "verdict": "Prêt à être intégré",
        "problemes": [],
        "optimisations": [],
        "analyse_complete": True,
    }
    appels_analyse = []
    monkeypatch.setenv("GITHUB_REPOSITORY", "exemple/depot")
    monkeypatch.setenv("PR_NUMBER", "1")
    monkeypatch.setattr(
        main, "recuperer_fichiers_modifies",
        lambda depot, numero, limite=None: [{"filename": str(fichier), "status": "modified"}])
    monkeypatch.setattr(
        main, "analyser",
        lambda code, nom_fichier, langage: appels_analyse.append((code, nom_fichier, langage)) or rapport)
    monkeypatch.setattr(main, "en_markdown", lambda rapport, titre_niveau: "Rapport local")

    main.main()

    sortie = capsys.readouterr().out
    assert appels_analyse == [("print('ok')", "exemple.py", "python")]
    assert "Rapport local" in sortie
    assert "aucun commentaire n'a été publié" in sortie


def test_syntaxe_multilangage_utilise_un_parseur_local_sans_shell(monkeypatch):
    from agent import syntaxe

    commande_executee = {}
    monkeypatch.setattr(syntaxe.shutil, "which", lambda outil: outil)

    def simuler_parseur(arguments, **options):
        commande_executee["arguments"] = arguments
        commande_executee["options"] = options
        return type("Resultat", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    monkeypatch.setattr(syntaxe.subprocess, "run", simuler_parseur)
    assert syntaxe.verifier_syntaxe("javascript", "exemple.js", "process.exit(1)") is None
    assert commande_executee["arguments"][1] == "--check"
    assert "shell" not in commande_executee["options"]


def test_pipeline_analyse_tous_les_langages_sans_docker(monkeypatch):
    from agent import pipeline

    monkeypatch.setattr(pipeline, "analyser_blocs", lambda blocs, langage: [])
    monkeypatch.setattr(pipeline, "verifier_syntaxe", lambda langage, nom, code: None)
    exemples = {
        "python": ("exemple.py", "def addition(a, b):\n    return a + b"),
        "javascript": ("exemple.js", "const value = 1;"),
        "java": ("Exemple.java", "public class Exemple {}"),
        "php": ("exemple.php", "<?php\necho 'ok';"),
        "c": ("exemple.c", "#include <stdio.h>\nint main(void) { return 0; }"),
        "cpp": ("exemple.cpp", "#include <iostream>\nint main() { return 0; }"),
    }

    for langage, (nom, code) in exemples.items():
        rapport = pipeline.analyser(code, nom_fichier=nom, langage=langage)
        assert rapport["code_langage"] == langage


def test_historique_epinglage_et_tri(monkeypatch):
    with tempfile.TemporaryDirectory() as dossier:
        chemin = os.path.join(dossier, "historique.db")
        monkeypatch.setattr(historique, "CHEMIN_BASE", chemin)
        identifiant = historique.enregistrer({
            "id": None, "titre": "Analyse", "echanges": [], "epingle": False, "github": {}})
        assert historique.basculer_epingle(identifiant) is True
        conversation = historique.charger(identifiant)
        assert conversation["epingle"] is True
        assert historique.lister()[0]["id"] == identifiant


def test_historique_renomme_a_affichage_les_anciens_titres_generiques(monkeypatch):
    with tempfile.TemporaryDirectory() as dossier:
        monkeypatch.setattr(historique, "CHEMIN_BASE", os.path.join(dossier, "historique.db"))
        identifiant = historique.enregistrer({
            "id": None, "titre": "mon_code.py",
            "echanges": [{"nom_fichier": "mon_code.py", "code_langage": "python",
                          "code": "def verifier_code():\n    pass"}],
            "epingle": False, "github": {},
        })
        assert historique.lister()[0]["titre"] == "Revue de code · Python"
        conversation = historique.charger(identifiant)
        assert conversation["titre"] == "Revue de code · Python"
        assert conversation["echanges"][0]["nom_fichier"] == "mon_code.py"


def test_generation_des_titres_code_et_pull_request():
    assert historique.generer_titre(
        nom_fichier="test_detection_langage_depuis_indice.py",
        langage="python",
    ) == "Détection du langage · Python"
    assert historique.generer_titre(
        nom_fichier="extrait_python.py",
        langage="python",
    ) == "Revue de code · Python"
    assert historique.generer_titre(
        code="value = 1",
        nom_fichier="mon_code.py",
        langage="python",
    ) == "Revue de code · Python"
    assert historique.generer_titre(
        code="def parser_entree(expression):\n    return expression",
        nom_fichier="parser_entree.py",
        langage="python",
    ) == "Traitement des données · Python"
    assert historique.generer_titre(
        code="password = 'secret'",
        nom_fichier="login.php",
        langage="php",
        problemes=[{"titre": "secret codé en dur"}],
    ) == "Correction de l'authentification PHP"
    assert historique.generer_titre(
        code="form.submit()",
        nom_fichier="formulaire.php",
        langage="php",
    ) == "Revue de sécurité d'un formulaire · PHP"
    assert historique.generer_titre(
        pr_numero=24,
        pr_titre="Gestion des utilisateurs",
    ) == "PR #24 — Gestion des utilisateurs"
    assert historique._titre_automatique("", [], {}) == "Revue de code"


def test_renommer_conserve_le_titre_et_les_donnees_apres_une_mise_a_jour(monkeypatch):
    with tempfile.TemporaryDirectory() as dossier:
        monkeypatch.setattr(historique, "CHEMIN_BASE", os.path.join(dossier, "historique.db"))
        echange = {
            "nom_fichier": "extrait_python.py",
            "code_langage": "python",
            "code": "print('ok')",
            "versions": [{"code": "print('avant')", "rapport": {"resume": "ancienne version"}}],
        }
        identifiant = historique.enregistrer({
            "id": None,
            "titre": historique.generer_titre(echange["code"], echange["nom_fichier"], "python"),
            "echanges": [echange],
            "epingle": False,
            "github": {},
        })

        assert historique.renommer(identifiant, "Analyse Python — Authentification")
        conversation = historique.charger(identifiant)
        assert conversation["titre"] == "Analyse Python — Authentification"
        assert conversation["titre_personnalise"] is True
        assert conversation["echanges"] == [echange]

        historique.enregistrer(conversation)
        assert historique.lister()[0]["titre"] == "Analyse Python — Authentification"
        assert historique.charger(identifiant)["echanges"] == [echange]


def test_historique_groupe_par_activite_et_epinglees_en_premier():
    aujourd_hui = date(2026, 12, 10)

    def conversation(identifiant, jour, epingle=False):
        return {
            "id": identifiant,
            "maj": datetime.combine(jour, datetime.min.time()).isoformat(),
            "date": datetime.combine(jour, datetime.min.time()).strftime("%d/%m/%Y %H:%M"),
            "epingle": epingle,
        }

    groupes = historique.grouper_conversations([
        conversation(1, date(2026, 12, 10), epingle=True),
        conversation(2, date(2026, 12, 10)),
        conversation(3, date(2026, 12, 9)),
        conversation(4, date(2026, 12, 6)),
        conversation(5, date(2026, 12, 1)),
    ], aujourd_hui)

    assert [nom for nom, _ in groupes] == [
        "Conversations épinglées", "Aujourd'hui", "Hier", "7 derniers jours", "Plus anciennes",
    ]
    assert [[c["id"] for c in elements] for _, elements in groupes] == [[1], [2], [3], [4], [5]]


def test_date_historique_affiche_le_jour_sans_heure():
    aujourd_hui = date.today()
    maintenant = datetime.combine(aujourd_hui, datetime.min.time()).replace(hour=15, minute=16)
    conversation = {"maj": maintenant.isoformat()}

    assert historique.date_lisible(conversation) == ""
    assert historique.date_lisible({**conversation, "epingle": True}) == "Aujourd'hui"

    date_ancienne = aujourd_hui - timedelta(days=2)
    conversation_ancienne = {"maj": datetime.combine(date_ancienne, datetime.min.time()).isoformat()}
    assert historique.date_lisible(conversation_ancienne) == date_ancienne.strftime("%d/%m/%Y")


def test_migration_base_existante_preserve_les_echanges_et_normalise_les_titres(monkeypatch):
    with tempfile.TemporaryDirectory() as dossier:
        chemin = os.path.join(dossier, "historique.db")
        echanges = [{
            "nom_fichier": "test_detection_langage_depuis_indice.py",
            "code_langage": "python",
            "code": "def detecter_langage():\n    return 'python'",
            "rapport": {"resume": "rapport existant"},
        }]
        with closing(sqlite3.connect(chemin)) as connexion:
            connexion.execute("""
                CREATE TABLE conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    date TEXT NOT NULL,
                    titre TEXT NOT NULL,
                    echanges TEXT NOT NULL,
                    cree TEXT NOT NULL DEFAULT '',
                    maj TEXT NOT NULL DEFAULT '',
                    epingle INTEGER NOT NULL DEFAULT 0,
                    github TEXT NOT NULL DEFAULT ''
                )
            """)
            connexion.execute(
                "INSERT INTO conversations (date, titre, echanges, github) VALUES (?, ?, ?, ?)",
                ("10/12/2026 05:00", echanges[0]["nom_fichier"],
                 json.dumps(echanges), "{}"),
            )
            connexion.commit()

        monkeypatch.setattr(historique, "CHEMIN_BASE", chemin)
        conversations = historique.lister()
        conversation = historique.charger(conversations[0]["id"])
        with closing(sqlite3.connect(chemin)) as connexion:
            colonnes = {colonne[1] for colonne in connexion.execute(
                "PRAGMA table_info(conversations)").fetchall()}

        assert conversations[0]["titre"] == "Détection du langage · Python"
        assert conversation["titre"] == conversations[0]["titre"]
        assert conversation["echanges"] == echanges
        assert "titre_personnalise" in colonnes


def test_interface_ne_cache_plus_la_copie_native_streamlit():
    app_source = (os.path.dirname(os.path.dirname(__file__)) and
                  open(os.path.join(os.path.dirname(os.path.dirname(__file__)), "app.py"),
                       "r", encoding="utf-8").read())
    assert 'button[aria-label="Copy to clipboard"] {display:none' not in app_source
    assert 'st.code(code, language=langage)' in app_source
    assert 'top:.45rem' in app_source


def test_editeur_recopie_le_texte_actuel_sans_code_source_vide():
    app_source = open(os.path.join(
        os.path.dirname(os.path.dirname(__file__)), "app.py"),
        "r", encoding="utf-8").read()
    assert 'code_modifie, f"editor-{rang}"' in app_source
    assert 'afficher_bouton_copier("", f"editor-{rang}"' not in app_source


def test_historique_a_des_marges_specifiques_pour_les_groupes():
    app_source = open(os.path.join(
        os.path.dirname(os.path.dirname(__file__)), "app.py"),
        "r", encoding="utf-8").read()
    assert ".sidebar-section:not(:first-child) {margin-top:.55rem;}" in app_source
    assert ".sidebar-section {margin-bottom:.28rem;" in app_source


def test_regles_detectent_un_exemple_connu_dans_les_six_langages_sans_lancer_le_code():
    from agent.regles import analyser_regles

    cas = {
        "python": ("resultat = eval(expression)", "execution_code"),
        "java": (
            "Runtime.getRuntime().exec(commande);", "injection_commande",
        ),
        "javascript": ("element.innerHTML = valeur;", "xss"),
        "php": ("system($commande);", "injection_commande"),
        "c": ("strcpy(destination, source);", "memoire"),
        "cpp": ("system(commande.c_str());", "injection_commande"),
    }
    for langage, (code, categorie) in cas.items():
        constats = analyser_regles(code, langage)
        assert any(c["categorie"] == categorie for c in constats), langage


def test_regles_n_alertent_pas_sur_un_motif_dangereux_dans_commentaire_ou_chaine():
    from agent.regles import analyser_regles

    exemples = {
        "python": "# eval(expression)\nmessage = 'eval(expression)'",
        "java": '// Runtime.getRuntime().exec(command);\nString note = "exec(command)";',
        "javascript": '// element.innerHTML = value;\nconst note = "element.innerHTML = value";',
        "php": "// system($commande);\n$note = 'system($commande)';",
        "c": '// strcpy(destination, source);\nconst char *note = "strcpy(a, b)";',
        "cpp": '// system(command);\nconst char *note = "system(command)";',
    }
    for langage, code in exemples.items():
        assert analyser_regles(code, langage) == [], langage


def test_depense_controller_detecte_l_ordre_risque_et_propose_methodes_completes():
    from agent.langages import LANGAGES
    from agent.regles import analyser_regles

    code = """<?php
namespace App\\Http\\Controllers\\Admin;
use App\\Models\\Depense;
use Illuminate\\Http\\Request;
use Illuminate\\Support\\Facades\\Storage;

class DepenseController extends Controller
{
    public function update(Request $request, $id)
    {
        $depense = Depense::findOrFail($id);
        $validated = $request->validate([
            'annee_scolaire_id' => 'required|exists:annee_scolaires,id',
            'date' => 'required|date',
            'intitule' => 'required|string|max:255',
            'montant' => 'required|numeric',
            'fichier_pdf' => 'nullable|file|mimes:pdf,jpeg,png,jpg|max:4096',
        ]);
        if ($request->hasFile('fichier_pdf')) {
            if ($depense->fichier_pdf && Storage::disk('public')->exists($depense->fichier_pdf)) {
                Storage::disk('public')->delete($depense->fichier_pdf);
            }
            $validated['fichier_pdf'] = $request->file('fichier_pdf')
                ->store('depenses_pdfs', 'public');
        }
        $depense->update($validated);
        return redirect()->route('depense.index')->with('success', 'Dépense mise à jour.');
    }

    public function destroy($id)
    {
        $depense = Depense::findOrFail($id);
        if ($depense->fichier_pdf && Storage::disk('public')->exists($depense->fichier_pdf)) {
            Storage::disk('public')->delete($depense->fichier_pdf);
        }
        $depense->delete();
        return redirect()->route('depense.index')->with('success', 'Dépense supprimée.');
    }
}
"""
    rapport = fusion.construire_rapport(
        "DepenseController.php", LANGAGES["php"], len(code.splitlines()),
        analyser_regles(code, "php"), True, code_source=code)
    problemes = rapport["problemes"]

    assert rapport["nom_fichier"] == "DepenseController.php"
    assert len(problemes) == 2
    update = next(p for p in problemes if p["methode"] == "update")
    destroy = next(p for p in problemes if p["methode"] == "destroy")
    assert update["categorie"] == "coherence_donnees"
    assert update["solution"] != update["correction"]
    assert "$depense" not in update["solution"]
    assert "pas atomiques" in update["solution"]
    assert update["ligne_debut"] < update["ligne"] < update["ligne_fin"]
    assert "Storage::disk('public')->delete" in update["partie_problematique"]
    assert "fichier_pdf" in update["extrait"]
    assert code.splitlines()[update["ligne"] - 1].strip() == update["partie_problematique"]
    assert update["ligne_debut"] == 9 and update["ligne_fin"] == 28
    assert update["correction"].index("$depense->update($validated)") < update["correction"].index(
        "Storage::disk('public')->delete($ancienFichier)")
    assert "$request" in update["correction"] and "$id" in update["correction"]
    assert "$validated" in update["correction"] and "$ancienFichier" in update["correction"]
    assert "if (!$nouveauFichier)" in update["correction"]
    assert "if (!$depense->update($validated))" in update["correction"]
    assert "report($erreurNettoyage)" in update["correction"]
    assert "peut rester orpheline" in update["correction"]
    assert "Dépense mise à jour." in update["correction"]
    assert "date" in update["correction"] and "montant" in update["correction"]
    assert destroy["categorie"] == "coherence_donnees"
    assert destroy["solution"] != destroy["correction"]
    assert "$depense" not in destroy["solution"]
    assert "orphelin" in destroy["solution"]
    assert code.splitlines()[destroy["ligne"] - 1].strip() == destroy["partie_problematique"]
    assert destroy["ligne_debut"] == 30 and destroy["ligne_fin"] == 38
    assert destroy["correction"].index("$depense->delete()") < destroy["correction"].index(
        "Storage::disk('public')->delete($fichier)")
    assert "$id" in destroy["correction"] and "$fichier" in destroy["correction"]
    assert "le fichier a été conservé" in destroy["correction"]
    assert "il peut rester orphelin" in destroy["correction"]
    assert "Dépense supprimée." in destroy["correction"]

    from unittest.mock import patch

    from agent.pipeline import analyser as analyser_pipeline

    with patch("agent.pipeline.analyser_blocs", return_value=[]):
        rapport_colle = analyser_pipeline(code, langage="php")
        rapport_fichier = analyser_pipeline(
            code, nom_fichier="app/Http/Controllers/DepenseController.php",
            langage="php",
        )
    assert rapport_colle["nom_fichier"] == "DepenseController.php"
    assert rapport_fichier["nom_fichier"] == "app/Http/Controllers/DepenseController.php"
    assert [
        (p["methode"], p["ligne_debut"], p["ligne_fin"])
        for p in rapport_colle["problemes"]
        if p.get("methode")
    ] == [("update", 9, 28), ("destroy", 30, 38)]

    from agent.regles import _methodes_php, _valider_correction_php

    methodes = {
        methode["nom"]: methode
        for methode in _methodes_php(code, ("update", "destroy"))
    }
    for probleme in (update, destroy):
        valide, note = _valider_correction_php(
            probleme["correction"], methodes[probleme["methode"]])
        assert valide
        if note:
            assert "php -l n'est pas disponible" in note

    texte = rapport_texte.en_markdown(rapport)
    assert texte.count("### Code corrigé proposé") == 2
    assert "Correction proposée :" not in texte
    assert "Exemple de code corrigé" not in texte
    assert update["correction"] in texte and destroy["correction"] in texte

    from agent import rapport_pdf

    codes_pdf = []
    code_pdf_original = rapport_pdf._code

    def capturer_code_pdf(contenu, style):
        codes_pdf.append(contenu)
        return code_pdf_original(contenu, style)

    with patch("agent.rapport_pdf._code", side_effect=capturer_code_pdf):
        contenu_pdf = rapport_pdf.generer_pdf(rapport)
    assert contenu_pdf.startswith(b"%PDF")
    assert update["correction"] in codes_pdf
    assert destroy["correction"] in codes_pdf


def test_depense_controller_correct_order_has_no_file_lifecycle_finding():
    from agent.regles import analyser_regles

    code = """<?php
use App\\Models\\Depense;
use Illuminate\\Support\\Facades\\Storage;
class DepenseController extends Controller
{
    public function destroy($id)
    {
        $depense = Depense::findOrFail($id);
        $fichier = $depense->fichier_pdf;
        $depense->delete();
        if ($fichier && Storage::disk('public')->exists($fichier)) {
            Storage::disk('public')->delete($fichier);
        }
    }
}
"""
    assert not any(
        constat["categorie"] == "coherence_donnees"
        for constat in analyser_regles(code, "php")
    )


def test_rapports_texte_pdf_partagent_preuve_categorie_et_plage_de_lignes():
    from agent.rapport_pdf import generer_pdf

    rapport = {
        "nom_fichier": "exemple.py",
        "nb_lignes": 12,
        "date": "2025-01-01",
        "langage": "Python",
        "code_langage": "python",
        "verdict": "Corrections nécessaires",
        "resume": "Un constat statique a été relevé.",
        "points_positifs": [],
        "structure": "",
        "notes_validation": [],
        "optimisations": [],
        "problemes": [{
            "ligne": 7,
            "ligne_debut": 7,
            "ligne_fin": 8,
            "categorie": "execution_code",
            "gravite": "Élevé",
            "titre": "Évaluation dynamique d'une entrée",
            "explication": "La valeur fournie est interprétée comme du code.",
            "cause": "eval() compile et exécute une expression.",
            "risque": "Une entrée non fiable peut déclencher des opérations imprévues.",
            "solution": "Remplacer l'évaluation par un parseur adapté au format attendu.",
            "extrait": "result = eval(user_input)",
            "correction": "result = ast.literal_eval(user_input)",
            "correction_note": "",
            "conseil": "",
        }],
    }

    texte = rapport_texte.en_markdown(rapport)
    pdf = generer_pdf(rapport)

    assert "Catégorie :** Exécution de code arbitraire" in texte
    assert "Localisation :** Lignes 7–8" in texte
    assert "result = eval(user_input)" in texte
    assert "result = ast.literal_eval(user_input)" in texte
    assert "```python" not in texte
    assert pdf.startswith(b"%PDF")


def test_rapports_conservent_exactement_les_corrections_des_six_langages():
    from unittest.mock import patch
    from agent import rapport_pdf

    corrections = {
        "python": 'result = {"token": "$value", "path": r"C:\\tmp"}\n',
        "java": 'String value = "$name";\nSystem.out.println(value);',
        "javascript": 'const value = "$name";\nconsole.log(value);',
        "php": "public function edit($id) {\n    return $this->find($id);\n}",
        "c": 'const char *value = "$name";\nprintf("%s", value);',
        "cpp": 'const std::string value = "${name}";\nstd::cout << value;',
    }
    rapport = {
        "nom_fichier": "exemple.txt",
        "nb_lignes": 2,
        "date": "2025-01-01",
        "langage": "Source",
        "code_langage": "python",
        "verdict": "Améliorations recommandées",
        "resume": "Plusieurs exemples de corrections.",
        "points_positifs": [],
        "structure": "",
        "notes_validation": [],
        "optimisations": [],
        "problemes": [
            {
                "ligne": 1,
                "ligne_debut": 1,
                "ligne_fin": 1,
                "categorie": "execution_code",
                "gravite": "Moyen",
                "titre": f"Correction {langage}",
                "explication": "Exemple de constat pour vérifier le transport du code.",
                "solution": "Conserver exactement les caractères du code généré.",
                "extrait": "source()",
                "correction": correction,
            }
            for langage, correction in corrections.items()
        ],
    }

    texte = rapport_texte.en_markdown(rapport)
    assert texte.count("### Code corrigé proposé") == len(corrections)
    for correction in corrections.values():
        assert rapport_texte._bloc_code(correction) in texte

    codes_pdf = []
    code_pdf_original = rapport_pdf._code

    def capturer_code_pdf(contenu, style):
        codes_pdf.append(contenu)
        return code_pdf_original(contenu, style)

    with patch("agent.rapport_pdf._code", side_effect=capturer_code_pdf):
        pdf = rapport_pdf.generer_pdf(rapport)
    assert pdf.startswith(b"%PDF")
    for correction in corrections.values():
        assert correction in codes_pdf


def test_ancien_rapport_laravel_separe_la_solution_du_code_sans_modifier_l_historique():
    correction = (
        "public function destroy($id)\n"
        "{\n"
        "    $depense = Depense::findOrFail($id);\n"
        "    $depense->delete();\n"
        "}"
    )
    probleme = {
        "ligne": 8,
        "ligne_debut": 4,
        "ligne_fin": 10,
        "categorie": "coherence_donnees",
        "gravite": "Moyen",
        "titre": "Ordre de suppression à risque",
        "explication": "Le fichier est supprimé avant la ligne en base.",
        "cause": "L'ordre des opérations peut laisser un état partiel.",
        "risque": "La dépense peut continuer à référencer un fichier absent.",
        "solution": correction,
        "conseil": correction,
        "correction": correction,
        "correction_note": "",
        "extrait": "$depense->delete();",
        "methode": "destroy",
    }
    rapport = {
        "nom_fichier": "DepenseController.php",
        "nb_lignes": 12,
        "date": "2025-01-01",
        "langage": "PHP",
        "code_langage": "php",
        "verdict": "Améliorations recommandées",
        "resume": "Un constat a été relevé.",
        "points_positifs": [],
        "structure": "",
        "notes_validation": [],
        "optimisations": [],
        "problemes": [probleme],
    }

    prepare = fusion.preparer_rapport_affichage(rapport)
    solution = prepare["problemes"][0]["solution"]
    assert solution != correction
    assert "$depense" not in solution
    assert "pas atomiques" in solution
    assert probleme["solution"] == correction

    markdown = rapport_texte.en_markdown(rapport)
    assert markdown.count("### Code corrigé proposé") == 1
    assert markdown.count(correction) == 1
    assert "Correction proposée :" not in markdown
