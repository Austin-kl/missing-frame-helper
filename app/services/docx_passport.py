from __future__ import annotations
import os
import re
from pathlib import Path
from typing import Any
from datetime import datetime

from docx import Document
from docx.enum.section import WD_SECTION_START
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

RED = RGBColor(218, 31, 38)
DARK = RGBColor(35, 35, 35)
MUTED = RGBColor(105, 105, 105)
LIGHT_RED = 'FCE8E8'
LIGHT_GRAY = 'F7F7F7'
BORDER = 'D9D9D9'

PROJECT_ROLES = [
    'проектный менеджер',
    'ответственный менеджер проекта',
    'креативный продюсер',
    'исполнительный продюсер',
    'линейный продюсер',
    'координатор проекта',
    'аккаунт-менеджер',
    'ответственный за смету',
    'костюмер',
    'Художник постановщик',
    'постановщик света',
    'звукорежиссер на площадке',
    'фотограф',
    'технический директор',
    'технический специалист',
    'ответственный за оборудование',
    'монтажер',
    'моушн-дизайнер',
    '3D-дизайнер',
    'VFX-специалист',
    'саунд-дизайнер',
    'ретушер',
    'контент-менеджер',
    'аналитик',
    'ответственный за сайт',
    'Художник',
]

SECTION_BOOKMARKS = [
    ('section_general', '01. Общая информация'),
    ('section_brief', '02. Бриф / цели / контент'),
    ('section_team', '03. Команда / роли / KPI'),
    ('section_budget', '04. Бюджет / смета / оплаты'),
    ('section_production', '05. Продакшн-план / ресурсы'),
    ('section_communication', '06. Коммуникация / согласования / статусы'),
    ('section_risks', '07. Риски / ограничения / решения'),
    ('section_deliverables', '08. Deliverables / приемка / check-list'),
    ('section_contacts', '09. Контакты / следующие шаги / примечания'),
]


def _safe(value: Any, default: str = '—') -> str:
    if value is None:
        return default
    if isinstance(value, list):
        return '\n'.join(str(x).strip() for x in value if str(x).strip()) or default
    s = str(value).strip()
    return s if s else default


def _list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(x).strip() for x in value if str(x).strip()]
    s = str(value).strip()
    if not s:
        return []
    parts = re.split(r'\n|;|•', s)
    return [p.strip(' -–—\t') for p in parts if p.strip(' -–—\t')]


def _set_cell_shading(cell, fill: str):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = tcPr.find(qn('w:shd'))
    if shd is None:
        shd = OxmlElement('w:shd')
        tcPr.append(shd)
    shd.set(qn('w:fill'), fill)


def _set_cell_border(cell, color: str = BORDER, sz: str = '8'):
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    tcBorders = tcPr.first_child_found_in('w:tcBorders')
    if tcBorders is None:
        tcBorders = OxmlElement('w:tcBorders')
        tcPr.append(tcBorders)
    for edge in ('top', 'left', 'bottom', 'right'):
        tag = f'w:{edge}'
        element = tcBorders.find(qn(tag))
        if element is None:
            element = OxmlElement(tag)
            tcBorders.append(element)
        element.set(qn('w:val'), 'single')
        element.set(qn('w:sz'), sz)
        element.set(qn('w:space'), '0')
        element.set(qn('w:color'), color)


def _set_cell_margins(cell, top=140, start=160, bottom=140, end=160):
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    tcMar = tcPr.first_child_found_in('w:tcMar')
    if tcMar is None:
        tcMar = OxmlElement('w:tcMar')
        tcPr.append(tcMar)
    for m, v in [('top', top), ('start', start), ('bottom', bottom), ('end', end)]:
        node = tcMar.find(qn(f'w:{m}'))
        if node is None:
            node = OxmlElement(f'w:{m}')
            tcMar.append(node)
        node.set(qn('w:w'), str(v))
        node.set(qn('w:type'), 'dxa')


def _set_row_height(row, cm: float):
    trPr = row._tr.get_or_add_trPr()
    trHeight = trPr.find(qn('w:trHeight'))
    if trHeight is None:
        trHeight = OxmlElement('w:trHeight')
        trPr.append(trHeight)
    trHeight.set(qn('w:val'), str(int(cm * 567)))
    trHeight.set(qn('w:hRule'), 'atLeast')


def _clear_paragraph(paragraph):
    for run in list(paragraph.runs):
        paragraph._p.remove(run._r)


