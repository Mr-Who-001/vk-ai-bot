"""Create safe local output files from Groq-generated content (never execute it)."""
from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path
from xml.sax.saxutils import escape

from docx import Document
from docx.shared import Pt, Inches
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from pptx import Presentation
from pptx.util import Inches, Pt as PptPt
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont


def strip_fences(text):
    t = text.strip()
    m = re.fullmatch(r'```(?:\w+)?\s*\n?(.*?)\n?```', t, re.S)
    return m.group(1).strip() if m else t


def read_json(text):
    t = strip_fences(text)
    try: return json.loads(t)
    except json.JSONDecodeError:
        a, b = t.find('{'), t.rfind('}')
        if a >= 0 and b > a: return json.loads(t[a:b + 1])
        raise ValueError('Модель вернула невалидный JSON. Попробуй запрос ещё раз.')


def md_lines(text):
    for line in strip_fences(text).splitlines():
        yield line.strip()


def make_docx(path, text):
    document = Document()
    section = document.sections[0]
    section.top_margin = Inches(0.8)
    section.bottom_margin = Inches(0.8)
    style = document.styles['Normal']
    style.font.name = 'Calibri'
    style.font.size = Pt(11)
    for line in md_lines(text):
        if not line: continue
        if line.startswith('### '): document.add_heading(line[4:], level=3)
        elif line.startswith('## '): document.add_heading(line[3:], level=2)
        elif line.startswith('# '): document.add_heading(line[2:], level=1)
        elif line.startswith(('- ', '* ')): document.add_paragraph(line[2:], style='List Bullet')
        else: document.add_paragraph(line)
    document.save(path)


def pdf_font():
    # Works on a normal Windows installation (Arial) and most Linux environments.
    candidates = [
        Path('C:/Windows/Fonts/arial.ttf'),
        Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
        Path('/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf'),
    ]
    for p in candidates:
        if p.exists():
            if 'VkCyrillic' not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont('VkCyrillic', str(p)))
            return 'VkCyrillic'
    raise RuntimeError('Не найден шрифт для русского PDF (ожидается Arial в Windows).')


def make_pdf(path, text):
    font = pdf_font()
    styles = getSampleStyleSheet()
    body = ParagraphStyle('VKBody', parent=styles['BodyText'], fontName=font, fontSize=10.5, leading=15, spaceAfter=9)
    h1 = ParagraphStyle('VKH1', parent=body, fontSize=16, leading=21, spaceBefore=10)
    h2 = ParagraphStyle('VKH2', parent=body, fontSize=13, leading=18, spaceBefore=8)
    story = []
    for line in md_lines(text):
        if not line:
            story.append(Spacer(1, 6))
            continue
        if line.startswith('# '): style, line = h1, line[2:]
        elif line.startswith(('## ', '### ')):
            style, line = h2, line.lstrip('#').strip()
        else: style = body
        if line.startswith(('- ', '* ')): line = '• ' + line[2:]
        story.append(Paragraph(escape(line), style))
    SimpleDocTemplate(str(path), pagesize=A4, rightMargin=46, leftMargin=46,
                      topMargin=46, bottomMargin=46).build(story or [Paragraph('Пустой документ', body)])


def make_xlsx(path, text):
    data = read_json(text)
    if not isinstance(data, dict) or not isinstance(data.get('sheets'), list) or not data['sheets']:
        raise ValueError('Неправильная структура таблицы (ожидался JSON с sheets)')
    wb = Workbook()
    wb.remove(wb.active)
    for sheet in data['sheets'][:8]:
        if not isinstance(sheet, dict): continue
        name = str(sheet.get('name', 'Лист'))[:31]
        name = re.sub(r'[:\\/?*\[\]]', '_', name)
        ws = wb.create_sheet(name or 'Лист')
        rows = sheet.get('rows', [])
        if not isinstance(rows, list):
            raise ValueError('rows должен быть массивом')
        for row in rows[:500]:
            if not isinstance(row, list): continue
            # Treat generated values as data; prevent formula injection in Excel.
            safe = []
            for val in row[:30]:
                if isinstance(val, (list, dict)): val = json.dumps(val, ensure_ascii=False)
                if isinstance(val, str) and val.lstrip().startswith(('=', '+', '-', '@')):
                    val = "'" + val
                safe.append(val)
            ws.append(safe)
        for cell in ws[1]:
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = PatternFill('solid', fgColor='254B70')
        ws.freeze_panes = 'A2'
        for col in ws.columns:
            letter = col[0].column_letter
            width = min(52, max(12, max(len(str(cell.value or '')) for cell in list(col)[:100]) + 2))
            ws.column_dimensions[letter].width = width
    if not wb.worksheets: wb.create_sheet('Лист1')
    wb.save(path)


def make_pptx(path, text):
    data = read_json(text)
    if not isinstance(data, dict) or not isinstance(data.get('slides'), list) or not data['slides']:
        raise ValueError('Неправильная структура презентации (ожидался JSON со slides)')
    presentation = Presentation()
    presentation.slide_width = Inches(13.333)
    presentation.slide_height = Inches(7.5)
    cover = presentation.slides.add_slide(presentation.slide_layouts[0])
    cover.shapes.title.text = str(data.get('title', 'Презентация'))[:150]
    cover.placeholders[1].text = 'Сгенерировано с помощью AI Bot'
    for section in data['slides'][:20]:
        if not isinstance(section, dict): continue
        slide = presentation.slides.add_slide(presentation.slide_layouts[1])
        slide.shapes.title.text = str(section.get('title', 'Слайд'))[:120]
        body = slide.placeholders[1].text_frame
        body.clear()
        bullets = section.get('bullets', [])
        if not isinstance(bullets, list):
            raise ValueError('bullets должен быть массивом')
        for i, item in enumerate(bullets[:8]):
            p = body.paragraphs[0] if i == 0 else body.add_paragraph()
            p.text = str(item)[:400]
            p.level = 0
            p.font.size = PptPt(22)
    presentation.save(path)


def make_csv(path, text):
    content = strip_fences(text)
    # Parse and rewrite via csv module, ensuring all values are strings and neutralizing spreadsheet formulas.
    dialect = csv.excel
    rows = list(csv.reader(io.StringIO(content), dialect=dialect))
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        for row in rows[:1000]:
            writer.writerow(["'" + val if val.lstrip().startswith(('=', '+', '-', '@')) else val for val in row[:40]])


def make_json(path, text):
    data = read_json(text)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding='utf-8')


def create_file(folder: Path, kind: str, text: str) -> Path:
    kinds = {'docx': make_docx, 'pdf': make_pdf, 'xlsx': make_xlsx,
             'pptx': make_pptx, 'csv': make_csv, 'json': make_json}
    if kind not in {*kinds, 'txt', 'py'}:
        raise ValueError('Неизвестный формат файла')
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / ('document.' + kind)
    if len(text) > 250000:
        raise ValueError('Ответ слишком длинный для создания файла. Уменьши запрос.')
    if kind in kinds:
        kinds[kind](out, text)
    elif kind in ('txt', 'py'):
        out.write_text(strip_fences(text), encoding='utf-8-sig' if kind == 'txt' else 'utf-8')
    else:
        raise ValueError('Неизвестный формат файла')
    return out
