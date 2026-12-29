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


def decode(img_path, box_1000: list[int] | None = None) -> str | None:
    """Read an EAN-13 from the bars themselves (no model), scanning a few rows across the box.
    Returns the 13 digits if a row decodes with a valid check digit, else None."""
    from PIL import Image

    img = Image.open(img_path).convert("L")
    W, H = img.size
    if box_1000:
        y0, x0, y1, x1 = box_1000
        img = img.crop((int(x0 / 1000 * W), int(y0 / 1000 * H), int(x1 / 1000 * W), int(y1 / 1000 * H)))
    w, h = img.size
    px = img.load()
    codes = {v: k for k, v in enumerate(L)}, {v: k for k, v in enumerate(G)}, {v: k for k, v in enumerate(R)}
    for frac in (0.3, 0.4, 0.5, 0.6, 0.2):
        y = int(h * frac)
        row = [1 if px[x, y] < 128 else 0 for x in range(w)]
        if 1 not in row:
            continue
        start, end = row.index(1), w - 1 - row[::-1].index(1)
        module = (end - start + 1) / 95
        if module < 1:
            continue
        bits = "".join("1" if row[min(w - 1, int(start + (i + 0.5) * module))] else "0" for i in range(95))
        if bits[:3] != "101" or bits[45:50] != "01010" or bits[92:] != "101":
            continue
        left, right = bits[3:45], bits[50:92]
        digits, parity = [], ""
        try:
            for i in range(6):
                chunk = left[i * 7:(i + 1) * 7]
                if chunk in codes[0]:
                    digits.append(codes[0][chunk]); parity += "L"
                else:
                    digits.append(codes[1][chunk]); parity += "G"
            digits += [codes[2][right[i * 7:(i + 1) * 7]] for i in range(6)]
            first = PARITY.index(parity)
        except (KeyError, ValueError):
            continue
        code = str(first) + "".join(map(str, digits))
        if problem(code) is None:
            return code
    return None