def _p(paragraph, text: str = '', size: int = 12, bold: bool = False, color: RGBColor = DARK, italic: bool = False):
    run = paragraph.add_run(text)
    run.font.name = 'Arial'
    run._element.rPr.rFonts.set(qn('w:eastAsia'), 'Arial')
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    run.font.color.rgb = color
    return run


def _add_bookmark(paragraph, name: str, bookmark_id: int):
    start = OxmlElement('w:bookmarkStart')
    start.set(qn('w:id'), str(bookmark_id))
    start.set(qn('w:name'), name)
    paragraph._p.insert(0, start)
    end = OxmlElement('w:bookmarkEnd')
    end.set(qn('w:id'), str(bookmark_id))
    paragraph._p.append(end)


def _add_internal_hyperlink(paragraph, text: str, anchor: str, size: int = 13, bold: bool = True):
    hyperlink = OxmlElement('w:hyperlink')
    hyperlink.set(qn('w:anchor'), anchor)
    new_run = OxmlElement('w:r')
    rPr = OxmlElement('w:rPr')
    color = OxmlElement('w:color')
    color.set(qn('w:val'), 'D00000')
    rPr.append(color)
    if bold:
        b = OxmlElement('w:b')
        rPr.append(b)
    sz = OxmlElement('w:sz')
    sz.set(qn('w:val'), str(size * 2))
    rPr.append(sz)
    rFonts = OxmlElement('w:rFonts')
    rFonts.set(qn('w:ascii'), 'Arial')
    rFonts.set(qn('w:hAnsi'), 'Arial')
    rFonts.set(qn('w:cs'), 'Arial')
    rPr.append(rFonts)
    new_run.append(rPr)
    t = OxmlElement('w:t')
    t.text = text
    new_run.append(t)
    hyperlink.append(new_run)
    paragraph._p.append(hyperlink)


def _setup_doc() -> Document:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Cm(21)
    sec.page_height = Cm(29.7)
    sec.top_margin = Cm(1.35)
    sec.bottom_margin = Cm(1.25)
    sec.left_margin = Cm(1.35)
    sec.right_margin = Cm(1.35)
    styles = doc.styles
    styles['Normal'].font.name = 'Arial'
    styles['Normal']._element.rPr.rFonts.set(qn('w:eastAsia'), 'Arial')
    styles['Normal'].font.size = Pt(12)
    styles['Normal'].paragraph_format.space_after = Pt(6)
    styles['Normal'].paragraph_format.line_spacing = 1.15
    return doc


def _header_footer(section, page_label: str = ''):
    header = section.header
    hp = header.paragraphs[0]
    _clear_paragraph(hp)
    hp.alignment = WD_ALIGN_PARAGRAPH.LEFT
    _p(hp, 'MISSING FRAME', 9, True, RED)
    _p(hp, '  /  project passport', 8, False, MUTED)
    footer = section.footer
    fp = footer.paragraphs[0]
    _clear_paragraph(fp)
    fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    _p(fp, page_label, 8, False, MUTED)


def _page_break(doc: Document):
    doc.add_page_break()
    # Link headers/footers across existing section, page break is enough for our use.


def _title(doc: Document, title: str, subtitle: str | None = None, bookmark: str | None = None, bookmark_id: int = 0):
    p = doc.add_paragraph()
    if bookmark:
        # Built-in heading style makes sections collapsible in Microsoft Word.
        p.style = doc.styles['Heading 1']
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(6)
    _p(p, title, 23, True, RED)
    if bookmark:
        _add_bookmark(p, bookmark, bookmark_id)
    if subtitle:
        sp = doc.add_paragraph()
        sp.paragraph_format.space_after = Pt(10)
        _p(sp, subtitle, 12, False, MUTED)
    line = doc.add_paragraph()
    line.paragraph_format.space_after = Pt(14)
    _p(line, '━' * 68, 9, False, RED)


def _section_title(doc: Document, title: str, subtitle: str, bookmark: str, bookmark_id: int):
    _page_break(doc)
    _title(doc, title, subtitle, bookmark, bookmark_id)


