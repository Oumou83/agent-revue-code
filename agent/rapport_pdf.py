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
    for ligne in _propre(texte).strip().splitlines():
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

    r = rapport
    elements = [_p("Rapport de revue de code", s_titre)]

    infos = [["Fichier", r["nom_fichier"]], ["Langage", r["langage"]], ["Date de l'analyse", r["date"]],
             ["Nombre de lignes", str(r["nb_lignes"])], ["Verdict", r["verdict"]]]
    t = Table([[_p(a, s_texte), _p(b, s_texte)] for a, b in infos], colWidths=[4.5 * cm, 12.5 * cm])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, -1), GRIS), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D1D5DB")),
                           ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    elements += [t, Spacer(1, 8)]

    elements.append(_p("Résumé général", s_h2))
    elements.append(_p(r["resume"], s_texte))
    compteurs = r.get("compteurs", {})
    ligne_comptes = [[_p(g, s_badge) for g in COULEURS], [_p(str(compteurs.get(g, 0)), s_texte) for g in COULEURS]]
    tc = Table(ligne_comptes, colWidths=[4.25 * cm] * 4)
    style = [("GRID", (0, 0), (-1, -1), 0.4, colors.white), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
             ("BACKGROUND", (0, 1), (-1, 1), GRIS)]
    style += [("BACKGROUND", (i, 0), (i, 0), c) for i, c in enumerate(COULEURS.values())]
    tc.setStyle(TableStyle(style))
    elements += [Spacer(1, 6), tc]

    elements.append(_p("Problèmes et failles détectés", s_h2))
    if not r["problemes"]:
        elements.append(_p("Aucun problème détecté.", s_texte))
    for i, p in enumerate(r["problemes"], start=1):
        entete = Table([[_p(p["gravite"], s_badge), _p(f"{i}. {p['titre']} - ligne {p['ligne']}", s_texte)]],
                       colWidths=[2.3 * cm, 14.7 * cm])
        entete.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, 0), COULEURS.get(p["gravite"], BLEU)),
                                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("FONTNAME", (1, 0), (1, 0), "Helvetica-Bold")]))
        bloc = [entete, Spacer(1, 3)]
        if p.get("extrait"):
            bloc += [_p("Code concerné :", s_petit), _code(p["extrait"], s_code), Spacer(1, 3)]
        bloc += [_p(p["explication"], s_texte), Spacer(1, 3)]
        if p.get("correction"):
            bloc += [_p("Correction proposée :", s_petit), _code(p["correction"], s_code)]
        elif p.get("conseil"):
            bloc += [_p("Correction proposée : " + p["conseil"], s_texte)]
        elements += [KeepTogether(bloc), Spacer(1, 10)]

    if r.get("optimisations"):
        elements.append(_p("Optimisations proposées", s_h2))
        for o in r["optimisations"]:
            ligne = f" (ligne {o['ligne']})" if o.get("ligne") else ""
            elements.append(_p(f"- {o['description']}{ligne}", s_texte))
            if o.get("suggestion"):
                elements += [_code(o["suggestion"], s_code), Spacer(1, 4)]

    tst = r["tests"]
    elements.append(_p("Résultats des tests", s_h2))
    tt = Table([[_p(x, s_texte) for x in ("Statut", "Réussis", "Échoués", "Non exécutés")],
                [_p(tst["statut"], s_texte), _p(str(tst["reussis"]), s_texte), _p(str(tst["echoues"]), s_texte),
                 _p(str(tst["non_executes"]), s_texte)]], colWidths=[4.25 * cm] * 4)
    tt.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), GRIS), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D1D5DB"))]))
    elements.append(tt)
    if tst.get("message"):
        elements.append(_p(tst["message"], s_petit))
    if tst.get("avis"):
        elements += [Spacer(1, 4), _p(tst["avis"], s_texte)]
    if tst.get("tests_suggeres"):
        elements += [_p("Tests suggérés :", s_petit), _code(tst["tests_suggeres"], s_code)]

    elements += [Spacer(1, 14), _p("L'agent propose des corrections : il ne modifie jamais le code original.", s_petit)]
    doc.build(elements, onFirstPage=_pied, onLaterPages=_pied)
    return tampon.getvalue()
