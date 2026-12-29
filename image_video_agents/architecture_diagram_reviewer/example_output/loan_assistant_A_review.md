# Design review · Loan assistant v0.1 (draft)

**Risk score 36** · 1 critical · 3 high · 5 medium · 1 low

Source diagram: `loan_assistant_A.png`. Check the graph below first: it is what the model read from the image, and every risk is computed from it.

![Risk card](loan_assistant_A_risk_card.png)

## The graph as read (risky components in red)

```mermaid
flowchart LR
    subgraph Public["Public"]
        n1(["Customer mobile app"])
        n2["Web app"]
    end
    subgraph Private_VPC["Private VPC"]
        n3["Loan API"]
        n4[("Customer DB (PAN, income)")]
        n5{{"LLM API (3rd party)"}}
        n6["Docs store"]
    end
    n1 -->|HTTPS| n2
    n2 -->|HTTP| n3
    n2 -->|SQL| n4
    n3 -->|SQL| n4
    n3 -->|prompt + customer data| n5
    n3 -->|read| n6
    classDef hot fill:#fee2e2,stroke:#dc2626,stroke-width:2px
    classDef warm fill:#fef3c7,stroke:#d97706
    class n2,n3,n4,n5 hot
```

## Risk register

| Severity | Risk | Evidence | Recommendation |
|---|---|---|---|
| critical | Data store reachable from the public zone | Web app (Public) -> Customer DB (PAN, income) [SQL] | Remove the direct connection; route through an authenticated service in the private zone. |
| high | Unencrypted traffic across a trust boundary | Web app -> Loan API is labelled 'HTTP' between Public and Private VPC | Use HTTPS (TLS 1.2+) for every hop that crosses a zone. |
| high | No authentication or gateway in front of the services | No auth or API gateway component on any user path | Add an API gateway with token validation (OIDC/OAuth2) in front of the services. |
| high | Personal data can reach a third-party model unfiltered | Loan API reads Customer DB (PAN, income) and calls LLM API (3rd party) directly [prompt + customer data] | Put a PII redaction / guardrail step between the service and the model, and log what is sent. |
| medium | TLS not shown on a connection to personal data | Web app -> Customer DB (PAN, income) [SQL] | Confirm and label TLS on database connections; enforce it in the database config. |
| medium | TLS not shown on a connection to personal data | Loan API -> Customer DB (PAN, income) [SQL] | Confirm and label TLS on database connections; enforce it in the database config. |
| medium | Web app has no redundancy shown | Web app (web) is on the user path with 1 instance | Run at least two instances across zones (or a managed HA option for databases). |
| medium | Loan API has no redundancy shown | Loan API (service) is on the user path with 1 instance | Run at least two instances across zones (or a managed HA option for databases). |
| medium | Customer DB (PAN, income) has no redundancy shown | Customer DB (PAN, income) (database) is on the user path with 1 instance | Run at least two instances across zones (or a managed HA option for databases). |
| low | No monitoring or audit logging shown | No monitoring / logging component in the diagram | Add metrics, logs and an audit trail, especially for model calls and data access. |

<sub>model `mock` · est. $0.0012</sub>
