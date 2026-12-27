# Triage taxonomy

The category and priority lists must match `assets/sla_policy.json`; the script
rejects any label that is not in the policy.

## Categories

| Category | Use when | Owning team |
|---|---|---|
| payments_failure | Payments, payouts or checkout failing or erroring | payments-ops |
| refund_request | Refund missing, delayed, wrong amount | payments-ops |
| account_access | Login, 2FA, locked user, SSO | identity |
| kyc_compliance | KYC, onboarding documents, compliance holds | risk-compliance |
| fraud_report | Unauthorised activity, suspected account takeover, phishing | risk-compliance |
| integration_api | API errors, webhooks, SDKs, sandbox | developer-support |
| billing_invoice | Invoices, fees, GST, pricing disputes | billing |
| feature_request | Asks for something the product does not do | product |
| how_to | Questions about how to use an existing feature | tier1 |
| other | Nothing above fits (say why in the rationale) | tier1 |

If a ticket fits two categories, pick the one whose team can fix the root
cause. Fraud always wins over any other category.

## Priority matrix

Decide **impact** and **urgency**, then read the cell.

| Impact \ Urgency | Money moving wrongly or now blocked | Blocked today, workaround exists | Can wait days |
|---|---|---|---|
| Many end customers or all of production | P1 | P1 | P2 |
| One merchant's business process | P1 | P2 | P3 |
| One user or a question | P2 | P3 | P4 |

Raise one level for: suspected fraud, regulator or legal mention, explicit
chargeback threat. Lower one level for: non-production only.
Never lower a fraud report below P1 if money is still moving.

## Rationale

One line, in plain words, naming the impact and the urgency you saw. Do not
copy customer personal data (phone numbers, account numbers) into it.
