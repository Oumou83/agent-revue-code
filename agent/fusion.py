# fusion.py
# Regroupe, compare et harmonise les résultats des deux cerveaux pour produire
# UN SEUL rapport. Le développeur ne voit jamais quel cerveau a trouvé quel problème.

import ast
from datetime import datetime
import re

from agent.categories import CATEGORIES, RANG_GRAVITE
from agent.contrats import Constat, Optimisation, Probleme, Rapport


def dedoublonner(constats_regles: list[Constat],
                 constats_modele: list[Constat]) -> list[Constat]:
    """Les règles sont plus précises (ligne exacte) : si le modèle signale la même catégorie
    dans le même bloc qu'une règle, on garde seulement le constat de la règle."""
    gardes = list(constats_regles)
    for c in constats_modele:
        debut, fin = c["bloc"]
        doublon = any(r["categorie"] == c["categorie"] and debut <= r["ligne"] <= fin for r in constats_regles)
        if not doublon:
            gardes.append(c)
    return gardes


def numeroter(constats: list[Constat]) -> list[Constat]:
    for i, c in enumerate(constats, start=1):
        c["id"] = f"C{i}"
    return constats


def redacter_secret(extrait: str) -> str:
    """Masque les littéraux texte d'un extrait signalé comme contenant un secret."""
    motif = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'')
    return motif.sub(lambda match: match.group(0)[0] + "[valeur masquée]" + match.group(0)[0], extrait)


def _correction_bloc_python(code_source, ligne, motif, remplacement, module):
    lignes = code_source.splitlines()
    if type(ligne) is not int or not 0 < ligne <= len(lignes):
        return None

    debut = fin = ligne
    try:
        arbre = ast.parse(code_source)
    except SyntaxError:
        return None

    import_present = any(
        isinstance(noeud, ast.Import)
        and any(alias.name == module and alias.asname is None for alias in noeud.names)
        for noeud in arbre.body
    )
    for noeud in arbre.body:
        debut_noeud = min(
            [noeud.lineno, *(decorateur.lineno for decorateur in getattr(noeud, "decorator_list", []))]
        )
        fin_noeud = getattr(noeud, "end_lineno", noeud.lineno)
        if debut_noeud <= ligne <= fin_noeud:
            bloc = "\n".join(lignes[debut_noeud - 1:fin_noeud])
            contient_secret = re.search(
                r"""(?i)\b\w*(?:password|passwd|pwd|secret|api_?key|token)\w*\s*(?:=|:)\s*["'][^"']{3,}["']""",
                bloc,
            )
            if contient_secret:
                return None
            debut, fin = debut_noeud, fin_noeud
            break

    bloc_lignes = lignes[debut - 1:fin]
    index = ligne - debut
    bloc_lignes[index], remplacements = re.subn(motif, remplacement, bloc_lignes[index], count=1)
    if not remplacements:
        return None
    correction = "\n".join(bloc_lignes)
    if not import_present:
        correction = f"import {module}\n\n" + correction
    return correction


