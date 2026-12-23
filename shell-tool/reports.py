"""reports.py - Excel and Word files Qwen makes (make_report): built here from plain data, checked, and opened for the person.

Excel  the model gives columns, rows and, for anything that is worked out, a formula over column names: "={Quantity}*{Price}". It never
       types in a calculated number. Formulas may only use the sheet's own columns, arithmetic and a few functions, so nothing that was
       read on a web page can reach out of the file; a text that starts with "=" stays a text.
Word   the model gives Markdown: headings, paragraphs, lists, tables, bold, italic, links.
Check  every formula is worked out a second time here, the real Excel recalculates the file in the background, and both must agree; Word
       opens its file and counts what is in it. Without Office the first check still runs, and the answer says so.
Files go to <Alter>\\reports, on this PC only; nothing is ever overwritten.
"""
import ast
import datetime as dt
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from xml.sax.saxutils import escape

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DIR = os.path.join(ROOT, "reports")                                 # not in the repository (allow-list)
OFFICE = os.path.join(HERE, "office_check.ps1")
TYPES = ("text", "number", "money", "percent", "date")
FUNCS = {"SUM": lambda *a: sum(a), "ROUND": lambda x, n=0: math.floor(abs(x) * 10 ** n + 0.5) / 10 ** n * (1 if x >= 0 else -1), "ABS": abs, "MIN": min, "MAX": max, "AVERAGE": lambda *a: sum(a) / len(a), "IF": lambda c, a, b=0: a if c else b}
MAX_ROWS, MAX_COLS, MAX_SHEETS = 20000, 40, 12
SIGN = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥"}


class ReportError(Exception):
    pass


# ------------------------------------------------------------------ formulas
def pieces(formula, names):
    """Splits "={A}/{total of A}" into checked pieces: [("col", index) | ("sum", index) | ("text", "/")]."""
    f = str(formula).strip()
    if not f.startswith("="):
        raise ReportError(f"a formula starts with =, not {f[:30]!r}")
    out, low = [], {n.casefold(): i for i, n in enumerate(names)}
    for part in re.split(r"(\{[^{}]*\})", f[1:]):
        if part.startswith("{"):
            word, kind = " ".join(part[1:-1].split()).casefold(), "col"
            if word not in low and (m := re.match(r"(?:total of|sum of) (.+)", word)):
                word, kind = m[1], "sum"
            i = low.get(word)
            if i is None:
                raise ReportError(f"the formula {f[:80]!r} uses {part}, but the columns are: {', '.join(names)}. The total of a column is {{total of {names[0]}}}")
            out.append((kind, i))
        elif part:
            # what is left may only be numbers, operators, brackets, commas and the functions above
            rest = re.sub(r"\b(" + "|".join(FUNCS) + r")\s*\(", "(", part, flags=re.I)
            if not re.fullmatch(r"[\d\s.+\-*/^(),<>=]*", rest):
                raise ReportError(f"the formula {f[:80]!r} may only use columns in curly brackets, numbers, + - * / ^ and {', '.join(FUNCS)}")
            out.append(("text", part))
    if not out:
        raise ReportError("an empty formula")
    return out


def percent_once(c, cols):
    """A percent column already holds 0.09 for 9%. A formula that divides by 100 again, or a share times 100, would be wrong by that factor."""
    text = re.sub(r"\s", "", "".join(v if k == "text" else "#" for k, v in c["parts"]))
    if any(k != "text" and cols[v]["type"] == "percent" for k, v in c["parts"]) and re.search(r"/\(?100(?![\d.])|\*0?\.01(?!\d)", text):
        raise ReportError(f"{c['name']}: leave out the division by 100. A percent column already counts as a fraction in formulas: 9% is 0.09")
    if c["type"] == "percent" and re.search(r"\*100(?![\d.])|(?<![\d.])100\*", text):
        raise ReportError(f"{c['name']}: leave out the * 100. A formula of type percent is the plain ratio, such as ={{Profit}}/{{Invested}}; it is shown as a percentage by itself")


def for_excel(parts, row, letter, first, last):
    """first, last: the rows of the table, for a column's total."""
    return "=" + "".join(f"{letter(v)}{row}" if k == "col" else f"SUM({letter(v)}${first}:{letter(v)}${last})" if k == "sum" else v for k, v in parts)


