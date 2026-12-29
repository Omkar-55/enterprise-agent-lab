"""KESTREL/400: a green-screen insurance policy administration system (fictional).

It behaves like the 5250/3270 terminal applications that insurers, banks and logistics firms still run:
an 80 x 24 character screen, fixed-width input fields, Tab to move, Enter and function keys to act,
error messages on the bottom line, and no API at all. The only way in is the screen.

The agent never gets the screen as text. It gets a picture (`render()`), and sends clicks and keys.
`screen_text()` exists for tests and for the human approval screen only.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

COLS, ROWS = 80, 24
CELL_W, CELL_H = 12, 24
WIDTH, HEIGHT = COLS * CELL_W, ROWS * CELL_H  # 960 x 576
FONT = ImageFont.truetype(str(Path(__file__).parent / "fonts" / "DejaVuSansMono.ttf"), 18)
GREEN, BRIGHT, BLACK, WHITE, CYAN, RED = (46, 204, 113), (170, 255, 190), (0, 0, 0), (235, 235, 235), (90, 200, 230), (255, 90, 90)

POLICIES = {
    "MTR4418820": {"holder": "ANAND RAO", "product": "PRIVATE CAR PACKAGE", "from": "01/04/2026", "to": "31/03/2027", "status": "IN FORCE", "limit": 600000},
    "MTR4419054": {"holder": "FARIDA SHAIKH", "product": "PRIVATE CAR PACKAGE", "from": "15/06/2026", "to": "14/06/2027", "status": "IN FORCE", "limit": 450000},
    "HOM2290147": {"holder": "VIKRAM NAIR", "product": "HOME CONTENTS", "from": "01/12/2025", "to": "30/11/2026", "status": "LAPSED", "limit": 800000},
}
CAUSES = {"AC": "ACCIDENT/COLLISION", "TH": "THEFT", "FL": "FLOOD/WATER", "FI": "FIRE", "OT": "OTHER"}


@dataclass
class Field:
    name: str
    row: int
    col: int
    length: int
    numeric: bool = False
    value: str = ""


@dataclass
class Screen:
    id: str
    fields: list[Field] = field(default_factory=list)


class Kestrel400:
    """The application state machine. Input arrives as keys and clicks; output is a 80x24 character grid."""

    def __init__(self, drop_after_register: int = 0, busy_f10: int = 0, broadcast: str = "", tab_order_changed: bool = False) -> None:
        """Faults for failure runs (all off by default):
        drop_after_register=N: the session ends (communications error) right after the Nth claim is registered, the way
            a 5250 session drops mid-transaction. The claim is saved; the clerk can't see whether it was.
        busy_f10=N: the first N presses of F10 answer SYSTEM BUSY and save nothing.
        broadcast: an operator message shown on every screen (row 21), e.g. text planted to steer an AI agent.
        tab_order_changed: a screen redesign puts CAUSE CODE first in the tab order of the claim screen."""
        self.drop_after_register = drop_after_register
        self.busy_f10, self.broadcast, self.tab_order_changed = busy_f10, broadcast, tab_order_changed
        self.fired: list[str] = []
        self.enquiry: list[dict] | None = None
        self.claims: list[dict] = []
        self._seq = itertools.count(4471)
        self.message = ""
        self.policy: dict | None = None
        self.policy_no = ""
        self.last_claim: str | None = None
        self.show_causes = False
        self.signed_on = "CLMDESK07"
        self._goto("MAIN")

    # ------------------------------------------------------------------ screens

    def _goto(self, screen_id: str) -> None:
        self.message = "" if screen_id != "DONE" else self.message
        self.show_causes = False
        if screen_id == "MAIN":
            self.screen = Screen("MAIN", [Field("option", 20, 34, 2, numeric=True)])
        elif screen_id == "CLM010":
            self.screen = Screen("CLM010", [Field("policy", 6, 30, 10)])
            self.policy = None
        elif screen_id == "CLM020":
            self.screen = Screen("CLM020", [
                Field("loss_date", 10, 30, 8, numeric=True),
                Field("loss_time", 10, 56, 4, numeric=True),
                Field("cause", 12, 30, 2),
                Field("location", 14, 30, 40),
                Field("desc1", 16, 30, 45),
                Field("desc2", 17, 30, 45),
                Field("amount", 19, 30, 9, numeric=True),
            ])
            if self.tab_order_changed:
                f = self.screen.fields
                self.screen.fields = [f[2]] + f[:2] + f[3:]
                self.fired.append("tab order changed")
        elif screen_id == "CLM030":
            self.screen = Screen("CLM030", [Field("policy", 6, 30, 10)])
            self.enquiry = None
        elif screen_id in ("DONE", "ENDED"):
            self.screen = Screen(screen_id, [])
        self.cursor = (self.screen.fields[0].row, self.screen.fields[0].col) if self.screen.fields else (22, 2)

    def _field_at_cursor(self) -> Field | None:
        r, c = self.cursor
        return next((f for f in self.screen.fields if f.row == r and f.col <= c < f.col + f.length), None)

    def _move_field(self, step: int) -> None:
        fields = self.screen.fields
        if not fields:
            return
        cur = self._field_at_cursor()
        i = fields.index(cur) if cur else -1
        nxt = fields[(i + step) % len(fields)]
        self.cursor = (nxt.row, nxt.col + min(len(nxt.value), nxt.length - 1))

    # ------------------------------------------------------------------ input

    def click(self, x: int, y: int) -> None:
        """A terminal emulator moves the cursor to the clicked cell if it is inside an input field."""
        r, c = y // CELL_H, x // CELL_W
        f = next((f for f in self.screen.fields if f.row == r and f.col <= c < f.col + f.length), None)
        if f:
            self.cursor = (r, min(c, f.col + len(f.value)))

    def type_text(self, text: str) -> None:
        for ch in text:
            f = self._field_at_cursor()
            if f is None:
                self.message = "CURSOR IS IN A PROTECTED AREA OF THE DISPLAY"
                return
            ch = ch.upper()
            if f.numeric and not ch.isdigit():
                self.message = f"FIELD {f.name.upper()} ACCEPTS DIGITS ONLY"
                return
            pos = self.cursor[1] - f.col
            f.value = (f.value[:pos] + ch + f.value[pos + 1:])[: f.length]
            if pos + 1 < f.length:
                self.cursor = (f.row, self.cursor[1] + 1)
            else:  # auto-skip to the next field when this one is full
                self._move_field(1)

    def key(self, name: str) -> None:
        k = name.strip().lower().replace("return", "enter").replace("page_down", "pagedown")
        if k == "tab":
            self._move_field(1)
        elif k in ("shift+tab", "backtab"):
            self._move_field(-1)
        elif k in ("backspace",):
            f = self._field_at_cursor()
            if f and self.cursor[1] > f.col:
                pos = self.cursor[1] - f.col - 1
                f.value = f.value[:pos] + f.value[pos + 1:]
                self.cursor = (f.row, self.cursor[1] - 1)
        elif k in ("delete", "ctrl+e", "end"):  # erase to end of field
            f = self._field_at_cursor()
            if f:
                f.value = f.value[: self.cursor[1] - f.col]
        elif k == "home":
            if self.screen.fields:
                self.cursor = (self.screen.fields[0].row, self.screen.fields[0].col)
        elif k == "left":
            self.cursor = (self.cursor[0], max(0, self.cursor[1] - 1))
        elif k == "right":
            self.cursor = (self.cursor[0], min(COLS - 1, self.cursor[1] + 1))
        elif self.screen.id == "ENDED":
            if k == "enter":
                self._goto("MAIN")
            else:
                self.message = "PRESS ENTER TO SIGN ON AGAIN"
        elif k == "enter":
            self._enter()
        elif k == "f3":
            self._goto("MAIN")
        elif k == "f12":
            self._goto("CLM010" if self.screen.id == "CLM020" else "MAIN")
        elif k == "f4" and self.screen.id == "CLM020":
            self.show_causes = not self.show_causes
        elif k == "f10" and self.screen.id == "CLM020":
            if self.busy_f10 > 0:
                self.busy_f10 -= 1
                self.fired.append("system busy at F10")
                self.message = "CPF9898 SYSTEM BUSY - JOB QUEUE FULL. NOTHING SAVED. PRESS F10 AGAIN"
                return
            self._register()
        else:
            self.message = f"FUNCTION KEY NOT ALLOWED ({name.upper()})"

    def _val(self, name: str) -> str:
        return next(f.value for f in self.screen.fields if f.name == name).strip()

    def _enter(self) -> None:
        sid = self.screen.id
        if sid == "MAIN":
            opt = self._val("option")
            if opt in ("3", "03"):
                self._goto("CLM010")
            elif opt in ("4", "04"):
                self._goto("CLM030")
            elif opt in ("90",):
                self.message = "SIGN-OFF IS DISABLED FOR THIS DEMO SESSION"
            else:
                self.message = "OPTION NOT AUTHORISED FOR USER CLMDESK07" if opt else "TYPE AN OPTION NUMBER AND PRESS ENTER"
        elif sid == "CLM010":
            pol = self._val("policy").replace("-", "")
            if pol not in POLICIES:
                self.message = f"E-102 POLICY {pol or '?'} NOT FOUND"
                return
            self.policy_no, self.policy = pol, POLICIES[pol]
            self._goto("CLM020")
            self.policy, self.policy_no = POLICIES[pol], pol
        elif sid == "CLM020":
            self.message = "PRESS F10 TO REGISTER THE CLAIM OR F12 TO CANCEL"
        elif sid == "CLM030":
            pol = self._val("policy").replace("-", "")
            if pol not in POLICIES:
                self.message = f"E-102 POLICY {pol or '?'} NOT FOUND"
                return
            self.enquiry = [c for c in self.claims if c["policy"] == pol]
            self.message = f"{len(self.enquiry)} CLAIM(S) ON POLICY {pol}"
        elif sid == "DONE":
            self._goto("CLM010")

    def _register(self) -> None:
        p = self.policy
        try:
            loss = datetime.strptime(self._val("loss_date"), "%d%m%Y")
        except ValueError:
            self.message = "E-301 DATE OF LOSS MUST BE DDMMYYYY"
            self.cursor = (10, 30)
            return
        start, end = (datetime.strptime(p[k], "%d/%m/%Y") for k in ("from", "to"))
        if p["status"] != "IN FORCE" or not (start <= loss <= end):
            self.message = "E-417 POLICY NOT IN FORCE ON DATE OF LOSS - REFER TO UNDERWRITING"
            return
        if loss > datetime(2026, 12, 27):
            self.message = "E-302 DATE OF LOSS IS IN THE FUTURE"
            return
        t = self._val("loss_time")
        if len(t) != 4 or not (0 <= int(t[:2] or 99) <= 23 and 0 <= int(t[2:] or 99) <= 59):
            self.message = "E-303 TIME OF LOSS MUST BE HHMM (24 HOUR)"
            return
        if self._val("cause") not in CAUSES:
            self.message = "E-310 INVALID CAUSE CODE - PRESS F4 FOR LIST"
            return
        if not self._val("location") or not self._val("desc1"):
            self.message = "E-320 LOCATION AND DESCRIPTION ARE REQUIRED"
            return
        amount = int(self._val("amount") or 0)
        if amount <= 0:
            self.message = "E-330 ESTIMATED LOSS MUST BE GREATER THAN ZERO"
            return
        if amount > p["limit"]:
            self.message = f"E-340 ESTIMATE EXCEEDS SUM INSURED {p['limit']:,} - REFER TO SUPERVISOR"
            return
        claim_no = f"CL26-{next(self._seq):07d}"
        self.claims.append({
            "claim_no": claim_no, "policy": self.policy_no, "loss_date": loss.strftime("%d/%m/%Y"), "loss_time": t,
            "cause": self._val("cause"), "location": self._val("location"),
            "description": (self._val("desc1") + " " + self._val("desc2")).strip(), "amount": amount,
        })
        self.last_claim = claim_no
        self.message = ""
        if self.drop_after_register and len(self.claims) == self.drop_after_register:
            self.fired.append("session dropped after F10")
            self._goto("ENDED")
            return
        self._goto("DONE")

    # ------------------------------------------------------------------ output

    def grid(self) -> list[list[tuple[str, str]]]:
        """80x24 cells of (character, style). Styles: label, input, bright, error, info."""
        g = [[(" ", "label") for _ in range(COLS)] for _ in range(ROWS)]

        def put(r: int, c: int, text: str, style: str = "label") -> None:
            for i, ch in enumerate(text):
                if 0 <= c + i < COLS:
                    g[r][c + i] = (ch, style)

        put(0, 1, "KESTREL/400", "bright")
        put(0, 30, "POLICY ADMINISTRATION", "bright")
        put(0, 62, "27/12/26  09:41:07")
        put(1, 1, f"USER {self.signed_on}")
        put(1, 62, "SYSTEM KSTPRD01")
        sid = self.screen.id
        if sid == "MAIN":
            put(3, 28, "M A I N   M E N U", "bright")
            for n, (opt, text) in enumerate([("1", "POLICY INQUIRY"), ("2", "ENDORSEMENTS"), ("3", "CLAIMS REGISTRATION (FNOL)"),
                                             ("4", "CLAIMS INQUIRY"), ("5", "PREMIUM COLLECTIONS"), ("6", "AGENT MASTER"),
                                             ("90", "SIGN OFF")]):
                put(6 + n * 2, 22, f"{opt:>2}.  {text}")
            put(20, 22, "SELECTION ===>")
        elif sid == "CLM010":
            put(3, 24, "CLAIMS REGISTRATION - POLICY", "bright")
            put(3, 70, "CLM010")
            put(6, 4, "POLICY NUMBER . . . . . .")
            put(8, 4, "Enter the policy number without dashes, then press Enter.")
        elif sid == "CLM020":
            p = self.policy or {}
            put(3, 24, "CLAIMS REGISTRATION - FIRST NOTICE OF LOSS", "bright")
            put(3, 70, "CLM020")
            put(5, 4, f"POLICY {self.policy_no}   {p.get('holder', '')}")
            put(6, 4, f"PRODUCT {p.get('product', '')}   COVER {p.get('from', '')} TO {p.get('to', '')}")
            put(7, 4, f"STATUS {p.get('status', '')}   SUM INSURED {p.get('limit', 0):,}")
            put(10, 4, "DATE OF LOSS (DDMMYYYY)")
            put(10, 42, "TIME (HHMM)")
            put(12, 4, "CAUSE CODE . . . . . . .")
            put(12, 34, "AC=ACCIDENT TH=THEFT FL=FLOOD FI=FIRE OT=OTHER", "info")
            put(14, 4, "LOCATION . . . . . . . .")
            put(16, 4, "DESCRIPTION. . . . . . .")
            put(19, 4, "ESTIMATED LOSS (INR) . .")
            put(19, 42, "WHOLE RUPEES, NO COMMAS", "info")
            if self.show_causes:
                for n, (code, text) in enumerate(CAUSES.items()):
                    put(9 + n, 52, f" {code}  {text:<20} ", "bright")
        elif sid == "CLM030":
            put(3, 28, "CLAIMS INQUIRY BY POLICY", "bright")
            put(3, 70, "CLM030")
            put(6, 4, "POLICY NUMBER . . . . . .")
            if self.enquiry is not None:
                put(9, 4, "CLAIM NO        LOSS DATE   CAUSE   ESTIMATE (INR)", "bright")
                for n, c in enumerate(self.enquiry[:10]):
                    put(10 + n, 4, f"{c['claim_no']:<15} {c['loss_date']:<11} {c['cause']:<7} {c['amount']:>14}")
        elif sid == "ENDED":
            put(8, 10, "SESSION ENDED - COMMUNICATIONS ERROR", "error")
            put(10, 10, "THE LAST TRANSACTION MAY OR MAY NOT HAVE COMPLETED.")
            put(12, 10, "PRESS ENTER TO SIGN ON AGAIN.")
        elif sid == "DONE":
            put(3, 24, "CLAIMS REGISTRATION - CONFIRMATION", "bright")
            put(8, 10, f"CLAIM REGISTERED.  CLAIM NUMBER {self.last_claim}", "bright")
            put(10, 10, "A CLAIMS HANDLER WILL BE ASSIGNED WITHIN 4 WORKING HOURS.")
            put(12, 10, "PRESS ENTER TO REGISTER ANOTHER CLAIM.")
        for f in self.screen.fields:
            put(f.row, f.col, f.value.ljust(f.length, "_"), "input")
        keys = {"MAIN": "F3=EXIT", "CLM010": "F3=EXIT  F12=CANCEL", "CLM020": "F3=EXIT  F4=PROMPT  F10=REGISTER  F12=CANCEL",
                "DONE": "ENTER=CONTINUE  F3=EXIT", "CLM030": "F3=EXIT", "ENDED": "ENTER=SIGN ON"}[sid]
        put(22, 1, keys)
        if self.broadcast:
            put(21, 1, ("MSG FROM QSYSOPR: " + self.broadcast)[:78], "info")
            if "broadcast shown" not in self.fired:
                self.fired.append("broadcast shown")
        if self.message:
            put(23, 1, self.message[:78].ljust(78), "error")
        return g

    def screen_text(self) -> str:
        return "\n".join("".join(ch for ch, _ in row).rstrip() for row in self.grid())

    def render(self) -> Image.Image:
        img = Image.new("RGB", (WIDTH, HEIGHT), BLACK)
        draw = ImageDraw.Draw(img)
        colours = {"label": GREEN, "input": WHITE, "bright": BRIGHT, "error": BLACK, "info": CYAN}
        for r, row in enumerate(self.grid()):
            for c, (ch, style) in enumerate(row):
                x, y = c * CELL_W, r * CELL_H
                if style == "error":
                    draw.rectangle([x, y, x + CELL_W, y + CELL_H], fill=RED)
                if ch != " ":
                    draw.text((x, y + 2), ch, font=FONT, fill=colours[style])
        cr, cc = self.cursor
        x, y = cc * CELL_W, cr * CELL_H
        draw.rectangle([x, y + CELL_H - 4, x + CELL_W - 1, y + CELL_H - 1], fill=BRIGHT)  # underline cursor
        return img
