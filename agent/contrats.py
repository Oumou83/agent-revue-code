"""Structures partagées entre les moteurs d'analyse et la génération de rapports."""

from typing import Literal, NotRequired, TypedDict


class Constat(TypedDict):
    source: Literal["regle", "modele"]
    ligne: int
    categorie: str
    gravite: str
    titre: str
    explication: str
    correction: str
    extrait: str
    id: NotRequired[str]
    regle: NotRequired[str]
    bloc: NotRequired[tuple[int, int]]
    confiance: NotRequired[float]


class Probleme(TypedDict):
    ligne: int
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


class Optimisation(TypedDict):
    ligne: int | None
    description: str
    suggestion: str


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
