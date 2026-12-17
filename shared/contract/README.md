# Synthetic policy contract

`family-policy.json` is the sample policy. `reference.py` validates and evaluates it. `cases.json` contains 960 deterministic examples covering five services, four content types, two signal states and 24 hours. Mirror changes in both native fixture sets and rerun preflight. A paused hour takes priority over a service rule. A limit on short content needs the explicit test signal; the absence of a signal is not evidence that a limit was enforced. There is no monitoring or real traffic control. See `docs/api.md` for the wire format.
