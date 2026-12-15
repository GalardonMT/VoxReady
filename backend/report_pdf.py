"""Render the normalized session report as a downloadable PDF."""

from io import BytesIO
import re
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph


LABELS = {
    "strengths": "Fortalezas", "improvements": "Oportunidades de mejora",
    "crossSignal": "Observación transversal", "sintesisEjecutiva": "Síntesis ejecutiva",
    "diagnosticoGeneral": "Diagnóstico general", "fortalezaPrincipal": "Fortaleza principal",
    "focoDesarrollo": "Foco de desarrollo", "continuidadRecomendada": "Continuidad recomendada",
    "formulaRecomendada": "Fórmula recomendada", "hallazgosTransversales": "Hallazgos transversales",
    "vision": "Comunicación visual", "audio": "Voz", "judge": "Evaluación de contenido",
    "questionText": "Pregunta", "transcript": "Respuesta", "evaluation": "Evaluación",
    "voiceMetrics": "Métricas de voz", "visionMetrics": "Métricas visuales",
    "area": "Área", "value": "Puntaje", "weight": "Peso (%)", "turnIndex": "Turno",
    "turnKind": "Tipo de turno", "baseSequenceNo": "Secuencia",
}


def _label(key):
    if key in LABELS:
        return LABELS[key]
    return re.sub(r"(?<=[a-záéíóú])(?=[A-Z])", " ", key.replace("_", " ")).capitalize()


def _paragraphs(text, style):
    # Keep individual flowables small enough to split across pages, even for long transcripts.
    text = str(text).replace("\r\n", "\n").replace("\r", "\n")
    chunks = []
    for line in text.split("\n"):
        while len(line) > 1000:
            split = line.rfind(" ", 0, 1000)
            split = split if split > 0 else 1000
            chunks.append(line[:split])
            line = line[split:].lstrip()
        if line:
            chunks.append(line)
    return [Paragraph(escape(chunk), style) for chunk in chunks]


def build_report_pdf(report):
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=(210 * mm, 297 * mm),
                            leftMargin=20 * mm, rightMargin=20 * mm,
                            topMargin=18 * mm, bottomMargin=18 * mm,
                            title="Informe de entrenamiento VoxReady")
    styles = getSampleStyleSheet()
    title = ParagraphStyle("ReportTitle", parent=styles["Title"], fontName="Helvetica-Bold",
                           textColor=colors.HexColor("#222b52"), fontSize=19, leading=24, spaceAfter=12)
    section = ParagraphStyle("ReportSection", parent=styles["Heading2"], textColor=colors.HexColor("#423c9c"),
                             spaceBefore=14, spaceAfter=7, keepWithNext=True)
    subheading = ParagraphStyle("ReportSubheading", parent=styles["Heading3"], spaceBefore=7,
                                spaceAfter=3, keepWithNext=True)
    body = ParagraphStyle("ReportBody", parent=styles["BodyText"], fontSize=9.5, leading=14,
                          spaceAfter=5, splitLongWords=True)
    story = [Paragraph("Informe de entrenamiento · VoxReady", title)]

    def add_text(label, value):
        if value is None or value == "":
            return
        if isinstance(value, bool):
            value = "Sí" if value else "No"
        if label:
            story.append(Paragraph(escape(str(label)), subheading))
        story.extend(_paragraphs(value, body))

    def add_value(value, label=None):
        if value is None or value == "" or value == [] or value == {}:
            return
        if isinstance(value, dict):
            if label:
                story.append(Paragraph(escape(label), subheading))
            for key, item in value.items():
                # Internal identifiers and raw offsets do not add to the assessment.
                if key in {"turnId", "parentTurnId", "startOffsetMs", "endOffsetMs"}:
                    continue
                add_value(item, _label(str(key)))
        elif isinstance(value, list):
            if label:
                story.append(Paragraph(escape(label), subheading))
            for index, item in enumerate(value):
                add_value(item, f"{index + 1}." if isinstance(item, dict) else None)
        else:
            add_text(label, value)

    add_text("Escenario", report.get("scenarioTitle"))
    add_text("Sesión", report.get("sessionId"))
    add_text("Fecha de generación", report.get("generatedAt"))
    add_text("Puntaje global", f"{report['overallScore']} / 100" if report.get("overallScore") is not None else None)

    def add_section(name, value):
        if not value:
            return
        story.append(Paragraph(escape(name), section))
        add_value(value)

    narrative = report.get("narrative") or {}
    add_section("Informe ejecutivo", report.get("visumExecutive") or narrative.get("visum"))
    add_section("Fortalezas y oportunidades", {key: narrative.get(key) for key in ("strengths", "improvements", "crossSignal")})
    add_section("Puntajes por área", report.get("areaScores"))
    add_section("Resumen de métricas", report.get("metricsSummary"))
    add_section("Métricas de la sesión", report.get("metrics"))
    add_section("Detalle de la evaluación", report.get("puntuacion_global"))
    add_section("Conversación y evaluación por turno", report.get("dialogueTurns"))
    add_section("Transcripción", report.get("transcript"))

    def draw_footer(canvas, document):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.grey)
        canvas.drawRightString(document.pagesize[0] - document.rightMargin, 10 * mm, f"VoxReady · {document.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
    return buffer.getvalue()
