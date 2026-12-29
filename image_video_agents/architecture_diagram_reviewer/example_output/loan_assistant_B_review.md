# Design review · Loan assistant v0.2 (reviewed)

**Risk score 0** · 0 critical · 0 high · 0 medium · 0 low

Source diagram: `loan_assistant_B.png`. Check the graph below first: it is what the model read from the image, and every risk is computed from it.

![Risk card](loan_assistant_B_risk_card.png)

## The graph as read (risky components in red)

```mermaid
flowchart LR
    subgraph Public["Public"]
        n1(["Customer mobile app"])
        n2["API gateway + WAF x2"]
        n3["Auth (OIDC) x2"]
    end
    subgraph Private_VPC["Private VPC"]
        n4["Load balancer x2"]
        n5["Loan API x3"]
        n6[("Customer DB primary+replica x2")]
        n7["PII redaction x2"]
        n8{{"LLM API (3rd party)"}}
        n9["Monitoring + audit log"]
        n10["Docs store"]
    end
    n1 -->|HTTPS| n2
    n2 -->|token check| n3
    n2 -->|HTTPS| n4
    n4 -->|HTTPS| n5
    n5 -->|SQL/TLS| n6
    n5 -->|prompt| n7
    n7 -->|redacted prompt| n8
    n5 -->|read| n10
    n5 -->|logs| n9
    classDef hot fill:#fee2e2,stroke:#dc2626,stroke-width:2px
    classDef warm fill:#fef3c7,stroke:#d97706
```

## Risk register

No risks found by these rules. That is not a security sign-off: threat modelling, data residency and cost still need a human review.

<sub>model `mock` · est. $0.0012</sub>