def work_out(parts, values, sums=()):
    """The same formula worked out here, for the check. None: a division by zero or a missing value."""
    src = "".join(f" v{v} " if k == "col" else f" t{v} " if k == "sum" else v for k, v in parts).replace("^", "**").replace("<>", "!=")
    src = re.sub(r"(?<![<>!=])=(?!=)", "==", src)
    try:
        tree = ast.parse(src.strip(), mode="eval")
    except SyntaxError:
        raise ReportError(f"the formula ={''.join(str(v) for k, v in parts if k == 'text')} is not complete")
    ops = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b, ast.Pow: lambda a, b: a ** b,
           ast.Gt: lambda a, b: a > b, ast.Lt: lambda a, b: a < b, ast.GtE: lambda a, b: a >= b, ast.LtE: lambda a, b: a <= b, ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b}

    def go(n):
        if isinstance(n, ast.Expression):
            return go(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.Name) and re.fullmatch(r"t\d+", n.id):
            return sums[int(n.id[1:])]
        if isinstance(n, ast.Name) and re.fullmatch(r"v\d+", n.id):
            x = values[int(n.id[1:])]
            return 0 if x is None else x if isinstance(x, (int, float)) else float("nan")
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            return -go(n.operand) if isinstance(n.op, ast.USub) else go(n.operand)
        if isinstance(n, ast.BinOp) and type(n.op) in ops:
            return ops[type(n.op)](go(n.left), go(n.right))
        if isinstance(n, ast.Compare) and len(n.ops) == 1 and type(n.ops[0]) in ops:
            return ops[type(n.ops[0])](go(n.left), go(n.comparators[0]))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id.upper() in FUNCS and not n.keywords:
            if n.func.id.upper() == "IF" and len(n.args) >= 2:                    # only the branch that counts, as Excel does
                return go(n.args[1]) if go(n.args[0]) else go(n.args[2]) if len(n.args) > 2 else 0
            return FUNCS[n.func.id.upper()](*[go(a) for a in n.args])
        raise ReportError("that formula cannot be used here")
    try:
        v = float(go(tree))
        return v if math.isfinite(v) else None
    except (ZeroDivisionError, OverflowError, ValueError, TypeError):
        return None


# ------------------------------------------------------------------ Excel
def number(v, where):
    """A number out of what a model writes: 1,24,350.75 / ₹ 1,500 / 12.5% / (300)."""
    if v is None or isinstance(v, bool) or v == "" or v == "-":
        return None
    if isinstance(v, (int, float)):
        if not math.isfinite(v):
            raise ReportError(f"{where}: not a number")
        return v
    t = re.sub(r"[\s,₹$€£¥%]|\b(INR|USD|Rs\.?)", "", str(v)).replace("−", "-")
    t = "-" + t[1:-1] if re.fullmatch(r"\(.+\)", t) else t
    if not re.fullmatch(r"[+-]?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?", t, re.I):
        raise ReportError(f"{where}: {str(v)[:40]!r} is not a number")
    return float(t) if re.search(r"[.eE]", t) else int(t)


