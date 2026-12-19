# rapport_pdf.py
# Export du rapport unique en PDF professionnel (bibliothèque reportlab).

import io
import textwrap
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from agent.fusion import (
    bilan_final, categorie_libelle, position_probleme, preparer_rapport_affichage,
)

COULEURS = {"Critique": colors.HexColor("#B71C1C"), "Élevé": colors.HexColor("#E65100"),
            "Moyen": colors.HexColor("#F9A825"), "Faible": colors.HexColor("#2E7D32")}
BLEU = colors.HexColor("#1F3A5F")
GRIS = colors.HexColor("#F3F4F6")


def _propre(texte):
    """Garde les caractères affichables par la police PDF standard (accents compris)."""
    texte = str(texte or "")
    return texte.encode("cp1252", errors="ignore").decode("cp1252")


def _p(texte, style):
    return Paragraph(escape(_propre(texte)).replace("\n", "<br/>"), style)


def _code(texte, style):
    lignes = []
    for ligne in _propre(texte).splitlines():
        lignes += textwrap.wrap(ligne, 95, subsequent_indent="    ", drop_whitespace=False) or [""]
    contenu = "<br/>".join(escape(l).replace(" ", "&nbsp;") for l in lignes)
    tableau = Table([[Paragraph(contenu, style)]], colWidths=[17 * cm])
    tableau.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), GRIS),
                                 ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#D1D5DB")),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 4),
                                 ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return tableau


def _pied(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.grey)
    canvas.drawString(2 * cm, 1.2 * cm, "Rapport de revue de code - généré automatiquement")
    canvas.drawRightString(19 * cm, 1.2 * cm, f"Page {doc.page}")
    canvas.restoreState()


def generer_pdf(rapport):
    """Retourne le contenu du PDF (bytes) pour le rapport donné."""
    tampon = io.BytesIO()
    doc = SimpleDocTemplate(tampon, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                            topMargin=1.8 * cm, bottomMargin=2 * cm, title="Rapport de revue de code")
    base = getSampleStyleSheet()
    s_titre = ParagraphStyle("titre", parent=base["Title"], fontSize=18, textColor=BLEU, alignment=TA_LEFT, spaceAfter=6)
    s_h2 = ParagraphStyle("h2", parent=base["Heading2"], fontSize=13, textColor=BLEU, spaceBefore=12, spaceAfter=6)
    s_texte = ParagraphStyle("texte", parent=base["BodyText"], fontSize=10, leading=14)
    s_petit = ParagraphStyle("petit", parent=s_texte, fontSize=8.5, textColor=colors.HexColor("#4B5563"))
    s_code = ParagraphStyle("code", fontName="Courier", fontSize=8, leading=10)
    s_badge = ParagraphStyle("badge", parent=s_texte, fontSize=9, textColor=colors.white, fontName="Helvetica-Bold")

    r = preparer_rapport_affichage(rapport, rapport.get("code_source"))
    elements = [_p("Rapport de revue de code", s_titre)]

    infos = [["Fichier", r["nom_fichier"]], ["Langage", r["langage"]], ["Date de l'analyse", r["date"]],
             ["Nombre de lignes", str(r["nb_lignes"])], ["Verdict", r["verdict"]]]
    t = Table([[_p(a, s_texte), _p(b, s_texte)] for a, b in infos], colWidths=[4.5 * cm, 12.5 * cm])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, -1), GRIS), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D1D5DB")),
                           ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    elements += [t, Spacer(1, 8)]

    elements.append(_p("Résumé général", s_h2))
    elements.append(_p(r["resume"], s_texte))
    if r.get("constats_masques"):
        elements.append(_p(
            f"{r['constats_masques']} constat(s) masqué(s) par les axes sélectionnés. "
            "Le résumé reprend l'analyse complète; le bilan final reflète les constats affichés.",
            s_petit,
        ))
    if r.get("points_positifs"):
        elements.append(_p("Points positifs observés", s_h2))
        elements.extend(_p(f"- {point}", s_texte) for point in r["points_positifs"])
    if r.get("structure"):
        elements.append(_p("Repères structurels du source", s_h2))
        elements.append(_p(r["structure"], s_texte))
    for note in r.get("notes_validation", []):
        elements.append(_p("Validation à compléter", s_h2))
        elements.append(_p(note["message"], s_texte))
        if note.get("correction"):
            elements += [_p("Exemple de commande :", s_petit), _code(note["correction"], s_code)]
        if note.get("correction_note"):
            elements.append(_p(note["correction_note"], s_texte))

    elements.append(_p("Problèmes détectés", s_h2))
    if not r["problemes"]:
        message = (
            "Aucun constat dans les axes sélectionnés."
            if r.get("constats_masques")
            else "Aucun constat confirmé n'a été relevé par les contrôles exécutés."
        )
        elements.append(_p(message, s_texte))
    for i, p in enumerate(r["problemes"], start=1):
        position = position_probleme(p)
        details = "<br/>".join(
            escape(_propre(texte))
            for texte in (
                f"{i}. {p['titre']}",
                f"Catégorie : {categorie_libelle(p['categorie'])}",
                f"Fichier : {r['nom_fichier']}",
                f"Localisation : {position}",
            )
        )
        entete = Table([[_p(p["gravite"], s_badge), Paragraph(details, s_texte)]],
                       colWidths=[2.3 * cm, 14.7 * cm])
        entete.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, 0), COULEURS.get(p["gravite"], BLEU)),
                                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("FONTNAME", (1, 0), (1, 0), "Helvetica-Bold")]))
        bloc = [entete, Spacer(1, 3)]
        if p.get("extrait"):
            bloc += [_p("Code concerné :", s_petit), _code(p["extrait"], s_code), Spacer(1, 3)]
        bloc += [_p(p["explication"], s_texte), Spacer(1, 3)]
        if p.get("cause"):
            bloc += [_p("Cause technique :", s_petit), _p(p["cause"], s_texte), Spacer(1, 3)]
        if p.get("risque"):
            bloc += [_p("Risque potentiel :", s_petit), _p(p["risque"], s_texte), Spacer(1, 3)]
        if p.get("correction"):
            bloc.append(_p("Code corrigé proposé", s_petit))
            explication_correction = p.get("solution") or p.get("conseil")
            if explication_correction:
                bloc.append(_p(explication_correction, s_texte))
            bloc.append(_code(p["correction"], s_code))
        elif p.get("solution") or p.get("conseil"):
            bloc += [
                _p("Correction recommandée :", s_petit),
                _p(p.get("solution") or p["conseil"], s_texte),
            ]
        if p.get("correction_note"):
            bloc.append(_p(p["correction_note"], s_texte))
        elements += [KeepTogether(bloc), Spacer(1, 10)]

    if r.get("optimisations"):
        elements.append(_p("Optimisations proposées", s_h2))
        for o in r["optimisations"]:
            ligne = f" (ligne {o['ligne']})" if o.get("ligne") else ""
            elements.append(_p(f"- {o['description']}{ligne}", s_texte))
            if o.get("suggestion"):
                elements += [_code(o["suggestion"], s_code), Spacer(1, 4)]

    elements.append(_p("Bilan final", s_h2))
    elements.append(_p(bilan_final(r), s_texte))
    elements += [Spacer(1, 14), _p("L'agent propose des corrections : il ne modifie jamais le code original.", s_petit)]
    doc.build(elements, onFirstPage=_pied, onLaterPages=_pied)
    return tampon.getvalue()


