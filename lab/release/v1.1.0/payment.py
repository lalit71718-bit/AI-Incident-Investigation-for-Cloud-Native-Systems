"""How this shop takes a payment. Nothing here is real: no money, no customers."""


class Declined(Exception):
    pass


def charge(method: str, amount: float) -> dict:
    """`method` is "card:hdfc", "card:sbi", "upi" or "cod" (cash on delivery)."""
    kind = method.split(":")[0]
    if method == "declined":
        raise Declined
    if kind == "cod":
        return {"status": "to pay", "receipt": f"Pay Rs {amount:.2f} at the door"}
    bank = method.split(":")[1].upper()
    return {"status": "charged", "receipt": f"Paid Rs {amount:.2f} by {kind}, {bank} Bank"}
