"""Policy answer desk: an employee asks a policy question and gets an answer card where every quote is checked.

    "What's the hotel limit in Pune?" ─► the answer, the quoted section with its document and date, and
         the employee's own case worked out in code ("For metro cities the limit is ₹7,500 a night")
    The travel policy and the expense policy disagree on hotels ─► the newer one is used, the card says so,
         and a note to both owners is drafted
    A question the policies don't answer, or a request for an exception ─► "not in the policies" or "not mine
         to give", and a draft to the policy owner, never a guess
Demo only: nothing is sent.
"""

from __future__ import annotations

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.server import Session, Turn

from answer import Answer, llm_answer, owner_for, rule_answer, superseded_lines
from policies import CURRENT, POLICIES, SECTIONS

CITY_WORDS = {"metro": "in a metro city", "elsewhere": "in a city outside the metro list"}


class PolicyAnswerAgent:
    title = "Policy answer desk (quoted answers, A2UI)"
    greeting = ("Ask me about the expense, travel, leave, remote-working or IT policy. Every answer quotes the policy "
                "word for word, and I'll say so when the policies don't cover something. Try *\"What's the hotel "
                "limit in Pune?\"*, *\"Can I work from Dubai for 3 weeks?\"* or *\"Can I use ChatGPT with customer "
                "data?\"*. Nothing is sent.")

    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        if action:
            act = action["action"]
            name, ctx = act.get("name"), act.get("context") or {}
            if act.get("surfaceId") != st.get("sid"):
                return Turn(reply="That answer is out of date; ask again.")
            if name == "clarify" and ctx.get("city") in CITY_WORDS:
                return self._ask(session, llm, f"{st['question']} ({CITY_WORDS[ctx['city']]})")
            if name == "draft_owner":
                return self._draft(session)
            return Turn(reply=f"I don't know how to handle '{name}'.")
        text = (message or "").strip()
        if not text:
            return Turn(reply="Ask me a policy question, for example \"How long do I have to submit a claim?\"")
        return self._ask(session, llm, text)

    # ------------------------------------------------------------ answering
    def _ask(self, session: Session, llm: LLM, question: str) -> Turn:
        notes: list[str] = []
        if llm.is_mock:
            a = rule_answer(question)
        else:
            try:
                a = llm_answer(llm, question)
            except LLMError as exc:
                notes.append(f"Model failed, used rules instead: {exc}")
                a = rule_answer(question)
        notes += a.notes
        st = session.state
        old, sid = st.get("sid"), session.new_surface_id("ans")
        st.update(sid=sid, question=question, answer=a, drafted=False)
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, self._components(a), self._data(a, False))]
        return Turn(reply=self._reply(a), messages=msgs, notes=notes)

    def _status(self, a: Answer) -> tuple[str, str]:
        if not a.covered:
            return "Not in the policies", "attention"
        if a.needs == "city":
            return "Needs the city", "attention"
        if a.needs == "owner":
            return "Owner to decide", "attention"
        return "Answered from policy", "positive"

    def _reply(self, a: Answer) -> str:
        if not a.covered:
            return "The policies I can see don't cover that, so I haven't guessed. There's a draft question to the policy team on the card."
        head = a.cites[0][0]
        extra = {"city": " The limit depends on the city: pick one on the card.",
                 "owner": f" Exceptions are for the {owner_for(a)} to decide; a draft note is on the card."}.get(a.needs, "")
        if a.overridden:
            extra += " Two policies disagree on this; the card says which one applies."
        return f"Answered from {head}." + (f" {a.calc}" if a.calc else "") + extra

    def _draft_text(self, a: Answer) -> str:
        owner = owner_for(a)
        lines = [f"**To:** {owner} · draft, not sent", "", "Hi,", ""]
        if not a.covered:
            lines.append(f"An employee asked: \"{a.question}\". I couldn't find this in the expense, travel, leave, "
                         "remote-working or IT policies. Could you say which policy covers it, or whether it needs one?")
        elif a.needs == "owner":
            lines.append(f"An employee asked: \"{a.question}\". The policy is {a.cites[0][0]}; they're asking for an "
                         "exception, which is yours to decide.")
        else:
            lines.append(f"An employee asked: \"{a.question}\", answered from {a.cites[0][0]}. Could you confirm "
                         "the answer still holds?")
        for loser in a.overridden:
            winner = a.cites[0][0] if a.cites else ""
            lines.append(f"\n{loser} ({SECTIONS[loser][0].title}) and {winner} ({SECTIONS[winner][0].title}) give "
                         f"different hotel limits. I used the newer one, {winner}; could the owners agree one figure?")
        lines += ["", "Thanks"]
        return "\n".join(lines)

    def _draft(self, session: Session) -> Turn:
        st = session.state
        a: Answer = st["answer"]
        st["drafted"] = True
        return Turn(reply=f"Drafted a note to the {owner_for(a)} in the Draft tab. It hasn't been sent.",
                    messages=[b.update_data_model(st["sid"], self._data(a, True))])

    # ------------------------------------------------------------ screen
    def _data(self, a: Answer, drafted: bool) -> dict:
        status, _ = self._status(a)
        quotes = []
        for sid, quote in a.cites:
            pol, sec = CURRENT[sid]
            quotes.append({"head": f"**{sid}** · {sec.heading}",
                           "meta": f"{pol.title}, effective {pol.effective:%d %b %Y}, owner {pol.owner} · "
                                   "checked word for word",
                           "text": f"“{quote}”"})
        if not quotes:
            quotes = [{"head": "No passage found", "meta": "", "text": "Nothing in the current policies answers this."}]
        searched = [p for p in POLICIES.values() if not p.superseded_by]
        checks = [f"**Searched:** {len(searched)} current policies ({', '.join(p.title.lower() for p in searched)})"]
        checks += [f"**Not used:** {x}" for x in superseded_lines()]
        for loser in a.overridden:
            winner = a.cites[0][0] if a.cites else ""
            checks.append(f"**Conflict:** {loser} ({SECTIONS[loser][0].title}, {SECTIONS[loser][0].effective:%b %Y}) "
                          f"says \"{SECTIONS[loser][1].text}\" The newer {winner} "
                          f"({SECTIONS[winner][0].effective:%b %Y}) is used. A note to both owners is in the draft.")
        checks.append("**Quotes:** each is checked word for word against the current policy before it's shown")
        checks.append("**Your case:** worked out in code from the policy's own figures, not by the model"
                      if a.calc else "**Your case:** nothing to work out from the question")
        checks += [f"**Dropped:** {n}" for n in a.notes]
        conflict = ""
        if a.overridden and a.cites:
            w, l = a.cites[0][0], a.overridden[0]
            conflict = (f"**Two policies disagree:** the {SECTIONS[l][0].title.lower()} ({l}, "
                        f"{SECTIONS[l][0].effective:%b %Y}) gives a different figure. The newer {w} "
                        f"({SECTIONS[w][0].effective:%b %Y}) applies; the owners can be told from the Draft tab.")
        return {"status": status, "lead": a.lead, "calc": a.calc and f"**For you:** {a.calc}", "conflict": conflict,
                "quotes": quotes, "checks": [{"line": x} for x in checks],
                "draft": self._draft_text(a) if drafted else "Press **Draft a note to the owner** to prepare one. Nothing is sent."}

    def _components(self, a: Answer) -> list[dict]:
        _, tone = self._status(a)
        acts = []
        if a.needs == "city":
            acts += ["city_label", "btn_metro", "btn_else"]
        acts.append("btn_owner")
        return [
            b.card("root", "body"),
            b.column("body", ["hdr", "q", "lead", "calc", "conflict", "acts", "tabs"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", "## Policy answer"),
            b.status_badge("badge", b.path("/status"), tone=tone),
            b.text("q", f"You asked: {a.question}", variant="caption"),
            b.text("lead", b.path("/lead")),
            b.text("calc", b.path("/calc")),
            b.text("conflict", b.path("/conflict"), variant="caption"),
            b.row("acts", acts, align="center"),
            *([b.text("city_label", "Which city?", variant="caption")] if a.needs == "city" else []),
            *(b.labelled_button("btn_metro", "Metro city", "clarify", context={"city": "metro"}, variant="borderless")
              if a.needs == "city" else []),
            *(b.labelled_button("btn_else", "Elsewhere", "clarify", context={"city": "elsewhere"}, variant="borderless")
              if a.needs == "city" else []),
            *b.labelled_button("btn_owner", "Draft a note to the owner", "draft_owner",
                               variant="primary" if a.needs == "owner" or not a.covered else "borderless"),
            {"id": "tabs", "component": "Tabs", "tabs": [
                {"title": "Quoted policy", "child": "quotes"}, {"title": "Checks", "child": "checks"},
                {"title": "Draft to owner", "child": "draft"}]},
            {"id": "quotes", "component": "List", "children": {"path": "/quotes", "componentId": "q_card"}},
            b.card("q_card", "q_body"),
            b.column("q_body", ["q_head", "q_meta", "q_text"]),
            b.text("q_head", b.path("head")),
            b.text("q_meta", b.path("meta"), variant="caption"),
            b.text("q_text", b.path("text")),
            {"id": "checks", "component": "List", "children": {"path": "/checks", "componentId": "chk"}},
            b.text("chk", b.path("line")),
            b.text("draft", b.path("/draft")),
        ]
