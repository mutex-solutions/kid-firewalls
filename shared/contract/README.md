# Synthetic policy contract

This directory is the cross-platform source of truth for the policy schema and deterministic decisions:

- `family-policy.json` — the sample policy used by the web, Android and iOS apps.
- `reference.py` — the reference validator/evaluator.
- `cases.json` — 960 deterministic examples covering five services, four content types, two signal states and 24 hours.

Mirror changes in both native fixture sets and rerun preflight. A paused hour takes priority over a service rule. A limit on short content needs the explicit test signal; the absence of a signal is not evidence that a limit was enforced. There is no monitoring or real traffic control.

See the [architecture](../../docs/architecture.md) for how the contract fits into runtime flows and the [HTTP API reference](../../docs/api.md) for the wire format.