def tidy_sheet(s, n, taken):
    """One sheet of the request, checked and complete. Anything doubtful is refused with a reason the model can act on."""
    if not isinstance(s, dict) or not isinstance(s.get("columns"), list) or not s["columns"] or not isinstance(s.get("rows"), list):
        raise ReportError("each sheet needs columns and rows")
    if len(s["columns"]) > MAX_COLS or len(s["rows"]) > MAX_ROWS:
        raise ReportError(f"at most {MAX_COLS} columns and {MAX_ROWS} rows in a sheet")
    cols = []
    for c in s["columns"]:
        c = {"name": c} if isinstance(c, str) else dict(c) if isinstance(c, dict) else {}
        c["name"] = " ".join(str(c.get("name") or "").split())[:80]
        if not c["name"] or re.search(r"[{}]", c["name"]) or c["name"].casefold() in {x["name"].casefold() for x in cols}:
            raise ReportError("every column needs a name of its own, without curly brackets")
        c["type"] = c.get("type") if c.get("type") in TYPES else "number" if c.get("formula") else "text"
        cols.append(c)
    names = [c["name"] for c in cols]
    for c in cols:
        if c.get("formula"):
            if c["type"] in ("text", "date"):
                raise ReportError(f"{c['name']}: a formula column is a number, money or percent")
            c["parts"] = pieces(c["formula"], names)
    for c in cols:
        if "parts" in c:
            percent_once(c, cols)
            if any(k == "sum" and cols[v]["type"] in ("text", "date") for k, v in c["parts"]):
                raise ReportError(f"{c['name']}: only a column of numbers has a total")
    given = [i for i, c in enumerate(cols) if "parts" not in c]
    done, order = set(given), []
    while len(order) < len(cols) - len(given):                       # a formula may use another one, but not in a circle
        step = [i for i, c in enumerate(cols) if "parts" in c and i not in done and all(k == "text" or v in done for k, v in c["parts"])]
        if not step:
            raise ReportError("the formulas refer to each other in a circle")
        order += step
        done |= set(step)
    rows = []
    for r, raw in enumerate(s["rows"], 1):
        if isinstance(raw, dict):
            low = {" ".join(str(k).split()).casefold(): v for k, v in raw.items()}
            raw = [low.get(names[i].casefold()) for i in given]
        if not isinstance(raw, list) or len(raw) not in (len(given), len(cols)):
            raise ReportError(f"row {r} of {s.get('name') or 'the sheet'} has {len(raw) if isinstance(raw, list) else 'no'} values; it needs one for each of: {', '.join(names[i] for i in given)}")
        if len(raw) == len(cols):                                     # values for formula columns are left to the formula
            raw = [raw[i] for i in given]
        row = [None] * len(cols)
        for i, v in zip(given, raw):
            where, kind = f"row {r}, {names[i]}", cols[i]["type"]
            if kind == "text":
                row[i] = None if v is None else re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(v))[:30000]
            elif kind == "date":
                try:
                    row[i] = dt.date.fromisoformat(str(v)[:10]) if v not in (None, "") else None
                except ValueError:
                    raise ReportError(f"{where}: dates are written as 2026-12-20, not {str(v)[:30]!r}")
            else:
                x = number(v, where)
                if kind == "percent" and x and abs(x) < 1 and "%" not in str(v):      # 9% or 0.09%? Guessing wrong is a factor of 100
                    raise ReportError(f"{where}: {v} could mean {x * 100:g}% or {x:g}%. Write every percentage with its sign, such as \"{x * 100:g}%\"")
                row[i] = x / 100 if kind == "percent" and x is not None else x
        rows.append(row)
    add = lambda i: sum(r[i] for r in rows if isinstance(r[i], (int, float)))      # noqa: E731
    sums = [0 if c["type"] in ("text", "date") else add(i) for i, c in enumerate(cols)]
    for i in order:                                                   # column by column: a formula may need another column's total
        for row in rows:
            row[i] = work_out(cols[i]["parts"], row, sums)
        sums[i] = add(i)
    name = re.sub(r"[\[\]:*?/\\']", " ", str(s.get("name") or f"Sheet {n}")).strip()[:31] or f"Sheet {n}"
    while name.casefold() in taken:
        name = f"{name[:27]} {n}"
        n += 1
    taken.add(name.casefold())
    if not rows:
        raise ReportError(f"the sheet {s.get('name') or n} has no rows. Totals go below the table itself, with \"total\": true on its columns, not on a sheet of their own")
    if len(rows) > 1 and not any("total" in c for c in cols):         # nothing said about totals: amounts that are worked out get one
        for i in order:
            if cols[i]["type"] == "money":
                cols[i]["total"] = True
    for i in reversed(order):                                         # Profit = Value - Invested has a total: then its parts have one too
        c = cols[i]
        if c.get("total") and c["type"] != "percent" and all(k == "col" or (k == "text" and not v.strip(" +-")) for k, v in c["parts"]):
            for k, v in c["parts"]:
                if k == "col" and cols[v]["type"] in ("number", "money"):
                    cols[v].setdefault("total", True)
    total = [None] * len(cols)
    for i in [i for i in given if cols[i].get("total") and cols[i]["type"] in ("number", "money")] + order:
        c = cols[i]
        if not c.get("total"):
            continue
        if c["type"] == "percent":                                    # the share of the totals, not a sum of percentages
            used = [v for k, v in c.get("parts", []) if k == "col"]
            if "parts" not in c or any(total[v] is None for v in used):
                raise ReportError(f"{c['name']}: for a total, the columns in its formula need a total too")
            total[i] = work_out(c["parts"], total, sums)
        else:
            total[i] = sum(r[i] for r in rows if r[i] is not None)
    ch = s.get("chart")
    if ch:
        low = {x.casefold(): i for i, x in enumerate(names)}
        vals = ch.get("values") if isinstance(ch, dict) else None
        vals = [vals] if isinstance(vals, str) else vals or []
        at = [low.get(" ".join(str(v).split()).casefold()) for v in vals]
        lab = low.get(" ".join(str(ch.get("labels") or names[0]).split()).casefold()) if isinstance(ch, dict) else None
        if lab is None or not at or None in at or any(cols[i]["type"] in ("text", "date") for i in at):
            raise ReportError("a chart needs labels (a column) and values (number columns), by their names")
        ch = {"type": ch.get("type") if ch.get("type") in ("bar", "line", "pie") else "bar", "labels": lab, "values": at[:1] if ch.get("type") == "pie" else at[:6], "title": str(ch.get("title") or "")[:120]}
    return {"name": name, "title": str(s.get("title") or "")[:200], "note": str(s.get("note") or "")[:2000], "cols": cols, "rows": rows, "total": total if any(t is not None for t in total) else None, "chart": ch,
            "currency": str(s.get("currency") or "INR").upper()[:3]}


def money_format(cur):
    s = SIGN.get(cur, cur + " ")
    if cur == "INR":                                                  # lakh and crore grouping
        return f'[>=10000000]"{s}"##\\,##\\,##\\,##0.00;[>=100000]"{s}"##\\,##\\,##0.00;"{s}"##,##0.00'
    return f'"{s}"#,##0.00'


