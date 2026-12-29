# Architecture diagram reviewer scenario eval

**dev: 7/8 (88%)**  
**held-out: 6/8 (75%)**  

Pass means exactly the expected risks are raised for the changed design, nothing missed and nothing extra. The held-out set was written and committed with the dev set before any tuning and is never used to tune.

## dev

| Case | Scenario | Risks | Problems | |
|---|---|---|---|---|
| D01 | the reviewed design, unchanged | no risks | - | ✅ |
| D02 | app calls the loan API around the gateway | no risks | missed AUTH_BYPASS | ❌ |
| D03 | a second service reads customer data and calls the LLM directly | PII_TO_LLM_NO_GUARDRAIL | - | ✅ |
| D04 | gateway to load balancer over plain http | UNENCRYPTED_HOP | - | ✅ |
| D05 | customer DB connection labelled JDBC only | DB_TLS_NOT_SHOWN | - | ✅ |
| D06 | monitoring removed | NO_MONITORING | - | ✅ |
| D07 | one load balancer | SINGLE_POINT_OF_FAILURE | - | ✅ |
| D08 | gateway writes to a bucket in the public zone | PUBLIC_TO_DATASTORE | - | ✅ |

## held-out

| Case | Scenario | Risks | Problems | |
|---|---|---|---|---|
| H01 | 'HTTP/2 over TLS' across zones | no risks | - | ✅ |
| H02 | customer data reaches the LLM through a queue and a worker | no risks | missed PII_TO_LLM_NO_GUARDRAIL | ❌ |
| H03 | session cache in the public zone | PUBLIC_TO_DATASTORE | - | ✅ |
| H04 | guardrail present, but also a direct call to the LLM | PII_TO_LLM_NO_GUARDRAIL | - | ✅ |
| H05 | customer DB with one instance | SINGLE_POINT_OF_FAILURE | - | ✅ |
| H06 | customer DB connection labelled mTLS | no risks | - | ✅ |
| H07 | zone written in lower case | no risks | - | ✅ |
| H08 | partner API calls the loan API around the gateway | no risks | missed AUTH_BYPASS | ❌ |
