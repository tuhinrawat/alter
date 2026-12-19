from money import parse_amount


class Ledger:
    def __init__(self):
        self.balances = {}
        self.history = []

    def open(self, name, opening="0"):
        self.balances[name] = parse_amount(opening)

    def balance(self, name):
        return self.balances[name]

    def transfer(self, src, dst, amount):
        cents = parse_amount(amount) if isinstance(amount, str) else amount
        self.balances[src] -= cents
        if self.balances[src] < 0:
            raise ValueError("insufficient funds")
        self.balances[dst] += cents
        self.history.append((src, dst, cents))

    def split(self, src, dsts, amount):
        cents = parse_amount(amount)
        share = cents // len(dsts)
        for d in dsts:
            self.transfer(src, d, share)