def _kv_table(doc: Document, title: str, rows: list[tuple[str, str]], widths=(5.0, 12.0)):
    hp = doc.add_paragraph()
    hp.paragraph_format.space_before = Pt(8)
    hp.paragraph_format.space_after = Pt(5)
    _p(hp, title, 16, True, RED)
    table = doc.add_table(rows=0, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    for label, value in rows:
        row = table.add_row()
        _set_row_height(row, 0.85)
        c0, c1 = row.cells
        c0.width = Cm(widths[0]); c1.width = Cm(widths[1])
        for c in row.cells:
            _set_cell_border(c)
            _set_cell_margins(c, 150, 180, 150, 180)
            c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        _set_cell_shading(c0, LIGHT_RED)
        _set_cell_shading(c1, 'FFFFFF')
        _clear_paragraph(c0.paragraphs[0]); _clear_paragraph(c1.paragraphs[0])
        _p(c0.paragraphs[0], label, 12, True, DARK)
        _p(c1.paragraphs[0], _safe(value), 12, False, DARK)
    doc.add_paragraph()
    return table


def _long_block(doc: Document, title: str, text: Any, min_lines: int = 3):
    hp = doc.add_paragraph()
    hp.paragraph_format.space_before = Pt(8)
    hp.paragraph_format.space_after = Pt(5)
    _p(hp, title, 16, True, RED)
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = table.cell(0, 0)
    _set_cell_border(cell)
    _set_cell_margins(cell, 220, 220, 220, 220)
    _set_cell_shading(cell, LIGHT_GRAY)
    p = cell.paragraphs[0]
    p.paragraph_format.line_spacing = 1.25
    _p(p, _safe(text), 12, False, DARK)
    # Add visual breathing room for empty/short content
    for _ in range(max(0, min_lines - 1)):
        p = cell.add_paragraph()
        p.paragraph_format.space_after = Pt(4)
    doc.add_paragraph()


def _bullet_block(doc: Document, title: str, items: Any, min_items: int = 3):
    hp = doc.add_paragraph()
    hp.paragraph_format.space_before = Pt(8)
    hp.paragraph_format.space_after = Pt(5)
    _p(hp, title, 16, True, RED)
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = table.cell(0, 0)
    _set_cell_border(cell)
    _set_cell_margins(cell, 220, 220, 220, 220)
    _set_cell_shading(cell, 'FFFFFF')
    vals = _list(items)
    if not vals:
        vals = ['—']
    _clear_paragraph(cell.paragraphs[0])
    for i, item in enumerate(vals):
        p = cell.paragraphs[0] if i == 0 else cell.add_paragraph()
        p.paragraph_format.space_after = Pt(5)
        _p(p, '• ', 13, True, RED)
        _p(p, item, 12, False, DARK)
    doc.add_paragraph()


def _numbered_rows(payload: dict[str, Any], list_key: str, fallback_prefix: str, fallback_count: int, min_count: int = 1) -> list[tuple[str, Any]]:
    vals = _list(payload.get(list_key))
    if not vals:
        vals = [payload.get(f'{fallback_prefix}_{i}') for i in range(1, fallback_count + 1)]
        vals = [v for v in vals if _safe(v, '').strip()]
    if not vals:
        vals = ['—']
    rows = []
    for idx, val in enumerate(vals, start=1):
        rows.append((f'{idx:02d}', val))
    return rows

def _multi_table(doc: Document, title: str, headers: list[str], rows: list[list[Any]]):
    hp = doc.add_paragraph()
    hp.paragraph_format.space_before = Pt(8)
    hp.paragraph_format.space_after = Pt(5)
    _p(hp, title, 16, True, RED)
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr = table.rows[0]
    _set_row_height(hdr, 0.75)
    for idx, h in enumerate(headers):
        cell = hdr.cells[idx]
        _set_cell_border(cell)
        _set_cell_margins(cell, 150, 150, 150, 150)
        _set_cell_shading(cell, LIGHT_RED)
        _clear_paragraph(cell.paragraphs[0])
        _p(cell.paragraphs[0], h, 12, True, DARK)
    for row_vals in rows:
        row = table.add_row()
        _set_row_height(row, 0.82)
        for idx, val in enumerate(row_vals):
            cell = row.cells[idx]
            _set_cell_border(cell)
            _set_cell_margins(cell, 150, 150, 150, 150)
            _clear_paragraph(cell.paragraphs[0])
            _p(cell.paragraphs[0], _safe(val), 12, False, DARK)
    doc.add_paragraph()
    return table


def _team_rows(payload: dict[str, Any]) -> list[list[str]]:
    team = payload.get('team') or []
    role_map: dict[str, list[str]] = {r: [] for r in PROJECT_ROLES}
    role_lookup = {r.lower(): r for r in PROJECT_ROLES}
    custom_role_map: dict[str, list[str]] = {}
    if isinstance(team, list):
        for m in team:
            if not isinstance(m, dict):
                continue
            role_raw = str(m.get('project_role') or '').strip()
            role = role_lookup.get(role_raw.lower(), role_raw)
            name = str(m.get('full_name') or m.get('name') or m.get('telegram_username') or '—').strip()
            comment = str(m.get('responsibility_comment') or '').strip()
            display = name + (f' — {comment}' if comment else '')
            if role in role_map:
                role_map[role].append(display)
            elif role:
                custom_role_map.setdefault(role, []).append(display)
    rows=[]
    for role in PROJECT_ROLES:
        direct_key = f'team_{role.replace(" ", "_").replace("ё", "е")}'
        val = '; '.join(role_map[role]) if role_map[role] else payload.get(direct_key) or payload.get(role) or '—'
        rows.append([role.capitalize(), val])
    for role, people in custom_role_map.items():
        rows.append([role.capitalize(), '; '.join(people) or '—'])
    return rows


def build_docx_payload(project: Any, fields: dict[str, Any] | None, team: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    fields = fields or {}
    data = dict(fields)
    data.setdefault('project_name', getattr(project, 'title', None) or fields.get('project_name') or '—')
    data.setdefault('project_status', getattr(project, 'stage', None) or getattr(project, 'status', None) or '—')
    # Goals are only shown in section 02. Keep old stored passports compatible.
    if not data.get('project_goals_extended') and data.get('project_goals'):
        data['project_goals_extended'] = data.get('project_goals')
    data.setdefault('project_responsible', fields.get('project_responsible') or getattr(project, 'responsible_bitrix_user_id', None) or '—')
    data['team'] = team or fields.get('team') or []
    return data


def create_project_passport_docx(output_path: str | os.PathLike, payload: dict[str, Any]) -> str:
    doc = _setup_doc()
    _header_footer(doc.sections[0], 'Missing Frame / project passport')

    # Cover
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(70)
    p.paragraph_format.space_after = Pt(12)
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    _p(p, 'ПАСПОРТ\nПРОЕКТА', 34, True, DARK)
    line = doc.add_paragraph()
    _p(line, '━' * 44, 14, True, RED)
    sub = doc.add_paragraph()
    _p(sub, 'Внутренний и клиентский рабочий документ', 15, False, MUTED)
    _kv_table(doc, 'Основные данные', [
        ('Клиент', payload.get('client_name')),
        ('Проект', payload.get('project_name')),
        ('Формат', payload.get('project_format')),
        ('Статус', payload.get('project_status')),
        ('Дата старта', payload.get('date_start')),
    ])

    # TOC
    _page_break(doc)
    _title(doc, '00. ОГЛАВЛЕНИЕ', 'Кликабельная навигация по паспорту проекта')
    toc_table = doc.add_table(rows=0, cols=3)
    toc_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for idx, (bm, title) in enumerate(SECTION_BOOKMARKS, start=1):
        row = toc_table.add_row()
        _set_row_height(row, 0.78)
        for cell in row.cells:
            _set_cell_border(cell)
            _set_cell_margins(cell, 150, 160, 150, 160)
        _set_cell_shading(row.cells[0], LIGHT_RED)
        _set_cell_shading(row.cells[1], 'FFFFFF')
        _set_cell_shading(row.cells[2], LIGHT_GRAY)
        _clear_paragraph(row.cells[0].paragraphs[0]); _p(row.cells[0].paragraphs[0], f'{idx:02d}', 12, True, RED)
        _clear_paragraph(row.cells[1].paragraphs[0]); _add_internal_hyperlink(row.cells[1].paragraphs[0], title, bm, 12, True)
        _clear_paragraph(row.cells[2].paragraphs[0]); _p(row.cells[2].paragraphs[0], str(idx+2), 12, False, MUTED)

    # 01 General
    _section_title(doc, '01. ОБЩАЯ ИНФОРМАЦИЯ', 'Базовые параметры проекта и стартовые вводные', 'section_general', 1)
    _kv_table(doc, 'Проект', [
        ('Название', payload.get('project_name')), ('Клиент', payload.get('client_name')), ('Формат', payload.get('project_format')), ('Статус', payload.get('project_status')), ('Ответственный', payload.get('project_responsible')),
    ])
    _long_block(doc, 'Описание', payload.get('project_description'), 4)
    _bullet_block(doc, 'Deliverables', payload.get('deliverables_short'), 4)
    _kv_table(doc, 'Контакты', [('Телефон', payload.get('client_phone')), ('Telegram', payload.get('client_telegram')), ('E-mail', payload.get('client_email'))])
    _kv_table(doc, 'Тайминг', [('Дата старта', payload.get('date_start')), ('Дедлайн', payload.get('deadline')), ('Ключевые этапы', payload.get('key_stages'))])

    # 02 Brief
    _section_title(doc, '02. БРИФ / ЦЕЛИ / КОНТЕНТ', 'Ключевая логика проекта, ожидания клиента и контентный фокус', 'section_brief', 2)
    _long_block(doc, 'Задача клиента', payload.get('client_task'), 4)
    _long_block(doc, 'Контекст', payload.get('project_context'), 4)
    _bullet_block(doc, 'Цели проекта', payload.get('project_goals_extended'), 4)
    _kv_table(doc, 'Целевая аудитория', [('Основная ЦА', payload.get('audience_primary')), ('Вторичная ЦА', payload.get('audience_secondary')), ('Инсайты', payload.get('audience_insights')), ('Тон коммуникации', payload.get('communication_tone'))])
    _bullet_block(doc, 'Ключевые сообщения', payload.get('key_messages'), 4)
    _bullet_block(doc, 'Контентные форматы', payload.get('content_formats'), 4)

    # 03 Team / KPI
    _section_title(doc, '03. КОМАНДА / РОЛИ / KPI', 'Состав команды, проектные роли и метрики качества', 'section_team', 3)
    _multi_table(doc, 'Команда проекта', ['Роль', 'Сотрудник / зона ответственности'], _team_rows(payload))
    _kv_table(doc, 'KPI', [('Срок', payload.get('kpi_deadline')), ('Качество', payload.get('kpi_quality')), ('Контент', payload.get('kpi_content')), ('Удовлетворенность', payload.get('kpi_satisfaction'))])
    _bullet_block(doc, 'Зоны контроля', payload.get('control_zones'), 4)

    # 04 Budget
    _section_title(doc, '04. БЮДЖЕТ / СМЕТА / ОПЛАТЫ', 'Финансовая рамка проекта и контроль расходования ресурсов', 'section_budget', 4)
    _kv_table(doc, 'Бюджет проекта', [('Общий бюджет', payload.get('budget_total')), ('Продакшн', payload.get('budget_production')), ('Постпродакшн', payload.get('budget_postproduction')), ('Дизайн', payload.get('budget_design')), ('Резерв', payload.get('budget_reserve'))])
    _long_block(doc, 'Финансовая модель', payload.get('financial_model'), 3)
    _kv_table(doc, 'График оплат', [('Предоплата', payload.get('payment_prepay')), ('Промежуточный платеж', payload.get('payment_middle')), ('Финальный платеж', payload.get('payment_final'))])
    _kv_table(doc, 'Контроль расходов', [('Ответственный', payload.get('cost_owner')), ('План / факт', payload.get('cost_plan_fact')), ('Лимит правок', payload.get('revision_limit')), ('Внеплановые затраты', payload.get('extra_costs'))])
    _bullet_block(doc, 'Условия', payload.get('conditions'), 4)

    # 05 Production plan
    _section_title(doc, '05. ПРОДАКШН-ПЛАН / РЕСУРСЫ', 'Структура производства, ресурсы и контрольные точки реализации', 'section_production', 5)
    _kv_table(doc, 'Этапы производства', _numbered_rows(payload, 'production_stages', 'production_stage', 5))
    _kv_table(doc, 'Ресурсы', [('Камеры', payload.get('resources_cameras')), ('Свет', payload.get('resources_light')), ('Звук', payload.get('resources_sound')), ('Графика', payload.get('resources_graphics'))])
    _kv_table(doc, 'Площадки / доступы', [('Локация', payload.get('access_location')), ('Разрешения', payload.get('access_permissions')), ('Пропуска', payload.get('access_passes')), ('Контакты', payload.get('access_contacts'))])
    _bullet_block(doc, 'Чек-лист готовности', payload.get('readiness_checklist'), 4)

    # 06 Communication
    _section_title(doc, '06. КОММУНИКАЦИЯ / СОГЛАСОВАНИЯ / СТАТУСЫ', 'Как команда взаимодействует, передает статусы и согласовывает решения', 'section_communication', 6)
    _kv_table(doc, 'Каналы коммуникации', [('Оперативно', payload.get('comm_telegram')), ('Документы', payload.get('comm_email')), ('Решения', payload.get('comm_calls')), ('Статусы', payload.get('comm_tracker'))])
    _kv_table(doc, 'Ответственные', [
        ('Ответственный: клиент', payload.get('communication_client')),
        ('Ответственный: продюсер', payload.get('communication_producer')),
        ('Ответственный: PM', payload.get('communication_pm')),
        ('Ответственные: исполнители', payload.get('communication_team')),
    ])
    _long_block(doc, 'Описание ответственного клиента', 'Ответственный за ведение коммуникации с клиентом: фиксирует договоренности, согласования, правки и ключевые решения со стороны клиента.', 2)
    _kv_table(doc, 'Ритм отчетности', [('Ежедневный статус', payload.get('report_daily_status')), ('Еженедельный синк', payload.get('report_weekly_sync')), ('Ключевые апдейты', payload.get('report_key_updates')), ('Эскалация', payload.get('report_escalation'))])
    _kv_table(doc, 'Этапы согласования', _numbered_rows(payload, 'approval_stages', 'approval_stage', 5))
    _bullet_block(doc, 'Статусы', payload.get('status_list'), 4)

    # 07 Risks
    _section_title(doc, '07. РИСКИ / ОГРАНИЧЕНИЯ / РЕШЕНИЯ', 'Ключевые уязвимости проекта и способы удержать реализацию под контролем', 'section_risks', 7)
    _bullet_block(doc, 'Основные риски', payload.get('main_risks'), 5)
    _long_block(doc, 'Принцип работы', payload.get('risk_principle'), 3)
    _multi_table(doc, 'Карта рисков', ['Категория', 'Вероятность', 'Мера реагирования'], [
        ['Сроки', payload.get('risk_deadline_probability'), payload.get('risk_deadline_action')],
        ['Бюджет', payload.get('risk_budget_probability'), payload.get('risk_budget_action')],
        ['Команда', payload.get('risk_team_probability'), payload.get('risk_team_action')],
        ['Контент', payload.get('risk_content_probability'), payload.get('risk_content_action')],
    ])
    _bullet_block(doc, 'Ограничения и предпосылки', payload.get('constraints'), 4)

    # 08 Deliverables
    _section_title(doc, '08. DELIVERABLES / ПРИЕМКА / CHECK-LIST', 'Финальный набор материалов и критерии качественной сдачи', 'section_deliverables', 8)
    deliverables = payload.get('deliverables') or []
    rows = []
    if isinstance(deliverables, list):
        for d in deliverables[:50]:
            if isinstance(d, dict):
                rows.append([d.get('material'), d.get('format'), d.get('quantity'), d.get('status')])
    if not rows:
        rows = [[payload.get(f'deliverables_{i}_material'), payload.get(f'deliverables_{i}_format'), payload.get(f'deliverables_{i}_quantity'), payload.get(f'deliverables_{i}_status')] for i in range(1,5)]
    _multi_table(doc, 'Deliverables', ['Материал', 'Формат', 'Количество', 'Статус'], rows)
    _bullet_block(doc, 'Критерии приемки', payload.get('acceptance_criteria'), 4)
    _bullet_block(doc, 'Пакет передачи', payload.get('handover_package'), 4)
    _bullet_block(doc, 'Итоговый check-list', payload.get('final_checklist'), 5)

    # 09 Contacts
    _section_title(doc, '09. КОНТАКТЫ / СЛЕДУЮЩИЕ ШАГИ / ПРИМЕЧАНИЯ', 'Финальная страница для навигации по проекту и фиксации дальнейших действий', 'section_contacts', 9)
    _kv_table(doc, 'Контакты по ролям', [
        ('Продюсер — tg / телефон / почта', payload.get('contact_producer')),
        ('Project manager — tg / телефон / почта', payload.get('contact_pm')),
        ('Команда / исполнители — tg / телефон / почта', payload.get('contact_team')),
    ])
    _kv_table(doc, 'Следующие шаги', _numbered_rows(payload, 'next_steps', 'next_step', 4))
    _long_block(doc, 'Примечания', payload.get('notes'), 6)

    # Set headers/footers across sections/pages if any later sections exist
    for i, sec in enumerate(doc.sections):
        _header_footer(sec, 'Missing Frame / project passport')

    output_path = str(output_path)
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    doc.save(output_path)
    return output_path


def template_payload() -> dict[str, Any]:
    keys = [
        'client_name','project_name','project_format','project_status','date_start','project_responsible','project_description','project_goals','deliverables_short','client_phone','client_telegram','client_email','deadline','key_stages',
        'client_task','project_context','project_goals_extended','audience_primary','audience_secondary','audience_insights','communication_tone','key_messages','content_formats',
        'kpi_deadline','kpi_quality','kpi_content','kpi_satisfaction','control_zones',
        'budget_total','budget_production','budget_postproduction','budget_design','budget_reserve','financial_model','payment_prepay','payment_middle','payment_final','cost_owner','cost_plan_fact','revision_limit','extra_costs','conditions',
        'production_stages','production_stage_1','production_stage_2','production_stage_3','production_stage_4','production_stage_5','resources_cameras','resources_light','resources_sound','resources_graphics','access_location','access_permissions','access_passes','access_contacts','readiness_checklist',
        'comm_telegram','comm_email','comm_calls','comm_tracker','communication_client','communication_producer','communication_pm','communication_team','report_daily_status','report_weekly_sync','report_key_updates','report_escalation','approval_stages','approval_stage_1','approval_stage_2','approval_stage_3','approval_stage_4','approval_stage_5','status_list',
        'main_risks','risk_principle','risk_deadline_probability','risk_deadline_action','risk_budget_probability','risk_budget_action','risk_team_probability','risk_team_action','risk_content_probability','risk_content_action','constraints',
        'acceptance_criteria','handover_package','final_checklist','contact_producer','contact_pm','contact_team','next_steps','next_step_1','next_step_2','next_step_3','next_step_4','notes'
    ]
    payload = {k: '{{ '+k+' }}' for k in keys}
    payload['team'] = [{'project_role': r, 'full_name': '{{ team_'+str(i)+'_name }}', 'responsibility_comment':'{{ team_'+str(i)+'_comment }}'} for i,r in enumerate(PROJECT_ROLES,1)]
    payload['deliverables'] = [{'material':'{{ deliverables_'+str(i)+'_material }}','format':'{{ deliverables_'+str(i)+'_format }}','quantity':'{{ deliverables_'+str(i)+'_quantity }}','status':'{{ deliverables_'+str(i)+'_status }}'} for i in range(1,5)]
    return payload


def sample_payload() -> dict[str, Any]:
    return {
        'client_name':'Тестовый клиент',
        'project_name':'Короткометражка Missing Frame',
        'project_format':'Видео / продакшн',
        'project_status':'В работе',
        'date_start':'10.05.2026',
        'project_responsible':'Александр Гимадинов',
        'project_description':'Короткометражный проект с полным циклом производства: подготовка, съемка, монтаж, цвет, звук и финальная сдача материалов.',
        'project_goals':['Собрать понятный производственный план','Зафиксировать команду и зоны ответственности','Сдать финальный материал в срок'],
        'deliverables_short':['Финальный ролик','Вертикальные нарезки','Исходники по договоренности'],
        'client_phone':'+7 900 000-00-00','client_telegram':'@client','client_email':'client@example.com','deadline':'30.05.2026','key_stages':'Бриф → подготовка → съемка → монтаж → сдача',
        'client_task':'Получить законченный визуальный материал, который можно использовать для публикации и продвижения проекта.',
        'project_context':'Клиенту нужен цельный визуальный продукт с понятной драматургией, сильным стилем и управляемым производственным процессом.',
        'project_goals_extended':['Повысить узнаваемость','Сформировать визуальный стиль','Подготовить материалы для соцсетей','Собрать портфолио проекта'],
        'audience_primary':'18–35, Москва','audience_secondary':'B2B-партнеры / артисты','audience_insights':'Нужен современный и кинематографичный визуал','communication_tone':'Уверенный, лаконичный, премиальный',
        'key_messages':['Команда берет проект под полный контроль','Решения фиксируются письменно','Каждый этап имеет ответственного','Финальный результат согласуется по чек-листу'],
        'content_formats':['Основной ролик','Reels / shorts','Бэкстейдж','Промо-кадры'],
        'team':[{'project_role':'проектный менеджер','full_name':'Александр','responsibility_comment':'координация проекта'}, {'project_role':'креативный продюсер','full_name':'Анна','responsibility_comment':'креативная рамка'}, {'project_role':'оператор','full_name':'Егор','responsibility_comment':'камера'}, {'project_role':'Художник постановщик','full_name':'Валерия','responsibility_comment':'визуальная среда'}, {'project_role':'монтажер','full_name':'Иван','responsibility_comment':'монтаж'}, {'project_role':'моушн-дизайнер','full_name':'Снежана','responsibility_comment':'графика'}, {'project_role':'ответственный за смету','full_name':'Антон','responsibility_comment':'бюджет'}],
        'kpi_deadline':'Сроки соблюдены','kpi_quality':'Техническое качество','kpi_content':'Соответствие брифу','kpi_satisfaction':'Клиент принял результат','control_zones':['Коммуникация','Смета','Статусы','Согласования'],
        'budget_total':'500 000 ₽','budget_production':'300 000 ₽','budget_postproduction':'120 000 ₽','budget_design':'50 000 ₽','budget_reserve':'30 000 ₽','financial_model':'Фиксируем плановый бюджет и контролируем дополнительные расходы через PM.',
        'payment_prepay':'50%','payment_middle':'30%','payment_final':'20%','cost_owner':'Продюсер','cost_plan_fact':'еженедельно','revision_limit':'2 круга','extra_costs':'по согласованию','conditions':['Смета утверждается до старта','Изменения фиксируются отдельно','Дополнительные услуги согласуются заранее','Финальная сдача после закрытия этапов'],
        'production_stages':['Подготовка','Локации','Съемка','Монтаж','Выпуск'],'production_stage_1':'Подготовка','production_stage_2':'Локации','production_stage_3':'Съемка','production_stage_4':'Монтаж','production_stage_5':'Выпуск','resources_cameras':'Sony FX30 / Sigma','resources_light':'Aputure / LED','resources_sound':'Rode / рекордер','resources_graphics':'After Effects / Photoshop','access_location':'Москва','access_permissions':'оформить заранее','access_passes':'по списку','access_contacts':'PM проекта','readiness_checklist':['Бриф подтвержден','Команда собрана','Техника проверена','План съемки утвержден'],
        'comm_telegram':'оперативно','comm_email':'документы','comm_calls':'решения','comm_tracker':'задачи и статусы','communication_client':'представитель клиента','communication_producer':'Антон','communication_pm':'Александр','communication_team':'участники проекта','report_daily_status':'Telegram','report_weekly_sync':'еженедельно','report_key_updates':'по ключевым этапам','report_escalation':'через продюсера','approval_stages':['Бриф','Концепция','Черновик','Правки','Финал'],'approval_stage_1':'Бриф','approval_stage_2':'Концепция','approval_stage_3':'Черновик','approval_stage_4':'Правки','approval_stage_5':'Финал','status_list':['Не начато','В процессе','На согласовании','Закрыто'],
        'main_risks':['Сдвиг сроков','Перегруз по правкам','Изменение объема','Недоступность локации','Технические сбои'], 'risk_principle':'Фиксируем риск заранее, назначаем ответственного и определяем запасной сценарий.', 'risk_deadline_probability':'Средняя','risk_deadline_action':'Буфер 2 дня','risk_budget_probability':'Низкая','risk_budget_action':'Резерв','risk_team_probability':'Низкая','risk_team_action':'Замена','risk_content_probability':'Средняя','risk_content_action':'Промежуточное согласование','constraints':['Согласования влияют на график','Правки меняют смету','Исходники передаются по регламенту','Финальное качество зависит от своевременного фидбэка'],
        'deliverables':[{'material':'Основной ролик','format':'4K / 16:9','quantity':'1','status':'в работе'}, {'material':'Вертикальные ролики','format':'9:16','quantity':'3','status':'план'}, {'material':'Фото','format':'JPG','quantity':'20','status':'план'}, {'material':'Исходники','format':'ZIP','quantity':'1','status':'по запросу'}],
        'acceptance_criteria':['Соответствие брифу','Техническое качество','Комплектность','Соблюдение сроков'], 'handover_package':['Финальные файлы','Исходники','Превью','Сопроводительные материалы'], 'final_checklist':['Материалы экспортированы','Нейминг унифицирован','Ссылки проверены','Права и доступы переданы','Этап закрыт'],
        'contact_producer':'Антон / @anton / +79000272774 / anton@example.com','contact_pm':'Александр / @austin / +79221003230 / pm@example.com','contact_team':'Команда проекта — контакты в Bitrix и рабочем чате','next_steps':['Заполнить вводные','Утвердить смету','Подписать документы','Стартовать продакшн'],'next_step_1':'Заполнить вводные','next_step_2':'Утвердить смету','next_step_3':'Подписать документы','next_step_4':'Стартовать продакшн','notes':'Здесь фиксируются важные комментарии, договоренности и следующие действия по проекту.'
    }