def generer_pdf_revue_pr(revue):
    """Construit un PDF consolidé avec la couverture et les résultats de chaque fichier de PR."""
    tampon = io.BytesIO()
    depot = revue.get("depot") or "Dépôt GitHub"
    numero = revue.get("numero") or "?"
    doc = SimpleDocTemplate(
        tampon,
        pagesize=A4,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=1.8 * cm,
        bottomMargin=2 * cm,
        title=f"Revue de Pull Request {depot} #{numero}",
    )
    base = getSampleStyleSheet()
    s_titre = ParagraphStyle(
        "titre_pr", parent=base["Title"], fontSize=18, textColor=BLEU,
        alignment=TA_LEFT, spaceAfter=8)
    s_h2 = ParagraphStyle(
        "h2_pr", parent=base["Heading2"], fontSize=13, textColor=BLEU,
        spaceBefore=12, spaceAfter=6)
    s_h3 = ParagraphStyle(
        "h3_pr", parent=base["Heading3"], fontSize=10, textColor=BLEU,
        spaceBefore=8, spaceAfter=4)
    s_texte = ParagraphStyle("texte_pr", parent=base["BodyText"], fontSize=9, leading=12)
    s_petit = ParagraphStyle(
        "petit_pr", parent=s_texte, fontSize=8, textColor=colors.HexColor("#4B5563"))
    s_code = ParagraphStyle("code_pr", fontName="Courier", fontSize=7.5, leading=9)

    elements = [_p("Rapport consolidé de Pull Request", s_titre)]
    infos = [
        ("Dépôt", depot),
        ("Pull Request", f"PR #{numero} · {revue.get('titre') or 'Sans titre'}"),
        ("État / auteur", f"{revue.get('etat') or 'inconnu'} · @{revue.get('auteur') or 'inconnu'}"),
        ("Branches", f"{revue.get('branche_base') or 'inconnue'} ← {revue.get('branche_tete') or 'inconnue'}"),
        ("URL", revue.get("url") or "Non disponible"),
    ]
    table = Table(
        [[_p(cle, s_petit), _p(valeur, s_texte)] for cle, valeur in infos],
        colWidths=[3.5 * cm, 13.5 * cm],
    )
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), GRIS),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D1D5DB")),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    elements += [table, Spacer(1, 8)]

    bilan = revue.get("bilan_fichiers") or {}
    elements.append(_p("Couverture de l'analyse", s_h2))
    couvertures = (
        ("Fichiers modifiés", bilan.get("fichiers_declares", revue.get("fichiers_modifies", 0))),
        ("Fichiers récupérés", bilan.get("fichiers_recuperes", len(revue.get("fichiers", [])))),
        ("Fichiers analysés", bilan.get("fichiers_analyses", 0)),
        ("Ignorés", bilan.get("fichiers_ignores", 0)),
        ("Indisponibles", bilan.get("fichiers_indisponibles", 0)),
        ("Non récupérés", bilan.get("fichiers_non_recuperes", 0)),
    )
    couverture = Table(
        [[_p(cle, s_petit), _p(valeur, s_texte)] for cle, valeur in couvertures],
        colWidths=[6 * cm, 11 * cm],
    )
    couverture.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D1D5DB")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    elements.append(couverture)
    if not revue.get("analyse_complete", bilan.get("analyse_complete", False)):
        elements.append(_p(
            "Revue partielle : certains fichiers n'ont pas été analysés ou récupérés. "
            "Les raisons sont précisées dans la liste des fichiers.", s_petit))
    if revue.get("note_couverture"):
        elements.append(_p(revue["note_couverture"], s_petit))
    if revue.get("erreur"):
        elements.append(_p(f"Erreur de récupération : {revue['erreur']}", s_petit))
    if revue.get("description"):
        elements.append(_p("Description de la PR", s_h2))
        elements.append(_p(revue["description"], s_texte))

    fichiers = revue.get("fichiers", [])
    elements.append(_p(f"Fichiers modifiés · {len(fichiers)} récupéré(s)", s_h2))
    if not fichiers:
        elements.append(_p("Aucun fichier n'a été récupéré.", s_texte))
    for fichier in fichiers:
        nom = fichier.get("nom") or "Fichier sans nom"
        statut = fichier.get("statut") or "modifié"
        compte = f"+{fichier.get('ajouts', 0)} / −{fichier.get('suppressions', 0)}"
        elements.append(_p(f"{nom} · {statut} · {compte}", s_h3))
        rapport = fichier.get("rapport")
        if not rapport:
            raison = (
                fichier.get("motif_non_analyse")
                or fichier.get("erreur")
                or "Aucune analyse automatique n'est disponible."
            )
            elements.append(_p(f"Non analysé : {raison}", s_petit))
            continue

        r = preparer_rapport_affichage(rapport, rapport.get("code_source"))
        elements.append(_p(
            f"Langage : {r.get('langage') or fichier.get('langage') or 'inconnu'} · "
            f"Verdict : {r.get('verdict') or 'non disponible'}",
            s_petit,
        ))
        if r.get("constats_masques"):
            elements.append(_p(
                f"{r['constats_masques']} constat(s) masqué(s) par les axes sélectionnés.",
                s_petit,
            ))
        if r.get("resume"):
            elements.append(_p(r["resume"], s_texte))
        problemes = r.get("problemes", [])
        if not problemes:
            elements.append(_p(
                "Aucun constat confirmé n'a été relevé par les contrôles exécutés.", s_petit))
        for index, probleme in enumerate(problemes, start=1):
            position = position_probleme(probleme)
            elements.append(_p(
                f"{index}. {probleme.get('titre', 'Constat')} · "
                f"{probleme.get('gravite', 'inconnue')} · {position}",
                s_texte,
            ))
            for label, cle in (
                ("Explication", "explication"),
                ("Cause technique", "cause"),
                ("Risque", "risque"),
                ("Solution", "solution"),
            ):
                if probleme.get(cle):
                    elements.append(_p(f"{label} : {probleme[cle]}", s_petit))
            if probleme.get("extrait"):
                elements += [_p("Code concerné :", s_petit), _code(probleme["extrait"], s_code)]
            if probleme.get("correction"):
                elements += [
                    _p("Correction proposée :", s_petit),
                    _code(probleme["correction"], s_code),
                ]
            if probleme.get("correction_note"):
                elements.append(_p(probleme["correction_note"], s_petit))
        elements.append(Spacer(1, 6))

    elements += [
        Spacer(1, 10),
        _p("Les corrections sont des propositions; aucun fichier GitHub n'a été modifié.", s_petit),
    ]
    doc.build(elements, onFirstPage=_pied, onLaterPages=_pied)
    return tampon.getvalue()