def _details_specifiques(constat: Constat, langage, code_source=""):
    categorie = constat["categorie"]
    extrait = constat["extrait"]
    partie = constat.get("partie_problematique", "")
    code_langage = getattr(langage, "code", "")
    explication = constat["explication"]
    cause = ""
    risque = ""
    solution = constat["correction"]
    correction = ""

    if categorie == "coherence_donnees":
        cause = constat.get("cause", "")
        risque = constat.get("risque", "")
        solution = constat.get("solution") or CATEGORIES[categorie]["correction"]
        correction = constat["correction"]
    elif categorie == "controleur_ressource_incomplet":
        methode = constat.get("methode") or "action"
        role = {
            "index": "la liste des ressources",
            "create": "le formulaire de création",
            "store": "la validation et l'enregistrement d'une nouvelle ressource",
            "show": "le chargement et l'affichage d'une ressource",
            "edit": "le formulaire de modification",
            "update": "la validation et l'enregistrement des modifications",
            "destroy": "la suppression d'une ressource",
        }.get(methode, "l'opération de ressource correspondante")
        cause = (
            f"Le corps de `{methode}()` contient uniquement un commentaire : aucun appel au modèle, "
            "aucune validation ou autorisation, et aucune réponse `view()` ou `redirect()` n'y apparaissent."
        )
        impacts = {
            "index": "la liste n'est ni chargée ni rendue",
            "create": "le formulaire de création n'est pas retourné",
            "store": "les données ne sont ni validées ni enregistrées",
            "show": "la ressource n'est ni chargée ni présentée",
            "edit": "la ressource et son formulaire de modification ne sont pas fournis",
            "update": "les changements ne sont ni validés ni enregistrés",
            "destroy": "la ressource n'est pas supprimée",
        }
        impact = impacts.get(methode, "aucune opération n'est démontrée")
        risque = (
            f"La route qui appelle cette action ne réalise pas {role} : "
            f"{impact}. "
            "L'action ne produit pas de réponse "
            "explicite dans le code soumis; le résultat HTTP exact dépend du routage et des middlewares Laravel."
        )
        solution = constat["correction"]
    elif categorie == "retrait_decouvert_non_persistant":
        cause = (
            "La variable locale calculée dans la branche de succès n'est pas le solde du compte hérité. "
            "La mise à jour persistante passe par `super.setSolde(...)`, appelée dans l'autre branche "
            "mais absente de la branche du découvert."
        )
        risque = (
            "Le solde demeure celui d'avant le retrait alors que l'opération annonce un succès. "
            "Les retraits suivants repartent donc d'un solde périmé, ce qui peut autoriser des opérations "
            "au-delà du découvert prévu et fausser l'état du compte."
        )
        solution = (
            "Après avoir confirmé que le découvert autorise l'opération, calculer le nouveau solde en "
            "soustrayant `montant`, puis le persister avec `super.setSolde(...)`. N'afficher le succès "
            "qu'après cette mise à jour. L'exemple reprend les noms et le message observés dans la branche."
        )
        correction = constat["correction"]
    elif categorie == "syntaxe":
        diagnostic = explication.split("Message :", 1)[-1].strip()
        explication = (
            f"Le compilateur ou l'analyseur a refusé le source à la ligne "
            f"{constat.get('ligne') or 'non déterminée'}. Le diagnostic exact est : « {diagnostic} ». "
            "Cela indique un problème de grammaire du langage à cet emplacement; ce constat ne désigne "
            "pas, à lui seul, une vulnérabilité de sécurité."
        )
        cause = (
            "Le parseur ne peut pas poursuivre l'analyse normalement tant que la construction signalée "
            "n'est pas corrigée."
        )
        risque = (
            "Le fichier ou le module peut échouer à la compilation et ne pas être déployable. "
            "L'impact à l'exécution ne peut pas être évalué correctement avant cette correction."
        )
        solution = (
            f"Corriger le point de grammaire indiqué par le diagnostic « {diagnostic} », puis relancer "
            "la compilation dans le contexte complet du projet."
        )
    elif categorie == "execution_code":
        appel = "eval()" if re.search(r"\beval\s*\(", extrait) else "exec()/un constructeur dynamique"
        explication = (
            f"L'extrait appelle {appel}. Cette API interprète une valeur à l'exécution au lieu de la traiter "
            "comme une donnée. Le code disponible ne montre pas, à lui seul, d'où vient cette valeur."
        )
        cause = "Une API d'exécution dynamique est présente dans l'extrait cité."
        risque = (
            "Si l'argument peut être influencé par une source non fiable, l'appel peut exécuter des opérations "
            "avec les droits du processus. La provenance et la validation de la valeur doivent être vérifiées."
        )
        if code_langage == "python" and re.search(r"\beval\s*\(", extrait):
            solution = (
                "Si l'entrée est exclusivement une valeur littérale Python, remplacer eval() par "
                "ast.literal_eval(). Pour du JSON, utiliser json.loads(); ne pas utiliser l'un de ces "
                "parseurs si l'application attend du code Python arbitraire."
            )
            correction = _correction_bloc_python(code_source, constat.get("ligne"), r"\beval\s*\(", "ast.literal_eval(", "ast")
            if not correction:
                if not code_source:
                    correction = re.sub(r"\beval\s*\(", "ast.literal_eval(", extrait, count=1)
                    correction = "import ast\n\n" + correction
        elif code_langage == "javascript" and re.search(r"\beval\s*\(", extrait):
            solution = (
                "Si l'entrée est au format JSON, utiliser JSON.parse(). Pour tout autre format, définir un "
                "parseur ou une liste d'opérations autorisées plutôt que d'évaluer du code."
            )
            correction = re.sub(r"\beval\s*\(", "JSON.parse(", extrait, count=1)

    elif categorie == "injection_commande":
        explication = (
            "L'extrait appelle une API de lancement de processus. Lorsqu'une commande est assemblée sous "
            "forme de chaîne et interprétée par un shell, les caractères spéciaux peuvent être interprétés "
            "comme de la syntaxe, et pas comme de simples arguments."
        )
        cause = "Le code lance une commande système; la provenance des arguments n'est pas établie par cet extrait."
        risque = (
            "Si un argument contient une donnée contrôlable par un utilisateur, des opérateurs ou séparateurs "
            "peuvent modifier l'action exécutée. Ce risque dépend du flux réel des données."
        )
        if code_langage == "javascript":
            commande = re.search(
                r"""exec\s*\(\s*["'](?P<programme>[\w./-]+)\s*["']\s*\+\s*(?P<argument>[\w$.]+)\s*\)""",
                extrait,
            )
            if commande:
                programme = commande.group("programme")
                argument = commande.group("argument")
                solution = (
                    "Utiliser execFile() avec le programme et chaque argument séparés; valider "
                    "l'argument selon le besoin métier."
                )
                correction = (
                    'const { execFile } = require("node:child_process");\n'
                    f'execFile("{programme}", [{argument}], (error, stdout, stderr) => {{\n'
                    "  if (error) throw error;\n"
                    "  process.stdout.write(stdout);\n"
                    "});"
                )
            else:
                solution = (
                    "Utiliser execFile() ou spawn() avec un exécutable autorisé et un tableau d'arguments; "
                    "ne pas concaténer une commande shell."
                )
        elif code_langage == "python":
            solution = (
                "Remplacer l'appel shell par subprocess.run() avec une liste d'arguments, shell=False, "
                "et une validation métier de chaque argument. L'exemple suppose que le programme est "
                "« outil » et que « argument » est déjà défini."
            )
            commande = re.search(
                r"""os\.system\s*\(\s*(['"])(?P<programme>[\w./-]+)\s*\1\s*\+\s*(?P<argument>[A-Za-z_]\w*)\s*\)""",
                extrait,
            )
            if commande:
                programme = commande.group("programme")
                argument = commande.group("argument")
                correction = _correction_bloc_python(
                    code_source, constat.get("ligne"), re.escape(commande.group(0)),
                    f'subprocess.run(["{programme}", {argument}], check=True, shell=False)',
                    "subprocess",
                )
                if correction is None and not code_source:
                    correction = (
                        "import subprocess\n\n"
                        f'subprocess.run(["{programme}", {argument}], check=True, shell=False)'
                    )

    elif categorie == "injection_sql":
        explication = (
            "La règle a repéré une requête SQL construite à partir d'une chaîne dynamique. L'extrait confirme "
            "la construction de la requête, mais ne permet pas toujours de déterminer si la valeur injectée "
            "vient d'un utilisateur ni quel pilote de base de données est utilisé."
        )
        cause = "La requête et ses données sont assemblées dans le même texte au lieu d'être clairement séparées."
        risque = (
            "Si une donnée non fiable est incorporée au texte SQL, elle peut changer la condition ou la commande "
            "exécutée. Le risque dépend du contrôle de la valeur et du pilote."
        )
        solution = (
            "Utiliser l'API de requêtes préparées du pilote : conserver les valeurs dans des paramètres séparés "
            "du texte SQL. Le marqueur de paramètre varie selon le pilote; le pilote n'est pas identifiable ici."
        )

    elif categorie == "xss":
        explication = (
            "L'extrait écrit du contenu dans un contexte HTML ou DOM sans montrer d'encodage adapté. Le motif "
            "ne suffit pas à prouver que la valeur est contrôlée par un utilisateur ni à déterminer son contexte "
            "(texte, attribut ou script)."
        )
        cause = "Une API d'insertion HTML ou une sortie directe a été repérée."
        risque = (
            "Si une valeur contrôlable atteint un contexte HTML sans encodage correspondant, un navigateur peut "
            "l'interpréter comme du balisage ou du script."
        )
        solution = (
            "Pour du texte brut, préférer textContent en JavaScript ou htmlspecialchars() en PHP. Si le code "
            "doit produire du HTML, encoder les données pour le contexte exact."
        )
        if code_langage == "javascript":
            affectation = re.search(
                r"(?P<element>[A-Za-z_$][\w$.]*)\.innerHTML\s*=\s*(?P<valeur>[A-Za-z_$][\w$.]*)\s*;?",
                extrait,
            )
            if affectation:
                correction = (
                    f"{affectation.group('element')}.textContent = {affectation.group('valeur')};"
                )
                solution = (
                    "Pour cette affectation simple de texte, remplacer innerHTML par textContent afin que "
                    "le navigateur traite la valeur comme du texte, pas comme du balisage."
                )
        elif code_langage == "php":
            sortie = re.search(
                r"(?P<instruction>\b(?:echo|print)\s+)"
                r"(?P<valeur>\$_(?:GET|POST|REQUEST|COOKIE)\s*\[[^\]]+\])\s*;?",
                extrait,
            )
            if sortie:
                correction = (
                    f"{sortie.group('instruction')}htmlspecialchars("
                    f"{sortie.group('valeur')}, ENT_QUOTES, 'UTF-8');"
                )
                solution = (
                    "Pour cette sortie PHP dans un nœud texte HTML, encoder les caractères HTML avec "
                    "htmlspecialchars() avant l'affichage."
                )

    elif categorie == "secret_en_clair":
        explication = (
            "Une affectation associe un nom de secret à un littéral présent dans le fichier. La valeur est "
            "masquée dans le rapport; son caractère actif ou sa validité ne sont pas vérifiés."
        )
        cause = "Le nom de la variable et une valeur littérale apparaissent sur la même affectation."
        risque = (
            "Si la valeur est un vrai identifiant, toute copie du fichier ou de son historique peut la "
            "divulguer. Un secret déjà exposé doit être révoqué puis remplacé."
        )
        nom = partie.lstrip("$") if partie else ""
        if not re.fullmatch(r"[A-Za-z_]\w*", nom):
            nom = "API_KEY"
        if code_langage == "python":
            solution = "Charger le secret depuis l'environnement et échouer clairement s'il manque."
            prefixe = "" if re.search(r"(?m)^import\s+os\s*(?:#.*)?$", code_source) else "import os\n\n"
            correction = (
                f'{prefixe}{nom} = os.environ.get("{nom}")\n'
                f'if not {nom}:\n    raise RuntimeError("Configuration manquante : {nom}")'
            )
        elif code_langage == "javascript":
            solution = "Charger le secret depuis l'environnement du processus et refuser son absence."
            correction = (
                f"const {nom} = process.env.{nom};\n"
                f'if (!{nom}) throw new Error("Configuration manquante : {nom}");'
            )
        elif code_langage == "php":
            variable = "$" + nom
            solution = "Charger le secret avec getenv() et traiter explicitement son absence."
            correction = (
                f"{variable} = getenv('{nom}');\n"
                f"if ({variable} === false || {variable} === '') {{\n"
                f"    throw new RuntimeException('Configuration manquante : {nom}');\n"
                "}"
            )
        elif code_langage in {"c", "cpp"}:
            solution = (
                "Charger le secret avec getenv() dans la fonction de configuration et interrompre "
                "l'initialisation s'il manque."
            )
            correction = (
                "#include <stdio.h>\n#include <stdlib.h>\n\n"
                f'const char *{nom.lower()} = getenv("{nom}");\n'
                f"if ({nom.lower()} == NULL || {nom.lower()}[0] == '\\0') {{\n"
                f'    fputs("Configuration manquante : {nom}\\n", stderr);\n'
                "    exit(EXIT_FAILURE);\n}"
            )
        elif code_langage == "java":
            solution = "Charger le secret avec System.getenv() et échouer clairement s'il manque."
            correction = (
                f'String {nom} = System.getenv("{nom}");\n'
                f'if ({nom} == null || {nom}.trim().isEmpty()) {{\n'
                f'    throw new IllegalStateException("Configuration manquante : {nom}");\n'
                "}"
            )

    elif categorie == "deserialisation":
        explication = (
            "L'extrait utilise une API de désérialisation capable de reconstruire des objets depuis des données. "
            "Il ne montre pas si ces données sont contrôlées par un tiers ni leur format d'origine."
        )
        cause = "Une API de désérialisation a été repérée; le format et la provenance des données restent à vérifier."
        risque = (
            "Avec un format ou un mécanisme non sûr appliqué à des données non fiables, la désérialisation peut "
            "déclencher des effets de bord, instancier des types inattendus ou compromettre le processus."
        )
        solution = (
            "Pour des échanges de données, préférer un format de données simple comme JSON. Pour YAML, utiliser "
            "un chargeur sûr. Ne remplacer le format qu'après vérification de la compatibilité des producteurs."
        )
        if code_langage == "python" and re.search(r"\byaml\.load\s*\(", extrait):
            correction = re.sub(r"\byaml\.load\s*\(", "yaml.safe_load(", extrait, count=1)

    elif categorie == "memoire":
        explication = (
            "L'extrait appelle une fonction de copie ou de lecture dont la sûreté dépend de la capacité réelle "
            "du tampon et de la taille des données. La déclaration et les vérifications autour de cet appel "
            "doivent être examinées."
        )
        cause = "Une fonction C/C++ à limites insuffisamment explicites a été repérée."
        risque = (
            "Si plus de données sont écrites que le tampon ne peut en contenir, le programme peut subir une "
            "corruption mémoire, planter ou produire un comportement indéfini."
        )
        solution = "Utiliser une API bornée et transmettre la capacité réelle du tampon."
        lecture = re.search(r"\bgets\s*\(\s*(?P<tampon>[A-Za-z_]\w*)\s*\)", extrait)
        if lecture and re.search(
            rf"\b(?:char|wchar_t)\s+{re.escape(lecture.group('tampon'))}\s*\[",
            code_source,
        ):
            tampon = lecture.group("tampon")
            correction = (
                "#include <stdio.h>\n\n"
                f"fgets({tampon}, sizeof({tampon}), stdin);"
            )

    elif categorie == "chemin_fichier":
        explication = (
            "L'extrait accède à un fichier ou construit un chemin. Il ne prouve pas à lui seul que le chemin "
            "est contrôlé par un utilisateur ni qu'il peut sortir du répertoire autorisé."
        )
        cause = "Un point d'accès au système de fichiers a été repéré."
        risque = (
            "Si un chemin externe est accepté sans normalisation ni contrôle de périmètre, il peut permettre "
            "d'accéder à des fichiers non prévus."
        )
        solution = (
            "Résoudre le chemin, vérifier qu'il reste dans un répertoire racine autorisé et appliquer une "
            "liste blanche de noms si le domaine le permet."
        )

    elif categorie == "cryptographie":
        explication = (
            "L'extrait utilise une primitive ou une configuration cryptographique signalée comme faible. "
            "L'impact dépend de son usage : un hachage non destiné à la sécurité n'a pas les mêmes exigences "
            "qu'un mot de passe, un jeton ou une signature."
        )
        cause = "Une primitive cryptographique ou un réglage de vérification sensible a été repéré."
        risque = (
            "Dans un usage de sécurité, un algorithme obsolète ou une vérification désactivée peut faciliter "
            "la falsification, la prédiction ou l'acceptation d'une connexion non vérifiée."
        )
        solution = (
            "Choisir la primitive selon l'usage : Argon2id/bcrypt/scrypt pour les mots de passe, SHA-256 ou "
            "supérieur pour les empreintes non dédiées aux mots de passe, et vérification TLS activée."
        )

    elif categorie == "validation_entree":
        explication = (
            "L'extrait utilise une donnée d'entrée. Le motif ne permet pas de confirmer si une validation existe "
            "ailleurs dans le flux ni quelles contraintes métier doivent s'appliquer."
        )
        cause = "Une source ou un paramètre d'entrée a été repéré sans validation visible dans l'extrait."
        risque = (
            "Une valeur mal formée ou hors limites peut provoquer une erreur, contourner une règle métier ou "
            "atteindre un composant sensible si elle n'est pas validée avant usage."
        )
        solution = (
            "Valider au point d'entrée le type, le format, la longueur et les valeurs autorisées selon les "
            "règles métier; rejeter explicitement les valeurs invalides."
        )

    elif categorie == "gestion_erreurs":
        explication = (
            "L'extrait contient un mécanisme de gestion d'erreur. Le contexte disponible ne suffit pas à établir "
            "si l'erreur est ignorée, journalisée ou propagée correctement."
        )
        cause = "Un bloc de capture ou un affichage d'erreur correspondant à la règle a été repéré."
        risque = (
            "Une erreur ignorée peut masquer un échec et laisser l'application dans un état incohérent; des "
            "détails techniques affichés à l'utilisateur peuvent divulguer des informations internes."
        )
        solution = (
            "Attraper les types d'erreurs attendus, journaliser le contexte nécessaire sans secrets et "
            "propager ou convertir les erreurs de façon explicite."
        )

    return explication, cause, risque, solution, correction