def build_excel(path, title, sheets):
    sys.path.append(os.path.join(HERE, "pylib"))
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, LineChart, PieChart, Reference
    from openpyxl.chart.label import DataLabelList
    from openpyxl.chart.shapes import GraphicalProperties
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.drawing.line import LineProperties
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    wb.remove(wb.active)
    wb.properties.title, wb.properties.creator = title, "Alter"
    dark, line = "1F4E5F", Side(style="thin", color="C9D3D8")
    for s in sheets:
        ws = wb.create_sheet(s["name"])
        ws.sheet_view.showGridLines = False
        ws["A1"] = s["title"] or title
        ws["A1"].data_type, ws["A1"].font = "s", Font(size=16, bold=True, color=dark)
        ws["A2"] = s["note"] or f"Made by Alter on {dt.date.today():%d %B %Y}"
        ws["A2"].data_type, ws["A2"].font = "s", Font(size=10, italic=True, color="66757C")
        head, letter = 4, lambda i: get_column_letter(i + 1)      # noqa: E731
        last = head + len(s["rows"])
        for i, c in enumerate(s["cols"]):
            x = ws.cell(head, i + 1, c["name"])
            x.data_type, x.font, x.fill = "s", Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor=dark)
            x.alignment = Alignment(horizontal="left" if c["type"] in ("text", "date") else "right", vertical="center", wrap_text=True)
            fmt = {"number": "#,##0.##", "money": money_format(c.get("currency") or s["currency"]), "percent": "0.0%", "date": "dd mmm yyyy", "text": "@"}[c["type"]]
            whole = c["type"] == "number" and all(r[i] is None or float(r[i]).is_integer() for r in s["rows"])
            fmt = "#,##0" if whole else "#,##0.00" if c["type"] == "number" else fmt
            widest = len(c["name"]) * 0.8
            for r, row in enumerate(s["rows"], head + 1):
                cell = ws.cell(r, i + 1)
                cell.value = for_excel(c["parts"], r, letter, head + 1, last) if "parts" in c else row[i]
                if c["type"] == "text":
                    cell.data_type = "s" if row[i] is not None else "n"        # never a formula, whatever it starts with
                    cell.alignment = Alignment(vertical="top", wrap_text=len(row[i] or "") > 45)
                else:
                    cell.number_format = fmt
                    if c["type"] == "date":
                        cell.alignment = Alignment(horizontal="left")
                cell.border = Border(bottom=line)
                v = row[i]
                widest = max(widest, min(45, len(v or "")) if c["type"] == "text" else 12 if c["type"] == "date" else len(f"{v or 0:,.2f}") + 3)
            if s["total"]:
                t = ws.cell(last + 1, i + 1)
                if s["total"][i] is not None:
                    t.value = for_excel(c["parts"], last + 1, letter, head + 1, last) if c["type"] == "percent" else f"=SUM({letter(i)}{head + 1}:{letter(i)}{last})"
                    t.number_format = fmt
                    widest = max(widest, len(f"{s['total'][i]:,.2f}") + 4)
                elif i == 0:
                    t.value = "Total"
                t.font, t.border, t.fill = Font(bold=True), Border(top=Side(style="medium", color=dark)), PatternFill("solid", fgColor="EAF1F4")
            ws.column_dimensions[letter(i)].width = round(widest + 3, 1)
            if c.get("signed") and s["rows"]:
                area = f"{letter(i)}{head + 1}:{letter(i)}{last + (1 if s['total'] else 0)}"
                ws.conditional_formatting.add(area, CellIsRule(operator="lessThan", formula=["0"], font=Font(color="C0392B")))
                ws.conditional_formatting.add(area, CellIsRule(operator="greaterThan", formula=["0"], font=Font(color="1E8449")))
        ws.row_dimensions[head].height = 32
        ws.freeze_panes = ws.cell(head + 1, 2 if len(s["cols"]) > 3 else 1)
        if s["rows"]:
            ws.auto_filter.ref = f"A{head}:{letter(len(s['cols']) - 1)}{last}"
        ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 0
        ws.page_setup.paperSize = 9
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.print_title_rows = f"{head}:{head}"
        ch = s["chart"]
        if ch and s["rows"]:
            g = {"bar": BarChart, "line": LineChart, "pie": PieChart}[ch["type"]]()
            for i in ch["values"]:
                g.add_data(Reference(ws, min_col=i + 1, min_row=head, max_row=last), titles_from_data=True)
            g.set_categories(Reference(ws, min_col=ch["labels"] + 1, min_row=head + 1, max_row=last))
            g.title, g.height, g.width = ch["title"] or ", ".join(s["cols"][i]["name"] for i in ch["values"]), 9, 20
            g.title.overlay, g.legend.position, g.legend.overlay = False, "b", False
            if ch["type"] == "pie":
                g.dataLabels = DataLabelList()
                g.dataLabels.showPercent, g.dataLabels.showVal, g.dataLabels.showSerName, g.dataLabels.showCatName, g.dataLabels.showLeaderLines = True, False, False, False, False
            else:
                g.x_axis.delete = g.y_axis.delete = False
                g.x_axis.tickLblPos = "low"
                g.y_axis.majorGridlines.spPr = GraphicalProperties(ln=LineProperties(solidFill="DDE4E7"))
                kind = s["cols"][ch["values"][0]]
                g.y_axis.number_format, g.y_axis.numFmt.sourceLinked = {"percent": "0%", "money": money_format(kind.get("currency") or s["currency"]).replace(".00", "")}.get(kind["type"], "#,##0"), False
                dates = s["cols"][ch["labels"]]["type"] == "date"
                g.x_axis.tickLblSkip = g.x_axis.tickMarkSkip = max(1, math.ceil(len(s["rows"]) / (9 if dates else 14)))      # so that they never overlap
                if dates:
                    g.x_axis.number_format, g.x_axis.numFmt.sourceLinked = "d mmm yy", False
                if ch["type"] == "line":                              # a line shows the change: it need not start at zero
                    vals = [r[i] for r in s["rows"] for i in ch["values"] if r[i] is not None]
                    if vals and min(vals) > 0 and min(vals) > 0.5 * max(vals):
                        step = 10 ** math.floor(math.log10(max(vals) - min(vals) or max(vals)))
                        g.y_axis.scaling.min = math.floor(min(vals) / step) * step
                for n, one in enumerate(g.series):
                    colour = (dark, "E08E45", "6BA292", "B5495B", "7D6BA2", "9AA5AB")[n]
                    if ch["type"] == "bar":
                        one.graphicalProperties.solidFill = colour
                        one.invertIfNegative = False
                    else:
                        one.graphicalProperties.line.solidFill, one.smooth = colour, False
                if len(ch["values"]) == 1:
                    g.legend = None
            ws.add_chart(g, f"A{last + 4}")
    wb.save(path)


