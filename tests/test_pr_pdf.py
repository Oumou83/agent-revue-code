from unittest.mock import patch

from agent import rapport_pdf


def test_pdf_de_pr_regroupe_metadonnees_fichiers_constats_et_corrections():
    rapport = {
        "nom_fichier": "src/auth.py",
        "langage": "Python",
        "code_langage": "python",
        "date": "19/12/2026 05:00",
        "nb_lignes": 4,
        "constats_masques": 1,
        "verdict": "Corrections nécessaires",
        "resume": "Un constat a été relevé.",
        "points_positifs": [],
        "structure": "",
        "notes_validation": [],
        "optimisations": [],
        "problemes": [{
            "ligne": 2,
            "ligne_debut": 2,
            "ligne_fin": 2,
            "categorie": "execution_code",
            "gravite": "Élevé",
            "titre": "Évaluation dynamique",
            "explication": "Une entrée non fiable est interprétée comme du code.",
            "cause": "eval() exécute la chaîne reçue.",
            "risque": "Une entrée hostile peut lancer des opérations non prévues.",
            "solution": "Utiliser un parseur de données adapté.",
            "extrait": "result = eval(value)",
            "correction": "result = ast.literal_eval(value)",
            "correction_note": "",
        }],
    }
    revue = {
        "depot": "org/repo",
        "numero": 17,
        "url": "https://github.com/org/repo/pull/17",
        "titre": "Valider les entrées",
        "etat": "open",
        "auteur": "dev",
        "branche_base": "main",
        "branche_tete": "fix/input",
        "description": "Sécurise le traitement des entrées.",
        "fichiers_modifies": 2,
        "fichiers": [
            {
                "nom": "src/auth.py",
                "statut": "modified",
                "ajouts": 2,
                "suppressions": 1,
                "langage": "Python",
                "rapport": rapport,
            },
            {
                "nom": "README.md",
                "statut": "modified",
                "ajouts": 1,
                "suppressions": 0,
                "langage": None,
                "rapport": None,
                "motif_non_analyse": "Type de fichier non pris en charge.",
            },
        ],
        "bilan_fichiers": {
            "fichiers_declares": 2,
            "fichiers_recuperes": 2,
            "fichiers_analyses": 1,
            "fichiers_ignores": 1,
            "fichiers_indisponibles": 0,
            "fichiers_non_recuperes": 0,
            "analyse_complete": False,
        },
        "analyse_complete": False,
    }
    texte = []
    codes = []
    p_original = rapport_pdf._p
    code_original = rapport_pdf._code

    def capturer_texte(contenu, style):
        texte.append(str(contenu))
        return p_original(contenu, style)

    def capturer_code(contenu, style):
        codes.append(contenu)
        return code_original(contenu, style)

    with patch("agent.rapport_pdf._p", side_effect=capturer_texte), patch(
        "agent.rapport_pdf._code", side_effect=capturer_code
    ):
        pdf = rapport_pdf.generer_pdf_revue_pr(revue)

    assert pdf.startswith(b"%PDF")
    valeurs_attendues = (
        "org/repo",
        "PR #17",
        "Valider les entrées",
        "main",
        "fix/input",
        "src/auth.py",
        "README.md",
        "Évaluation dynamique",
        "Une entrée non fiable est interprétée comme du code.",
        "Revue partielle",
        "1 constat(s) masqué(s) par les axes sélectionnés.",
    )
    manquants = [
        valeur for valeur in valeurs_attendues
        if not any(valeur in element for element in texte)
    ]
    assert not manquants
    assert any("ast.literal_eval(value)" in code for code in codes)