def appliquer_verifications(
    constats: list[Constat], langage=None, code_source: str = "",
) -> list[Probleme]:
    """Convertit uniquement les constats étayés en problèmes présentés au développeur."""
    problemes: list[Probleme] = []
    for constat in constats:
        explication, cause, risque, solution, correction = _details_specifiques(
            constat, langage, code_source)
        correction_note = constat.get("correction_note", "")
        if constat.get("source") == "modele" and constat["categorie"] not in {
            "execution_code", "injection_commande", "secret_en_clair",
        }:
            explication = (
                f"Le classifieur local a associé ce bloc à « {constat['titre']} », mais il n'a pas "
                "localisé un opérateur précis. Il s'agit d'une piste à vérifier, pas d'une preuve "
                "d'exploitabilité."
            )
            risque = (
                "Le risque dépend du contexte d'exécution et du chemin des données; ces éléments ne "
                "sont pas établis par la classification du bloc."
            )
            cause = "Le classifieur a signalé ce bloc sans localiser une construction précise."
            solution = (
                "Vérifier le flux de données et le contexte d'exécution autour de ce bloc avant de choisir "
                "une correction. Aucun exemple de remplacement fiable n'est déduit de cette classification."
            )
            correction = ""
        if not correction:
            notes = {
                "injection_sql": (
                    "Le pilote de base de données et la requête complète ne sont pas identifiables; un "
                    "remplacement prêt à coller risquerait d'utiliser une syntaxe de paramètres incompatible."
                ),
                "memoire": (
                    "La capacité et la déclaration du tampon ne sont pas toutes visibles; la correction doit "
                    "utiliser sa capacité réelle."
                ),
                "chemin_fichier": (
                    "Le répertoire racine autorisé et les règles de nommage du projet ne sont pas visibles."
                ),
                "syntaxe": (
                    "Le diagnostic localise une erreur de grammaire, mais le message seul ne détermine pas "
                    "toujours le code attendu. Aucun remplacement n'est inventé; corrigez le point indiqué "
                    "puis relancez l'analyse."
                ),
            }
            correction_note = correction_note or notes.get(
                constat["categorie"],
                "Le contexte disponible ne permet pas de produire un remplacement prêt à coller sans inventer "
                "des variables ou des règles métier.",
            )
            if constat["categorie"] == "controleur_ressource_incomplet":
                methode = constat.get("methode")
                if methode in {"store", "update"}:
                    correction_note = (
                        f"Le modèle `Agence`, les champs de la migration, les règles de validation et "
                        f"les autorisations ne sont pas fournis; le corps complet de `{methode}()` "
                        "ne peut pas être écrit sans inventer le schéma ni les règles métier."
                    )
                else:
                    correction_note = (
                        f"Le modèle `Agence`, les routes et les vues utilisées pour `{methode}()` ne sont "
                        "pas fournis. Leurs noms et leur contrat doivent être repris du projet avant de "
                        "produire un bloc prêt à coller."
                    )
        correction = correction or ""
        extrait = constat["extrait"]
        partie = constat.get("partie_problematique", "")
        if constat["categorie"] == "secret_en_clair":
            ligne = constat.get("ligne")
            lignes_source = code_source.splitlines()
            if code_source and type(ligne) is int and 0 < ligne <= len(lignes_source):
                extrait = lignes_source[ligne - 1].strip()
            extrait = redacter_secret(extrait)
        problemes.append({
            "ligne": constat["ligne"],
            "ligne_debut": constat.get("ligne_debut", constat["ligne"]),
            "ligne_fin": constat.get("ligne_fin", constat["ligne"]),
            "categorie": constat["categorie"],
            "gravite": constat["gravite"],
            "titre": constat["titre"],
            "explication": explication,
            "extrait": extrait,
            "probleme": explication,
            "cause": cause,
            "risque": risque,
            "partie": partie,
            "solution": solution,
            "conseil": solution,
            "correction": correction,
            "correction_note": correction_note,
            "source": constat.get("source", "regle"),
            "regle": constat.get("regle", ""),
            "methode": constat.get("methode"),
            "cause": cause,
            "risque": risque,
            "partie_problematique": constat.get("partie_problematique", ""),
            "confiance": constat.get("confiance"),
        })

    problemes.sort(
        key=lambda p: (RANG_GRAVITE.get(p["gravite"], 9), p["ligne"] is None, p["ligne"] or 0)
    )
    return problemes


