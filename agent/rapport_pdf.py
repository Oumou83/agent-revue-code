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
        elements.append(_p("Aucun constat confirmé n'a été relevé par les contrôles exécutés.", s_texte))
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
