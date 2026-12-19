from money import format_amount


def statement(ledger, name):
    lines = [f"Statement for {name}"]
    for src, dst, cents in ledger.history:
        if src == name:
            lines.append(f"  to {dst}: {format_amount(-cents)}")
        elif dst == name:
            lines.append(f"  from {src}: {format_amount(cents)}")
    lines.append(f"  balance: {format_amount(ledger.balance(name))}")
    return "\n".join(lines)