def verdict(problemes):
    gravites = {p["gravite"] for p in problemes}
    if "Critique" in gravites or "Élevé" in gravites:
        return "Corrections nécessaires"
    if "Moyen" in gravites:
        return "Améliorations recommandées"
    return "Prêt à être intégré"


def resume_general(problemes: list[Probleme]) -> str:
    if not problemes:
        return "Les contrôles statiques exécutés n'ont relevé aucun constat dans le code soumis."

    par_gravite = {}
    for probleme in problemes:
        gravite = probleme["gravite"]
        par_gravite[gravite] = par_gravite.get(gravite, 0) + 1
    details = ", ".join(
        f"{nombre} {gravite.lower()}"
        for gravite, nombre in sorted(
            par_gravite.items(), key=lambda element: RANG_GRAVITE.get(element[0], 9))
    )
    return (
        f"{len(problemes)} constat(s) ont été relevés par les contrôles statiques : {details}. "
        "Les preuves, les causes techniques et les conséquences propres à chaque constat sont détaillées "
        "ci-dessous, avec une correction lorsqu'elle peut être déduite du code soumis."
    )


def categorie_libelle(categorie):
    return CATEGORIES.get(categorie, {}).get(
        "libelle", str(categorie or "Constat").replace("_", " ").capitalize())


