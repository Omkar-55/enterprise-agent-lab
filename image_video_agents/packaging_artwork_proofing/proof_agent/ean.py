"""EAN-13: check digit, and the bar pattern (used by the sample generator)."""
from __future__ import annotations

L = ["0001101", "0011001", "0010011", "0111101", "0100011", "0110001", "0101111", "0111011", "0110111", "0001011"]
G = ["0100111", "0110011", "0011011", "0100001", "0011101", "0111001", "0000101", "0010001", "0001001", "0010111"]
R = ["1110010", "1100110", "1101100", "1000010", "1011100", "1001110", "1010000", "1000100", "1001000", "1110100"]
PARITY = ["LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG", "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL"]


def check_digit(first12: str) -> int:
    s = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(first12))
    return (10 - s % 10) % 10


def problem(code: str) -> str | None:
    c = "".join(ch for ch in (code or "") if ch.isdigit())
    if len(c) != 13:
        return f"barcode number '{code}' is not 13 digits"
    if int(c[12]) != check_digit(c[:12]):
        return f"barcode {c} fails its check digit (should end in {check_digit(c[:12])})"
    return None


def bars(code: str) -> str:
    """Module string (1 = bar) for a 13-digit code."""
    p = PARITY[int(code[0])]
    left = "".join((L if p[i] == "L" else G)[int(d)] for i, d in enumerate(code[1:7]))
    right = "".join(R[int(d)] for d in code[7:13])
    return "101" + left + "01010" + right + "101"
