import json
import os
import sqlite3
import tempfile
from contextlib import closing
from datetime import date, datetime, timedelta

from agent import fusion, historique, rapport_texte
from agent.github_client import analyser_reference_pr
from agent.langages import deduire_nom, detecter_langage


def test_detection_langage_depuis_indice():
    assert detecter_langage("const nombre = 1;\nconsole.log(nombre);", "snippet.txt") == "javascript"
    assert detecter_langage("def addition(a, b):\n    return a + b", None) == "python"
    assert detecter_langage("print('ok')") == "python"
    assert detecter_langage("value = 1") is None
    assert deduire_nom("python", "def test_detection_langage_depuis_indice():\n    pass") == (
        "test_detection_langage_depuis_indice.py")
    assert deduire_nom("python", "print('ok')") == "extrait_python.py"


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


def test_analyse_pr_trop_volumineuse_s_arrete_avant_de_charger_les_fichiers(monkeypatch):
    from agent import github_review

    monkeypatch.setattr(github_review.github_client, "analyser_reference_pr",
                        lambda reference: ("org/repo", 12))
    monkeypatch.setattr(github_review.github_client, "recuperer_pull_request", lambda depot, numero: {
        "title": "Mise à jour massive", "changed_files": 12169,
        "user": {"login": "dev"}, "base": {"ref": "main"}, "head": {"ref": "feature"},
    })

    def chargement_interdit(depot, numero):
        raise AssertionError("Les fichiers d'une PR hors limite ne doivent pas être récupérés.")

    monkeypatch.setattr(
        github_review.github_client, "recuperer_fichiers_modifies", chargement_interdit)
    revue = github_review.analyser_pull_request("org/repo#12")
    assert revue["fichiers"] == []
    assert revue["fichiers_modifies"] == 12169
    assert "limite d'analyse locale" in revue["erreur"]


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
    try:
        github_client.recuperer_fichiers_modifies("org/repo", 12)
    except ValueError as erreur:
        assert "dépasse la limite" in str(erreur)
    else:
        raise AssertionError("La pagination a continué au-delà de la limite.")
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
    assert revue["fichiers"][0]["diff"] == "@@ -1 +1 @@"
    assert revue["fichiers"][1]["langage"] is None


def test_rapport_ne_contient_aucune_donnee_de_tests():
    rapport = fusion.construire_rapport(
        "exemple.py", type("Langage", (), {"nom": "Python", "code": "python"})(),
        3, [], False)
    assert "tests" not in rapport
    assert "compteurs" not in rapport
    assert rapport["resume"] == "Aucun problème n'a été détecté par les contrôles exécutés."
    texte = rapport_texte.en_markdown(rapport)
    assert "Les tests du projet ne sont pas exécutés" in texte


def test_pipeline_signale_une_erreur_de_syntaxe_python(monkeypatch):
    from agent import pipeline

    monkeypatch.setattr(pipeline, "analyser_blocs", lambda blocs, langage: [])
    rapport = pipeline.analyser("def cassée(:\n    pass", nom_fichier="exemple.py", langage="python")
    assert rapport["problemes"][0]["titre"] == "Erreur de syntaxe"
    assert rapport["analyse_complete"] is True


def test_pipeline_demande_un_langage_pour_un_extrait_ambiguous():
    from agent.pipeline import LangageNonReconnu, analyser

    try:
        analyser("value = 1", nom_fichier="snippet.txt")
    except LangageNonReconnu as erreur:
        assert "Sélectionnez-le manuellement" in str(erreur)
    else:
        raise AssertionError("A language-ambiguous snippet must request a manual selection.")


def test_modele_existant_est_compatible_avec_scikit_learn_sans_avertissement(monkeypatch):
    import warnings

    import sklearn
    from sklearn.exceptions import InconsistentVersionWarning

    from agent import detecteur

    monkeypatch.setattr(detecteur, "_cache", {})
    with warnings.catch_warnings():
        warnings.simplefilter("error", InconsistentVersionWarning)
        paquet = detecteur.charger_modele()
    assert paquet["sklearn"] == sklearn.__version__


def test_detecteur_refuse_un_modele_serialize_avec_une_autre_version(monkeypatch):
    from agent import detecteur

    monkeypatch.setattr(detecteur, "_cache", {})
    monkeypatch.setattr(detecteur.sklearn, "__version__", "1.10.0")
    monkeypatch.setattr(
        detecteur.joblib, "load", lambda chemin: {"pipeline": object(), "sklearn": "1.9.1"})
    try:
        detecteur.charger_modele()
    except RuntimeError as erreur:
        assert "sérialisé avec scikit-learn 1.9.1" in str(erreur)
    else:
        raise AssertionError("Un modèle scikit-learn incompatible a été accepté.")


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
    assert rapport["resume"] == "Aucun problème n'a été détecté par les contrôles exécutés."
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
        lambda depot, numero: [{"filename": str(fichier), "status": "modified"}])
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
        assert historique.lister()[0]["titre"] == "Nouvelle analyse Python"
        conversation = historique.charger(identifiant)
        assert conversation["titre"] == "Nouvelle analyse Python"
        assert conversation["echanges"][0]["nom_fichier"] == "mon_code.py"


def test_generation_des_titres_code_et_pull_request():
    assert historique.generer_titre(
        nom_fichier="test_detection_langage_depuis_indice.py",
        langage="python",
    ) == "Analyse Python — Détection du langage"
    assert historique.generer_titre(
        nom_fichier="extrait_python.py",
        langage="python",
    ) == "Analyse Python — extrait_python.py"
    assert historique.generer_titre(
        code="value = 1",
        nom_fichier="mon_code.py",
        langage="python",
    ) == "Nouvelle analyse Python"
    assert historique.generer_titre(
        pr_numero=24,
        pr_titre="Gestion des utilisateurs",
    ) == "PR #24 — Gestion des utilisateurs"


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

        assert conversations[0]["titre"] == "Analyse Python — Détection du langage"
        assert conversation["titre"] == conversations[0]["titre"]
        assert conversation["echanges"] == echanges
        assert "titre_personnalise" in colonnes