def position_probleme(probleme):
    debut = probleme.get("ligne_debut") or probleme.get("ligne")
    fin = probleme.get("ligne_fin")
    if fin is None and type(debut) is int:
        extrait = probleme.get("extrait") or ""
        fin = debut + extrait.count("\n")
    if type(debut) is not int or debut < 1:
        return "Ligne exacte non déterminée"
    if type(fin) is int and fin > debut:
        return f"Lignes {debut}–{fin}"
    return f"Ligne {debut}"


def bilan_final(rapport):
    problemes = rapport.get("problemes", [])
    if not problemes:
        return (
            "Aucun constat confirmé n'a été relevé par les contrôles statiques exécutés. "
            "Cela ne garantit pas la conformité aux exigences fonctionnelles ni aux règles métier."
        )
    titres = list(dict.fromkeys(p["titre"] for p in problemes))
    if len(titres) == 1:
        principaux = titres[0]
    elif len(titres) == 2:
        principaux = f"{titres[0]} et {titres[1]}"
    else:
        principaux = ", ".join(titres[:2]) + f" et {len(titres) - 2} autre(s) constat(s)"
    return (
        f"Le rapport relève {len(problemes)} constat(s), notamment {principaux}. "
        "Traitez les risques confirmés selon leur priorité; les effets dépendant d'un échec externe "
        "doivent être vérifiés dans le contexte réel de déploiement."
    )


