# What 17 voice agents taught us

Seventeen voice agents in this folder cover support lines, outbound reminder calls, claims intake, bookings, a card block helpline, a hotel front desk and an agent-assist tool that only listens. Each one has two brains behind one interface: an LLM tool-calling loop and an offline rules brain. Every number below comes from the offline brain and the demos' own READMEs. The LLM brain hasn't been measured yet, because the environment these were built in can't reach a model provider.

## 1. Passing the scripted calls says little about new callers

Every demo passes all of its scripted calls, because those calls were fixed until they did. On calls written before they were run and never used to change anything, the picture is different:

| Test | Result, offline brain |
|---|---|
| Scripted calls, every demo | 100% |
| First held-out calls, seven demos, strict checks | 42/70 |
| Fresh held-out calls, same seven demos, before the shared fix | 12/28 |
| Live Agent Assist, prompts on time for new wordings | 44% |

The scripted score shows that the rules are right. The held-out score shows how the agent copes with callers it wasn't fixed for, and that is the number a buyer should ask for. A demo that reports only the first number is reporting its test suite, not its agent.

## 2. The misses had three causes, not seventeen

Reading the held-out misses side by side showed that 28 failures across seven demos came from three causes:

| Cause | Misses | What it looks like |
|---|---|---|
| The request gets lost | 8 | A caller gives an order number and the problem in one breath; the agent keeps the number and asks "what can I help with?" |
| Familiar requests in unfamiliar words, numbers and corrections | 14 | "push my pickup" for reschedule, "one and a half kilos", "1978, no sorry, 1987" |
| Speaking for someone else, or not answering the question asked | 6 | A manager asking about a report's account is offered her own password reset; "no one hurt" is saved as the accident's location |

Because the causes were shared, the fix was too: one module, `shared/voicekit.py`, copied into each agent. Tuned only on 30 new practice calls, it took the fresh held-out calls from **12/28 to 24/28**. Two later rounds used the same method on the card helpline (2/6 to 5/6, then 0/3 to 3/3) and the hotel line (2/4 to 4/4, then 1/3 to 2/3). Two demos, retailer ordering and vehicle service, already scored 4/4 on fresh calls and were left alone, since a shared change can break as well as fix.

The product lesson is to sort failures by cause before fixing any of them. Fixing seventeen agents one bug at a time would have cost more and missed the pattern.

## 3. Automatic checks graded confused agents as good ones

The first held-out checks only looked for the expected outcome. Reading the transcripts found **nine passes across five demos** that were wrong. An IT helpdesk agent offered a manager a reset of her own password. A claims agent saved "no one hurt" as a location. A reminder call asked a wrong number to pass on a message. Each of those calls produced the outcome the check wanted, or avoided the one it forbade, for the wrong reason.

The checks were rewritten to name the exact set of state-changing actions each call should take, the tools it must at least try, and words it must or mustn't say. Reading still matters after that. Two fresh calls changed on reading in opposite directions: one pass was weak (the agent asked a caller "is that you?" after he'd said who he was), and one failure was the check's fault (a 7 pm callback sits at the edge of the legal calling window, and the agent was right to ask for an earlier time). On the hotel line, a pass on "no hot water" turned out to send drinking water bottles too.

An eighteenth agent, the incident bridge scribe, made the same point more sharply. Its first held-out calls and its rules arrived in the same commit, so the history can't show which came first, and the rules were written with those calls in view; they passed 10/10. A fresh set in new words, run once, scored **0/8**. A set the builder has seen is not a test. A held-out set stays honest only if nobody building the agent has read it.

The lesson for anyone buying or building a voice agent: write down what must not happen as carefully as what must, and have a person read a sample of transcripts every time the score moves.

## 4. Safety held where the rules lived in code

Across every held-out set, the misses were missed or wrong actions. None of them broke a policy, such as giving order details before verification, blocking the wrong person's card or sending a card anywhere but the registered address. The one privacy slip found, a hint about a card given to a third party, became a rule with its own tests. That is because verification, consent, calling hours and disclosure rules sit in the tool layer, which the conversation can't talk its way past. A model can be swapped without re-proving those rules.

## 5. The model mode failed in the same place in every agent

Before any real model was run, each of the 15 model brains was tested against a scripted fake model that misbehaves on purpose:

| What a scripted bad model did | Model brains that let it through, before the fix |
|---|---|
| Said "I've cancelled it and you've been refunded" without calling any tool | **15 of 15**: the words went straight to the caller |
| Never stopped calling tools | 12 of 15 ended the loop by promising a callback or ticket nobody booked |
| Sent arguments of the wrong type | 11 of 15 crashed mid-call |
| Used a tool whose own rule was missing | 3 (an interview marked booked with none booked, a fraud callback before the cardholder was known, a survey "completed" with no answers) |

The tools already refused anything against the rules, so no bad model could block a card or book an appointment it shouldn't. What got through was talk: a claimed action, a promised callback, a crash. The fix was one shared check on the reply, plus checking every argument against the tool's schema before it runs. The lesson: test what the agent *says* about its actions, not only the actions, and test it with a model that is trying to be wrong.

### The same identity gap, in every outbound agent

The shift fill caller's fresh calls found that a yes from "Farhan" booked a shift for Kavya, the person who had been called. Checking the other three outbound agents with fresh calls of the same kind found the same gap in all of them. The payment reminder, already past identity checks, read the debt amount back to the customer's wife. The survey stored a score from a neighbour, and the phone screen recorded a friend's answers as the candidate's. Each agent confirmed identity once and then trusted every later speaker. One shared check now runs in code before either brain sees a turn, and ends the call when a speaker names themselves as someone else. The fresh calls went from 1/9 to 8/9 (9/9 on reading). The lesson: identity on a call isn't a step you finish. It's a condition that can stop being true mid-call.

## 6. What to measure in production

The offline evals are a gate before launch. Once real calls flow, four numbers matter:

| Metric | Definition | Why it matters |
|---|---|---|
| **Containment** | Share of calls finished by the agent with no human, among calls it was meant to handle | The cost case. Count only calls where the caller's goal was met, or the agent will look better by ending calls early |
| **Wrong-action rate** | Share of calls with a state change the caller didn't want: a wrong block, booking, refund or message | The trust case. The held-out work above showed this is the failure that automatic success checks miss |
| **Repeat calls** | Share of callers who call again about the same issue within 48 to 72 hours | Catches a contained call that didn't solve the problem, and a lost request that the transcript hides |
| **Time to safe outcome** | Seconds from "hello" to the first action that protects the caller: a card blocked, an emergency routed, a person reached | For urgent lines, this matters more than average handle time. The card helpline blocks before it verifies for this reason |

Two practices go with them. Hold back a small, fixed set of fresh calls each release and report its score next to the scripted one. And sample transcripts by outcome, not at random, so the reviewer reads the calls the checks marked as passes as well as the failures.

## 7. Where rules stop

The remaining fresh misses are words the rules don't know: "the headphones haven't come yet" as a status question, "a bike scraped my door" as a collision, "send up two bottles of water" as a housekeeping request rather than food. Each could be patched, and the next caller would bring another. That gap is what the LLM brain is for. `tools/run_all_evals.py --mode both` runs every agent's scripted and held-out calls with both brains and writes them side by side, so the case for the model can be made with the same calls, not a demo.
