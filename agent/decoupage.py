# decoupage.py
# Découpe intelligente des gros fichiers en blocs, SANS couper les fonctions ni les classes.
#  - Python : on utilise l'arbre syntaxique (module ast) pour connaître le début et la fin
#    de chaque fonction/classe.
#  - Langages à accolades (Java, JavaScript, PHP, C, C++) : on suit la profondeur des
#    accolades { } pour couper seulement entre deux blocs complets.
# Chaque bloc garde ses vrais numéros de ligne, pour que le rapport indique la bonne ligne.

import ast
from dataclasses import dataclass

LIGNES_PAR_BLOC = 300     # taille cible d'un bloc envoyé à l'analyse
MAX_LIGNES = 5000         # taille maximale d'un fichier analysé


@dataclass
class Bloc:
    debut: int    # première ligne (numérotée à partir de 1)
    fin: int      # dernière ligne (incluse)
    texte: str

    def avec_numeros(self):
        """Le texte du bloc avec le numéro de chaque ligne (pour que l'analyse cite la bonne ligne)."""
        lignes = self.texte.splitlines()
        return "\n".join(f"{self.debut + i:>5} | {ligne}" for i, ligne in enumerate(lignes))


def _segments_noeuds(noeuds, debut_min, fin_max):
    """Segments (début, fin) pour une liste de nœuds Python (fonctions, classes, instructions)."""
    segments, precedent_fin = [], debut_min - 1
    for noeud in noeuds:
        debut = noeud.lineno
        if getattr(noeud, "decorator_list", None):
            debut = min(d.lineno for d in noeud.decorator_list)
        debut = min(debut, precedent_fin + 1)          # rattache les lignes vides/commentaires précédents
        fin = getattr(noeud, "end_lineno", noeud.lineno)
        segments.append((debut, fin, noeud))
        precedent_fin = fin
    if segments and segments[-1][1] < fin_max:
        d, _, n = segments[-1]
        segments[-1] = (d, fin_max, n)
    return segments


def _segments_python(lignes, taille):
    """Segments correspondant aux fonctions/classes ; une classe trop grande est coupée
    entre ses méthodes (jamais au milieu d'une méthode, sauf méthode géante)."""
    try:
        arbre = ast.parse("\n".join(lignes))
    except SyntaxError:
        return None
    resultat = []
    for debut, fin, noeud in _segments_noeuds(arbre.body, 1, len(lignes)):
        if fin - debut + 1 <= taille:
            resultat.append((debut, fin))
        elif isinstance(noeud, ast.ClassDef) and noeud.body:
            sous = _segments_noeuds(noeud.body, debut, fin)
            sous[0] = (debut, sous[0][1], sous[0][2])  # l'en-tête de la classe va avec la 1re méthode
            for d, f, _ in sous:
                resultat.extend(_fenetres(d, f, taille) if f - d + 1 > taille else [(d, f)])
        else:
            resultat.extend(_fenetres(debut, fin, taille))
    return resultat or [(1, len(lignes))]


def _profondeurs(lignes):
    """Profondeur des accolades au DÉBUT de chaque ligne (en ignorant chaînes et commentaires simples)."""
    profondeurs, profondeur = [], 0
    for ligne in lignes:
        profondeurs.append(profondeur)
        dans_chaine = None
        i = 0
        while i < len(ligne):
            c = ligne[i]
            if dans_chaine:
                if c == "\\":
                    i += 1
                elif c == dans_chaine:
                    dans_chaine = None
            elif c in "\"'`":
                dans_chaine = c
            elif ligne.startswith("//", i):
                break
            elif c == "{":
                profondeur += 1
            elif c == "}":
                profondeur = max(0, profondeur - 1)
            i += 1
    profondeurs.append(profondeur)
    return profondeurs


def _segments_accolades(lignes, niveau, debut, fin):
    """Coupe les lignes [debut, fin] aux endroits où la profondeur revient à `niveau`."""
    profondeurs = _profondeurs(lignes)
    segments, courant = [], debut
    for n in range(debut, fin + 1):
        # la ligne n se termine à la profondeur `niveau` : on peut couper après elle
        if profondeurs[n] <= niveau and profondeurs[n - 1] > niveau:
            segments.append((courant, n))
            courant = n + 1
    if courant <= fin:
        segments.append((courant, fin))
    return segments


def _fenetres(debut, fin, taille):
    return [(d, min(d + taille - 1, fin)) for d in range(debut, fin + 1, taille)]


def _regrouper(segments, taille):
    """Regroupe des segments consécutifs tant que le bloc reste sous la taille cible."""
    blocs, debut_bloc, fin_bloc = [], None, None
    for debut, fin in segments:
        if debut_bloc is None:
            debut_bloc, fin_bloc = debut, fin
        elif fin - debut_bloc + 1 <= taille:
            fin_bloc = fin
        else:
            blocs.append((debut_bloc, fin_bloc))
            debut_bloc, fin_bloc = debut, fin
    if debut_bloc is not None:
        blocs.append((debut_bloc, fin_bloc))
    return blocs


def decouper(code, langage, taille=LIGNES_PAR_BLOC):
    """Découpe le code en blocs d'environ `taille` lignes sans couper les fonctions/classes."""
    lignes = code.splitlines()
    if not lignes:
        return []
    total = len(lignes)
    if total <= taille:
        return [Bloc(1, total, code)]

    if langage == "python":
        segments = _segments_python(lignes, taille) or _fenetres(1, total, taille)
    else:
        segments = []
        for debut, fin in _segments_accolades(lignes, 0, 1, total):
            if fin - debut + 1 <= taille:
                segments.append((debut, fin))
                continue
            # bloc trop gros (ex. : une classe entière) : on coupe entre ses méthodes (niveau 1)
            for d, f in _segments_accolades(lignes, 1, debut, fin):
                segments.extend(_fenetres(d, f, taille) if f - d + 1 > taille else [(d, f)])

    return [Bloc(d, f, "\n".join(lignes[d - 1:f])) for d, f in _regrouper(segments, taille)]