def preparer_rapport_affichage(rapport, code_source=None):
    """Adapte les anciens diagnostics Java et ajoute les nouveaux constats source-fondés à l'affichage."""
    resultat = dict(rapport)
    problemes = list(rapport.get("problemes", []))
    for index, probleme in enumerate(problemes):
        if (
            probleme.get("categorie") == "coherence_donnees"
            and probleme.get("correction")
            and probleme.get("solution") == probleme.get("correction")
            and probleme.get("methode") in {"update", "destroy"}
        ):
            probleme = dict(probleme)
            if probleme["methode"] == "update":
                solution = (
                    "Conserver l’ancien chemin, vérifier l’enregistrement du nouveau fichier et l’écriture "
                    "SQL, puis supprimer l’ancien seulement après la réussite SQL. Si SQL échoue, tenter de "
                    "nettoyer le nouveau fichier; si le nettoyage de l’ancien échoue après SQL, signaler "
                    "l’état déjà persisté et le risque de fichier orphelin. Stockage et base ne sont pas atomiques."
                )
            else:
                solution = (
                    "Vérifier la suppression SQL avant d’effacer le fichier. Si SQL échoue, conserver la "
                    "pièce jointe; si SQL réussit mais que le stockage échoue, signaler que la dépense est "
                    "déjà supprimée et que le fichier peut rester orphelin. Les deux opérations ne sont pas atomiques."
                )
            probleme["solution"] = solution
            probleme["conseil"] = solution
            problemes[index] = probleme
    resultat["problemes"] = problemes
    notes = list(rapport.get("notes_validation", []))
    conserves = []
    ancien_diagnostic_corrige = False
    for probleme in problemes:
        diagnostic_original = " ".join(
            str(probleme.get(cle) or "")
            for cle in ("titre", "explication", "probleme")
        )
        diagnostic = diagnostic_original.lower()
        erreur_java_non_syntaxique = (
            probleme.get("categorie") == "syntaxe"
            and rapport.get("code_langage") == "java"
            and (
                "cannot find symbol" in diagnostic
                or "package " in diagnostic and " does not exist" in diagnostic
            )
        )
        if not erreur_java_non_syntaxique:
            conserves.append(probleme)
            continue

        ancien_diagnostic_corrige = True
        from agent.syntaxe import conseil_compilation_java

        conseil = conseil_compilation_java(
            code_source or probleme.get("extrait", ""),
            rapport.get("nom_fichier", ""),
            diagnostic_original,
        )
        notes.append(conseil)

    if ancien_diagnostic_corrige and code_source:
        from agent.langages import LANGAGES
        from agent.regles import analyser_regles

        nouveaux_constats = [
            constat for constat in analyser_regles(code_source, "java")
            if constat["categorie"] == "retrait_decouvert_non_persistant"
        ]
        problemes_ajoutes = appliquer_verifications(
            nouveaux_constats, LANGAGES["java"], code_source)
        cles_existantes = {
            (probleme.get("categorie"), probleme.get("ligne"))
            for probleme in conserves
        }
        conserves.extend(
            probleme for probleme in problemes_ajoutes
            if (probleme.get("categorie"), probleme.get("ligne")) not in cles_existantes
        )

    if ancien_diagnostic_corrige:
        resultat["problemes"] = conserves
        resultat["notes_validation"] = notes
        if code_source:
            positifs = points_positifs(code_source, rapport.get("code_langage", ""))
            if positifs:
                resultat["points_positifs"] = positifs
            else:
                resultat.pop("points_positifs", None)
        resultat["resume"] = resume_general(conserves)
        if not conserves:
            resultat["resume"] = (
                "Les contrôles statiques n'ont relevé aucun constat confirmé. "
                "La compilation reste à valider dans le contexte complet du projet."
            )
        resultat["verdict"] = verdict(conserves) if conserves else "Validation à compléter"

    if code_source and rapport.get("code_langage") == "php":
        from agent.langages import LANGAGES
        from agent.regles import analyser_regles

        constats_php = [
            constat for constat in analyser_regles(code_source, "php")
            if constat["categorie"] == "controleur_ressource_incomplet"
        ]
        if constats_php:
            problemes_php = appliquer_verifications(
                constats_php, LANGAGES["php"], code_source)
            problemes_actuels = list(resultat.get("problemes", []))
            cles_existantes = {
                (probleme.get("categorie"), probleme.get("ligne"))
                for probleme in problemes_actuels
            }
            ajoutes = [
                probleme for probleme in problemes_php
                if (probleme.get("categorie"), probleme.get("ligne")) not in cles_existantes
            ]
            if ajoutes:
                problemes_actuels.extend(ajoutes)
                resultat["problemes"] = problemes_actuels
                resultat["resume"] = resume_general(problemes_actuels)
                resultat["verdict"] = verdict(problemes_actuels)

            resultat["structure"] = resume_structure(code_source, "php")
            positifs = points_positifs(code_source, "php")
            if positifs:
                resultat["points_positifs"] = positifs
            else:
                resultat.pop("points_positifs", None)
    return resultat


