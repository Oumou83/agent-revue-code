"""Structures partagées entre les moteurs d'analyse et la génération de rapports."""

from typing import Literal, NotRequired, TypedDict


class Constat(TypedDict):
    source: Literal["regle", "modele"]
    ligne: int | None
    categorie: str
    gravite: str
    titre: str
    explication: str
    correction: str
    solution: NotRequired[str]
    extrait: str
    partie_problematique: NotRequired[str]
    id: NotRequired[str]
    regle: NotRequired[str]
    bloc: NotRequired[tuple[int, int]]
    confiance: NotRequired[float]
    methode: NotRequired[str]
    cause: NotRequired[str]
    risque: NotRequired[str]
    ligne_debut: NotRequired[int]
    ligne_fin: NotRequired[int]
    correction_note: NotRequired[str]


class Probleme(TypedDict):
    ligne: int | None
    categorie: str
    gravite: str
    titre: str
    explication: str
    extrait: str
    probleme: str
    cause: str
    risque: str
    partie: str
    solution: str
    conseil: str
    correction: str
    source: NotRequired[Literal["regle", "modele"]]
    regle: NotRequired[str]
    partie_problematique: NotRequired[str]
    confiance: NotRequired[float]
    correction_note: NotRequired[str]
    methode: NotRequired[str]
    ligne_debut: NotRequired[int]
    ligne_fin: NotRequired[int]


class Optimisation(TypedDict):
    ligne: int | None
    description: str
    suggestion: str


class NoteValidation(TypedDict):
    message: str
    correction: NotRequired[str | None]
    correction_note: NotRequired[str]


class Rapport(TypedDict):
    date: str
    nom_fichier: str
    langage: str
    code_langage: str
    nb_lignes: int
    problemes: list[Probleme]
    optimisations: list[Optimisation]
    resume: str
    verdict: str
    analyse_complete: bool
    structure: NotRequired[str]
    points_positifs: NotRequired[list[str]]
    notes_validation: NotRequired[list[NoteValidation]]
    code_source: NotRequired[str]