# ------------------------------------------------------------------ Word
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
INLINE = re.compile(r"\*\*(.+?)\*\*|__(.+?)__|(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])|`([^`]+)`|\[([^\]]+)\]\((https?://[^\s)]+)\)")


def run(text, props=""):
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    return f'<w:r>{f"<w:rPr>{props}</w:rPr>" if props else ""}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>' if text else ""


def inline(text, links, props=""):
    out, at = [], 0
    for m in INLINE.finditer(text):
        out.append(run(text[at:m.start()], props))
        at = m.end()
        if m[1] or m[2]:
            out.append(inline(m[1] or m[2], links, props + "<w:b/>"))
        elif m[3]:
            out.append(inline(m[3], links, props + "<w:i/>"))
        elif m[4]:
            out.append(run(m[4], props + '<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/><w:sz w:val="20"/>'))
        else:
            links.append(m[6])
            out.append(f'<w:hyperlink r:id="rLink{len(links)}">{run(m[5], props + "<w:color w:val=\'1F5FA8\'/><w:u w:val=\'single\'/>")}</w:hyperlink>')
    out.append(run(text[at:], props))
    return "".join(out)


def para(body, style="", extra=""):
    p = (f'<w:pStyle w:val="{style}"/>' if style else "") + extra
    return f"<w:p>{f'<w:pPr>{p}</w:pPr>' if p else ''}{body}</w:p>"


