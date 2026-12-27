`vegachart_v1.catalog.json` is copied unchanged from the A2UI project
(https://github.com/google/A2UI, `catalogs/vegachart/v1/catalog.json`),
Copyright Google LLC, licensed under the Apache License 2.0.

`insights_v1.catalog.json` is this repo's own custom catalog. It shows how a team
adds design-system components (KPI tile, data table, status badge) to A2UI
without forking the protocol.

`lending_v1.catalog.json` is also this repo's own. It declares agent-side
functions (no components). Renderers that can't run them route them to the
agent with A2UI 1.0 `callAgentFunction`.
