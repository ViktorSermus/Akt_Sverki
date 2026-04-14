# De-identification Policy (MVP)

## Scope
This policy is mandatory for all records before they are passed to the AI scoring layer.

Sensitive fields:
- company tax id (`ИНН`)
- company registration reason code (`КПП`)
- contract number
- full names (`ФИО`)
- addresses
- payment purpose (`назначение платежа`)

## Strategy
1. Keep original parsed records in local storage only.
2. Generate de-identified record copy with deterministic tokens.
3. Pass only tokenized fields and minimum matching features to AI.
4. Keep token map on local disk only, never include it in exports.

## Tokenization rules
- `ИНН` -> `INN_<n>`
- `КПП` -> `KPP_<n>`
- contract number -> `CONTRACT_<n>`
- `ФИО` -> `PERSON_<n>`
- address -> `ADDRESS_<n>`
- payment purpose -> `PAYMENT_PURPOSE_<n>`

## Data flow constraints
- Default mode is `Strict Local`: no outbound network for processing.
- Optional AI assist must target localhost endpoint only (for example, local Ollama).
- Audit log must include de-identification status for every compared pair.