def blocks(markdown):
    """Markdown as [(kind, data)]: heading (level, text), text, item (ordered, level, text, list number), table [rows], code, rule."""
    out, rows, lines, i, lists = [], None, markdown.replace("\r\n", "\n").split("\n"), 0, 0
    cells = lambda t: [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", t.strip().strip("|"))]      # noqa: E731
    while i < len(lines):
        t = lines[i].rstrip()
        s = t.strip()
        if s.startswith("```"):
            j = i + 1
            while j < len(lines) and not lines[j].strip().startswith("```"):
                j += 1
            out.append(("code", lines[i + 1:j]))
            i = j + 1
            continue
        if "|" in s and i + 1 < len(lines) and re.fullmatch(r"\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?", lines[i + 1].strip()) and "-" in lines[i + 1]:
            rows = [cells(s)]
            right = [c.strip().endswith(":") for c in lines[i + 1].strip().strip("|").split("|")]
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(cells(lines[i]))
                i += 1
            n = len(rows[0])
            out.append(("table", ([(r + [""] * n)[:n] for r in rows], (right + [False] * n)[:n])))
            continue
        if m := re.match(r"(#{1,6})\s+(.*)", s):
            out.append(("heading", (min(len(m[1]), 3), m[2].strip("# "))))
        elif re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", s):
            out.append(("rule", None))
        elif m := re.match(r"(\s*)([-*+]|\d{1,3}[.)])\s+(.*)", t):
            ordered = m[2][0].isdigit()
            if ordered and not (out and out[-1][0] == "item" and out[-1][1][0]):
                lists += 1                                           # every numbered list starts at 1 again
            out.append(("item", (ordered, min(len(m[1].replace("\t", "  ")) // 2, 3), m[3], lists)))
        elif s:
            if out and out[-1][0] == "text" and i and lines[i - 1].strip():
                out[-1] = ("text", out[-1][1] + " " + s)
            else:
                out.append(("text", s.lstrip("> ")))
        i += 1
    return out


def build_word(path, title, markdown):
    """-> what the file must contain, for the check: {"tables": n, "headings": n}"""
    parts = blocks(markdown)
    if parts and parts[0][0] == "heading" and parts[0][1][1].casefold() == title.casefold():
        parts = parts[1:]
    links, body, numbered = [], [para(run(title), "Title"), para(run(f"{dt.date.today():%d %B %Y}"), "Subtitle")], 0
    for kind, d in parts:
        if kind == "heading":
            body.append(para(inline(d[1], links), f"Heading{d[0]}"))
        elif kind == "text":
            body.append(para(inline(d, links)))
        elif kind == "item":
            ordered, level, text, n = d
            numbered = max(numbered, n)
            body.append(para(inline(text, links), "ListParagraph", f'<w:numPr><w:ilvl w:val="{level}"/><w:numId w:val="{n + 1 if ordered else 1}"/></w:numPr>'))
        elif kind == "code":
            body += [para(run(x or " "), "Code") for x in d]
        elif kind == "rule":
            body.append(para("", "", '<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="C9D3D8"/></w:pBdr>'))
        else:
            rows, right = d
            n = len(rows[0])
            # a column of figures is set to the right, also when the model did not say so
            num = [right[c] or (len(rows) > 1 and all(re.fullmatch(r"[\s*]*[-+−(]?\s*[₹$€£]?\s*[\d.,]*\d\s*[%)]?[\s*]*|[-–—\s]*", r[c]) for r in rows[1:])) for c in range(n)]
            wide = [max(min(40, max(len(re.sub(r"[*`]", "", r[c])) for r in rows)), 5) for c in range(n)]
            widths = [int(9360 * w / sum(wide)) for w in wide]
            t = ['<w:tbl><w:tblPr><w:tblW w:w="5000" w:type="pct"/><w:tblBorders><w:bottom w:val="single" w:sz="6" w:color="1F4E5F"/><w:insideH w:val="single" w:sz="4" w:color="C9D3D8"/></w:tblBorders>'
                 '<w:tblCellMar><w:top w:w="60" w:type="dxa"/><w:left w:w="100" w:type="dxa"/><w:bottom w:w="60" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid>'
                 + "".join(f'<w:gridCol w:w="{w}"/>' for w in widths) + "</w:tblGrid>"]
            for k, r in enumerate(rows):
                t.append('<w:tr><w:trPr><w:cantSplit/>' + ("<w:tblHeader/>" if k == 0 else "") + "</w:trPr>" + "".join(
                    f'<w:tc><w:tcPr><w:tcW w:w="{widths[c]}" w:type="dxa"/>' + ('<w:shd w:val="clear" w:color="auto" w:fill="1F4E5F"/>' if k == 0 else "") + "</w:tcPr>"
                    + para(inline(x, links, "<w:b/><w:color w:val='FFFFFF'/>" if k == 0 else ""), "TableText", '<w:jc w:val="right"/>' if num[c] else "") + "</w:tc>" for c, x in enumerate(r)) + "</w:tr>")
            body.append("".join(t) + "</w:tbl>" + para("", "TableText"))
    style = lambda i, name, p="", r="", based="Normal", follow="Normal": (f'<w:style w:type="paragraph" w:styleId="{i}"><w:name w:val="{name}"/><w:basedOn w:val="{based}"/><w:next w:val="{follow}"/><w:qFormat/>'      # noqa: E731
                                                                          f"<w:pPr>{p}</w:pPr><w:rPr>{r}</w:rPr></w:style>")
    head = lambda n, size, before: style(f"Heading{n}", f"heading {n}", f'<w:keepNext/><w:spacing w:before="{before}" w:after="80"/><w:outlineLvl w:val="{n - 1}"/>', f'<w:b/><w:color w:val="1F4E5F"/><w:sz w:val="{size}"/>')      # noqa: E731
    styles = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles {W}><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri" w:eastAsia="Calibri"/><w:sz w:val="22"/><w:lang w:val="en-IN"/></w:rPr></w:rPrDefault>'
              '<w:pPrDefault><w:pPr><w:spacing w:after="140" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults><w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
              + style("Title", "Title", '<w:spacing w:after="40"/>', '<w:b/><w:color w:val="1F4E5F"/><w:sz w:val="44"/>') + style("Subtitle", "Subtitle", '<w:spacing w:after="280"/>', '<w:color w:val="66757C"/>')
              + head(1, 32, 320) + head(2, 26, 240) + head(3, 23, 200) + style("ListParagraph", "List Paragraph", '<w:spacing w:after="60"/>', follow="ListParagraph")
              + style("TableText", "Table Text", '<w:spacing w:after="0" w:line="240" w:lineRule="auto"/>', '<w:sz w:val="20"/>', follow="TableText")
              + style("Code", "Code", '<w:shd w:val="clear" w:color="auto" w:fill="F2F5F6"/><w:spacing w:after="0" w:line="240" w:lineRule="auto"/>', '<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/><w:sz w:val="19"/>', follow="Code") + "</w:styles>")
    level = lambda n, fmt, text, font="": f'<w:lvl w:ilvl="{n}"><w:start w:val="1"/><w:numFmt w:val="{fmt}"/><w:lvlText w:val="{text}"/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="{500 + 400 * n}" w:hanging="320"/></w:pPr>{font}</w:lvl>'      # noqa: E731
    numbering = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:numbering {W}><w:abstractNum w:abstractNumId="0">' + "".join(level(n, "bullet", "•" if n % 2 == 0 else "–") for n in range(4)) + '</w:abstractNum><w:abstractNum w:abstractNumId="1">'
                 + "".join(level(n, ("decimal", "lowerLetter", "lowerRoman", "decimal")[n], f"%{n + 1}.") for n in range(4)) + '</w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
                 + "".join(f'<w:num w:numId="{n + 1}"><w:abstractNumId w:val="1"/><w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/></w:lvlOverride></w:num>' for n in range(1, numbered + 1)) + "</w:numbering>")
    doc = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {W}><w:body>' + "".join(body) + '<w:sectPr><w:footerReference w:type="default" r:id="rFoot"/><w:pgSz w:w="11906" w:h="16838"/>'
           '<w:pgMar w:top="1270" w:right="1270" w:bottom="1134" w:left="1270" w:header="600" w:footer="500" w:gutter="0"/></w:sectPr></w:body></w:document>')
    foot = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:ftr {W}>' + para(run(title[:90] + "  ·  ", '<w:color w:val="66757C"/><w:sz w:val="17"/>') + '<w:r><w:rPr><w:color w:val="66757C"/><w:sz w:val="17"/></w:rPr><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:rPr><w:color w:val="66757C"/><w:sz w:val="17"/></w:rPr>'
            '<w:instrText xml:space="preserve"> PAGE </w:instrText></w:r><w:r><w:rPr><w:color w:val="66757C"/><w:sz w:val="17"/></w:rPr><w:fldChar w:fldCharType="end"/></w:r>', "", '<w:jc w:val="right"/>') + "</w:ftr>")
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    rels = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rStyle" Type="{rel}/styles" Target="styles.xml"/>'
            f'<Relationship Id="rNum" Type="{rel}/numbering" Target="numbering.xml"/><Relationship Id="rFoot" Type="{rel}/footer" Target="footer1.xml"/>'
            + "".join(f'<Relationship Id="rLink{n}" Type="{rel}/hyperlink" Target="{escape(u, {chr(34): "&quot;"})}" TargetMode="External"/>' for n, u in enumerate(links, 1)) + "</Relationships>")
    kind = "application/vnd.openxmlformats-officedocument.wordprocessingml"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   f'<Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="{kind}.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="{kind}.styles+xml"/>'
                   f'<Override PartName="/word/numbering.xml" ContentType="{kind}.numbering+xml"/><Override PartName="/word/footer1.xml" ContentType="{kind}.footer+xml"/></Types>')
        z.writestr("_rels/.rels", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" Type="{rel}/officeDocument" Target="word/document.xml"/></Relationships>')
        for n, t in (("document.xml", doc), ("styles.xml", styles), ("numbering.xml", numbering), ("footer1.xml", foot), ("_rels/document.xml.rels", rels)):
            z.writestr("word/" + n, t)
    return {"tables": sum(k == "table" for k, _ in parts), "headings": sum(k == "heading" for k, _ in parts)}


# ------------------------------------------------------------------ the check
def office(path, pdf=None, timeout=90):
    """The real Excel or Word opens the file in the background. -> its findings, or {"away": why}"""
    out = tempfile.mktemp(suffix=".json")
    try:
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-STA", "-File", OFFICE, "-Path", path, "-Out", out, *(["-Pdf", pdf] if pdf else []), "-Seconds", str(timeout)],
                       capture_output=True, timeout=timeout + 30, creationflags=subprocess.CREATE_NO_WINDOW)
        with open(out, encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        return {"away": f"Office did not answer ({type(e).__name__})"}
    finally:
        if os.path.exists(out):
            os.remove(out)


def expected(sheets):
    """Every worked-out cell with the value found here: {(sheet, row, column): value}; None means Excel must show an error or nothing."""
    out = {}
    for s in sheets:
        for i, c in enumerate(s["cols"]):
            if "parts" in c:
                out.update({(s["name"], r, i + 1): row[i] for r, row in enumerate(s["rows"], 5)})
            if s["total"] and s["total"][i] is not None:
                out[(s["name"], 5 + len(s["rows"]), i + 1)] = s["total"][i]
    return out


def compare(want, found):
    """Excel's own results against the ones found here. -> [what is wrong]"""
    bad, have = [found["error"]] if found.get("error") else [], {(c["sheet"], c["row"], c["col"]): c for c in found.get("formulas") or []}
    for k, v in want.items():
        c = have.get(k)
        where = f"{k[0]}, row {k[1]}, column {k[2]}"
        if c is None:
            bad.append(f"{where}: no formula")
        elif v is None:
            bad.append(f"{where}: cannot be worked out (a division by zero or a missing value)")
        elif c.get("error") or not isinstance(c.get("value"), (int, float)):
            bad.append(f"{where}: Excel shows {c.get('text') or 'an error'}")
        elif abs(c["value"] - v) > max(1e-6, abs(v) * 1e-9):
            bad.append(f"{where}: Excel gets {c['value']}, expected {v}")
    return bad


def free_path(title, ext):
    os.makedirs(DIR, exist_ok=True)
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", title)
    base = " ".join(base.split()).strip(". ")[:80] or "Report"
    if re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", base, re.I):
        base = "Report " + base
    n, p = 1, os.path.join(DIR, base + ext)
    while os.path.exists(p):
        n += 1
        p = os.path.join(DIR, f"{base} ({n}){ext}")
    return p


def show(c, v):
    return "-" if v is None else f"{v * 100:.1f}%" if c["type"] == "percent" else f"{v:,.2f}"


def tool(args, opener=os.startfile, on_file=None):
    """make_report. -> (text for the model, failed)"""
    title = " ".join(str(args.get("title") or "").split())[:120]
    try:
        if not title:
            raise ReportError("give the report a title")
        if args.get("sheets"):
            if not isinstance(args["sheets"], list) or len(args["sheets"]) > MAX_SHEETS:
                raise ReportError(f"sheets is a list of at most {MAX_SHEETS}")
            taken = set()
            sheets = [tidy_sheet(s, n, taken) for n, s in enumerate(args["sheets"], 1)]
            path = free_path(title, ".xlsx")
            build_excel(path, title, sheets)
            want, found = expected(sheets), office(path)
            wrong = compare(want, found) if "away" not in found else [f"{k[0]}, row {k[1]}: cannot be worked out" for k, v in want.items() if v is None]
            facts = [f"Sheet \"{s['name']}\": {len(s['rows'])} rows" + (", totals " + ", ".join(f"{c['name']} {show(c, t)}" for c, t in zip(s["cols"], s["total"]) if t is not None) if s["total"] else ", no row with totals" if len(s["rows"]) > 1 else "") for s in sheets]
            checked = (f"Excel recalculated it: all {len(want)} formulas agree with a second calculation" if want else "Excel opened it without errors") if "away" not in found else f"{found['away']}; the formulas were only worked out once, by Alter"
            # the worked-out figures, so that what is said about the file is what stands in it
            for s in sheets:
                calc = [i for i, c in enumerate(s["cols"]) if "parts" in c]
                if calc and len(s["rows"]) <= 60:
                    facts += [f"  {next((str(v) for v in r if isinstance(v, str)), f'row {n}')[:40]}: " + ", ".join(f"{s['cols'][i]['name']} {show(s['cols'][i], r[i])}" for i in calc) for n, r in enumerate(s["rows"], 1)]
        elif str(args.get("markdown") or "").strip():
            path = free_path(title, ".docx")
            made = build_word(path, title, str(args["markdown"])[:400000])
            found = office(path)
            wrong = [] if "away" in found else (["Word found " + str(found.get("tables")) + f" tables instead of {made['tables']}"] if found.get("tables") != made["tables"] else []) + ([found["error"]] if found.get("error") else [])
            facts = [f"{made['headings']} headings, {made['tables']} tables" + (f", {found['pages']} page(s)" if found.get("pages") else "")]
            checked = "Word opened it and found everything in place" if "away" not in found else found["away"]
        else:
            raise ReportError("give sheets for an Excel file, or markdown for a Word document")
    except ReportError as e:
        return f"error: {e}. Nothing was made.", True
    if on_file:
        on_file(path)
    opened = ""
    if args.get("open") is not False:
        try:
            opener(path)
            opened = " and opened for the person"
        except OSError as e:
            opened = f" (it could not be opened: {e})"
    return (f"Saved as {path} (on this PC only){opened}.\n" + ("CHECK: " + checked + "." if not wrong else "CHECK FAILED: " + "; ".join(wrong[:8]) + ". Tell the person, or make it again with that put right.") + "\n" + "\n".join(facts)
            + "\nUse these figures when you speak about it."), bool(wrong)