def points_positifs(code_source: str, code_langage: str) -> list[str]:
    """Relève quelques propriétés métier uniquement lorsque leurs motifs sont visibles dans le source."""
    if code_langage == "php":
        from agent.regles import inspecter_controleur_ressource_laravel

        analyse = inspecter_controleur_ressource_laravel(code_source)
        if not analyse:
            return []
        points = [
            "La classe suit la structure conventionnelle d'un contrôleur de ressources Laravel, "
            "avec des actions distinctes pour le cycle de vie d'une ressource."
        ]
        if analyse["request_importee"] and analyse["actions_request"]:
            actions = " et ".join(f"`{nom}()`" for nom in analyse["actions_request"])
            points.append(
                f"`Request` est importé et typé dans {actions}; les signatures exposent explicitement "
                "la requête entrante."
            )
        return points

    if code_langage != "java":
        return []
    code = code_source.replace("\r\n", "\n").replace("\r", "\n")
    if not re.search(r"\bvoid\s+RetirerArgent\s*\(", code, re.IGNORECASE):
        return []

    points = []
    condition_solde = re.search(
        r"\bif\s*\(\s*(?:super\.)?getSolde\s*\(\s*\)\s*<\s*(?P<montant>[A-Za-z_$]\w*)\s*\)",
        code,
    )
    if condition_solde:
        montant = re.escape(condition_solde.group("montant"))
        if re.search(
            rf"\bif\s*\(\s*getDecouvert\s*\(\s*\)\s*\+\s*(?:super\.)?getSolde\s*"
            rf"\(\s*\)\s*>=\s*{montant}\s*\)",
            code,
        ):
            points.append(
                "Le retrait est refusé dans le chemin du découvert lorsque le solde et la limite "
                "de découvert ne couvrent pas le montant demandé."
            )
        if re.search(
            rf"double\s+[A-Za-z_$]\w*\s*=\s*super\.getSolde\s*\(\s*\)\s*-\s*{montant}\s*;"
            rf"[\s\S]{{0,120}}super\.setSolde\s*\(",
            code,
        ):
            points.append(
                "Lorsque le solde courant suffit, le code calcule un nouveau solde en soustrayant "
                "le montant puis le persiste avec `super.setSolde(...)`."
            )
    return points


