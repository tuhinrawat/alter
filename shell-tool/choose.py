"""choose.py - picks from several options by conditions, in code. A model that compares a dozen rows in its head skips one now and then and
explains the wrong choice convincingly; here every option is tested against every condition and every one is named in the result.
"""
import re
from decimal import Decimal

RULES = {"at most": lambda a, b: a <= b, "at least": lambda a, b: a >= b, "equals": lambda a, b: a == b, "below": lambda a, b: a < b, "above": lambda a, b: a > b}
NUMBER = re.compile(r"(?<![\w.,])-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![\d]|[.,]\d)")
MOST = 200
TOOL = {
    "name": "compare_options",
    "description": "Pick the right one from several options by conditions, worked out exactly by code: the cheapest supplier that fits a budget, delivers in time and accepts the quantity; the best flight, flat, product or date. Use it every time a choice or a ranking among three or more options depends on numbers; never "
                   "decide that in your head. Not for which share to buy or sell. Pass every option you know, also those that look unfit, with the numbers exactly as you found them, and every condition the person gave.",
    "inputSchema": {"type": "object", "properties": {
        "options": {"type": "array", "minItems": 2, "maxItems": MOST, "description": "all options", "items": {"type": "object", "properties": {
            "name": {"type": "string"}, "values": {"type": "object", "description": 'the numbers by field, with their unit, the same fields for every option, such as {"price": "EUR 46.10", "delivery": "20 days"}; leave out what is not known', "additionalProperties": {"type": ["string", "number"]}}}, "required": ["name", "values"]}},
        "conditions": {"type": "array", "description": "what an option has to meet; empty if the person gave none", "items": {"type": "object", "properties": {
            "field": {"type": "string"}, "rule": {"type": "string", "enum": list(RULES)}, "value": {"type": ["string", "number"]},
            "times": {"type": "number", "description": "multiply the option's number by this first, such as 300 when a budget has to pay for 300 pieces at a price each; otherwise leave it out"}}, "required": ["field", "rule", "value"]}},
        "best": {"type": "object", "description": "which of those that fit is best", "properties": {"field": {"type": "string"}, "want": {"type": "string", "enum": ["lowest", "highest"]}}, "required": ["field", "want"]}},
        "required": ["options", "conditions", "best"]}}


class Unclear(Exception):
    pass


def number(v, where):
    """-> (Decimal, its unit). Only what can be read in one way counts: no ranges, no 46,10."""
    if isinstance(v, bool) or v is None:
        raise Unclear(f"{where}: {v!r} is not a number")
    t = " ".join(str(v).split())
    found = NUMBER.findall(t)
    if len(found) != 1 or re.search(r"\d", NUMBER.sub("", t, count=1)):
        raise Unclear(f"{where}: {t!r} is not one clear number; write it like 1234.50, with its unit")
    unit = re.sub(r"[^\w€$£₹%]+", " ", re.sub(r"\b(?:per|a|each)\b.*|/.*", " ", NUMBER.sub(" ", t, count=1).casefold())).strip()
    return Decimal(found[0].replace(",", "")), re.sub(r"\b(\w{3,})s\b", r"\1", unit)      # day, days


def show(n):
    return f"{n.normalize():f}" if n == n.to_integral() else f"{n:f}"


def tool(args):
    """-> (text, failed)"""
    try:
        options, conditions, best = args.get("options"), args.get("conditions") or [], args.get("best") or {}
        if not isinstance(options, list) or len(options) < 2 or not all(isinstance(o, dict) and isinstance(o.get("values"), dict) and str(o.get("name") or "").strip() for o in options):
            raise Unclear("options: a list of at least two, each with name and values")
        if len(options) > MOST:
            raise Unclear(f"at most {MOST} options")
        key = lambda t: " ".join(str(t).split()).casefold()           # noqa: E731
        names = [" ".join(str(o["name"]).split())[:120] for o in options]
        if len({key(n) for n in names}) != len(names):
            raise Unclear("two options have the same name; give each its own")
        rows = [{key(k): v for k, v in o["values"].items()} for o in options]
        known = {k for r in rows for k in r}
        units = {}

        def value(i, field):
            v = rows[i].get(key(field))
            if v in (None, ""):
                return None
            n, unit = number(v, f"{names[i]}, {field}")
            units.setdefault(key(field), {}).setdefault(unit, names[i])
            return n
        tests = []
        for c in conditions:
            if not isinstance(c, dict) or c.get("rule") not in RULES or key(c.get("field") or "") not in known:
                raise Unclear(f"condition {c}: field must be one of {', '.join(sorted(known))}, and rule one of {', '.join(RULES)}")
            times = number(c["times"], "times")[0] if c.get("times") not in (None, "") else Decimal(1)
            tests.append((c["field"], c["rule"], number(c.get("value"), f"condition on {c['field']}")[0], times))
        if key(best.get("field") or "") not in known or best.get("want") not in ("lowest", "highest"):
            raise Unclear(f"best: field must be one of {', '.join(sorted(known))}, and want lowest or highest")
        fit, out, unsure = [], [], []
        for i, name in enumerate(names):
            no, gap = [], []
            for field, rule, limit, times in tests:
                n = value(i, field)
                if n is None:
                    gap.append(field)
                elif not RULES[rule](n * times, limit):
                    no.append(f"{field} {show(n)}" + (f" x {show(times)} = {show(n * times)}" if times != 1 else "") + f" is not {rule} {show(limit)}")
            score = value(i, best["field"])
            if score is None and best["field"] not in gap:
                gap.append(best["field"])
            if no:
                out.append(f"- {name}: no, " + "; ".join(no))
            elif gap:
                unsure.append(name)
                out.append(f"- {name}: cannot be judged, not known: {', '.join(gap)}")
            else:
                fit.append((score, name))
                out.append(f"- {name}: fits, {best['field']} {show(score)}")
        mixed = {f: u for f, u in units.items() if len(u) > 1}
        if mixed:
            raise Unclear("different units in one field: " + "; ".join(f"{f}: " + ", ".join(f"{u or 'no unit'} ({n})" for u, n in us.items()) for f, us in mixed.items()) + ". Give all options in the same unit")
        fit.sort(key=lambda x: x[0], reverse=best["want"] == "highest")
        top = [n for s, n in fit if s == fit[0][0]]
        head = (f"RESULT: {top[0]} is the one to take: {best['want']} {best['field']} ({show(fit[0][0])}) of the {len(fit)} that fit." if len(top) == 1 else
                f"RESULT: {' and '.join(top)} are equal: {best['want']} {best['field']} ({show(fit[0][0])}) of the {len(fit)} that fit. Tell the person, or ask what decides.") if fit else "RESULT: none of them meets every condition. Say so; do not pick one that fails."
        if unsure:
            head += f" But {', '.join(unsure)} could not be judged, so find the missing facts first or say so."
        order = "\nIn order: " + ", ".join(f"{n} ({show(s)})" for s, n in fit) if len(fit) > 1 else ""
        return f"{head}{order}\n\nEvery one of the {len(names)} options, tested by code:\n" + "\n".join(out) + "\n\nTake this result as it is and give these reasons. If an option or a condition is missing here, call the tool again with it.", False
    except Unclear as e:
        return f"error: {e}. Nothing was compared.", True
