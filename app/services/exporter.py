"""Build CSV / Excel downloads."""
import csv
import io
from datetime import datetime, date, time
from decimal import Decimal

from flask import Response
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

HEADER_FILL = PatternFill("solid", fgColor="0D3B66")
HEADER_FONT = Font(bold=True, color="FFFFFF")


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date, time, int, float)):
        return value
    text = str(value)
    # stop spreadsheet formula injection from user-entered text
    if text and text[0] in "=+-@\t\r":
        text = "'" + text
    return text


def workbook_response(filename, headers, rows, fmt="xlsx", preamble=None, sheet_title="Data"):
    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        for line in preamble or []:
            writer.writerow([_cell(v) for v in line])
        writer.writerow(headers)
        for row in rows:
            writer.writerow([_cell(v) for v in row])
        data = "﻿" + buf.getvalue()  # BOM so Excel opens UTF-8 correctly
        return Response(data, mimetype="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{filename}.csv"'})

    wb = Workbook()
    ws = wb.active
    ws.title = sheet_title[:31]
    for line in preamble or []:
        ws.append([_cell(v) for v in line])
    if preamble:
        ws.cell(row=1, column=1).font = Font(bold=True, size=14, color="0D3B66")
    header_row = ws.max_row + 1 if preamble else 1
    ws.append(headers)
    for idx in range(1, len(headers) + 1):
        c = ws.cell(row=header_row, column=idx)
        c.fill, c.font = HEADER_FILL, HEADER_FONT
        c.alignment = Alignment(vertical="center")
    for row in rows:
        ws.append([_cell(v) for v in row])
    for idx, h in enumerate(headers, start=1):
        width = max([len(str(h))] + [len(str(r[idx - 1])) for r in rows[:500] if idx - 1 < len(r)])
        ws.column_dimensions[get_column_letter(idx)].width = min(max(width + 2, 10), 60)
    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)
    buf = io.BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(),
                    mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{filename}.xlsx"'})