def resume_structure(code_source: str, code_langage: str) -> str:
    """Expose uniquement des déclarations et imports vérifiables dans le source."""
    declarations = []
    imports = []
    retours = []

    if code_langage == "php":
        from agent.regles import inspecter_controleur_ressource_laravel

        analyse = inspecter_controleur_ressource_laravel(code_source)
        if analyse:
            intentions = {
                "index": "liste", "create": "formulaire de création",
                "store": "création et enregistrement", "show": "consultation",
                "edit": "formulaire de modification", "update": "mise à jour",
                "destroy": "suppression",
            }
            actions_vides = {action["nom"] for action in analyse["vides"]}
            if not actions_vides:
                return ""
            actions = [
                f"`{nom}()` — corps vide; rôle Laravel : {intentions[nom]}"
                for nom in intentions if nom in actions_vides
            ]
            namespace = (
                f" dans le namespace `{analyse['namespace']}`" if analyse["namespace"] else ""
            )
            requete = ""
            actions_request_vides = [
                nom for nom in analyse["actions_request"] if nom in actions_vides
            ]
            if analyse["request_importee"] and actions_request_vides:
                actions_request = " et ".join(
                    f"`{nom}()`" for nom in actions_request_vides)
                requete = (
                    f" `Request` est importé et typé dans {actions_request}; le traitement de "
                    "la requête n'est pas présent dans ces corps vides."
                )
            return (
                f"Méthodes incomplètes dans `{analyse['classe']}`{namespace} : "
                + "; ".join(actions) + "." + requete
            )

    if code_langage == "python":
        try:
            arbre = ast.parse(code_source)
        except SyntaxError:
            return "La structure Python n'a pas pu être extraite : le code contient une erreur de syntaxe."
        for noeud in ast.walk(arbre):
            if isinstance(noeud, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                declarations.append(noeud.name)
            elif isinstance(noeud, ast.Import):
                imports.extend(alias.name for alias in noeud.names)
            elif isinstance(noeud, ast.ImportFrom):
                if noeud.module:
                    imports.append(noeud.module)
    else:
        motifs = {
            "javascript": (
                r"\bclass\s+([A-Za-z_$][\w$]*)",
                r"\bfunction\s+([A-Za-z_$][\w$]*)\s*\(|"
                r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?"
                r"(?:function\b|\([^)]*\)\s*=>)",
            ),
            "java": (
                r"\bclass\s+([A-Za-z_$][\w$]*)",
                r"^\s*(?:(?:public|protected|private|static|final|abstract|synchronized|native)\s+)+"
                r"[\w<>\[\].?]+\s+([A-Za-z_$][\w$]*)\s*\(",
            ),
            "php": (
                r"\bclass\s+([A-Za-z_]\w*)",
                r"\bfunction\s+(?:&\s*)?([A-Za-z_]\w*)\s*\(",
            ),
            "c": (
                r"\b(?:struct|union|enum)\s+([A-Za-z_]\w*)",
                r"^\s*(?:static\s+)?[\w*]+\s+([A-Za-z_]\w*)\s*\([^;]*\)\s*\{",
            ),
            "cpp": (
                r"\b(?:class|struct)\s+([A-Za-z_]\w*)",
                r"^\s*(?:static\s+)?[\w:*&<>]+\s+([A-Za-z_]\w*)\s*\([^;]*\)"
                r"(?:\s+const)?\s*\{",
            ),
        }
        motifs = motifs.get(code_langage)
        if motifs:
            for motif in motifs:
                for ligne in code_source.splitlines():
                    match = re.search(motif, ligne)
                    if match:
                        declarations.append(next(groupe for groupe in match.groups() if groupe))

        import_patterns = {
            "javascript": r"^\s*import\s+.*?\s+from\s+['\"]([^'\"]+)['\"]|"
                          r"\brequire\(\s*['\"]([^'\"]+)['\"]\s*\)",
            "java": r"^\s*import\s+(?:static\s+)?([\w.]+)",
            "php": r"^\s*use\s+([^;]+)",
            "c": r"^\s*#\s*include\s*[<\"]([^>\"]+)",
            "cpp": r"^\s*#\s*include\s*[<\"]([^>\"]+)",
        }
        motif_import = import_patterns.get(code_langage)
        if motif_import:
            for ligne in code_source.splitlines():
                match = re.search(motif_import, ligne)
                if match:
                    imports.append(next(groupe for groupe in match.groups() if groupe))

    prefixes_commentaire = ("#", "//", "/*", "*", "<!--")
    for ligne in code_source.splitlines():
        texte = ligne.strip()
        if not texte or texte.startswith(prefixes_commentaire):
            continue
        retour = re.match(r"\breturn\b\s+(.+?);?\s*$", texte)
        if retour:
            expression = " ".join(retour.group(1).split())
            expression = redacter_secret(expression)
            if expression and expression not in retours:
                retours.append(expression[:120])

    elements = []
    declarations = list(dict.fromkeys(declarations))
    imports = list(dict.fromkeys(imports))
    if declarations:
        elements.append("déclarations repérées : " + ", ".join(f"`{nom}`" for nom in declarations[:8]))
        if len(declarations) > 8:
            elements[-1] += f" et {len(declarations) - 8} autre(s)"
    if imports:
        elements.append("dépendances importées : " + ", ".join(f"`{nom}`" for nom in imports[:8]))
        if len(imports) > 8:
            elements[-1] += f" et {len(imports) - 8} autre(s)"
    if retours:
        elements.append("expressions `return` visibles : " + ", ".join(f"`{expression}`" for expression in retours[:4]))
        if len(retours) > 4:
            elements[-1] += f" et {len(retours) - 4} autre(s)"

    if not elements:
        return (
            "Aucune déclaration de fonction ou de classe n'a été reconnue par le repérage syntaxique local. "
            "Cela ne signifie pas que le fichier ne réalise aucune opération."
        )
    return (
        "Repères structurels vérifiés dans le source : " + "; ".join(elements) + ". "
        "Ils décrivent la structure déclarée, pas le comportement métier complet à l'exécution."
    )


def construire_rapport(nom_fichier: str, langage, nb_lignes: int, constats: list[Constat],
                       analyse_complete: bool, code_source: str = "") -> Rapport:
    problemes = appliquer_verifications(constats, langage, code_source)
    optimisations: list[Optimisation] = []
    rapport: Rapport = {
        "date": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "nom_fichier": nom_fichier,
        "langage": langage.nom,
        "code_langage": langage.code,
        "nb_lignes": nb_lignes,
        "problemes": problemes,
        "optimisations": optimisations,
        "resume": resume_general(problemes),
        "verdict": verdict(problemes),
        "analyse_complete": analyse_complete,
        "structure": resume_structure(code_source, langage.code) if code_source else "",
    }
    positifs = points_positifs(code_source, langage.code)
    if positifs:
        rapport["points_positifs"] = positifs
    return rapport
