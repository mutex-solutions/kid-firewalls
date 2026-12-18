## Summary

<!-- What does this change do? -->

## Why

<!-- The problem, decision or request behind it. Link issues, e.g. Closes #123. -->

## Type of change

- [ ] Bug fix
- [ ] New feature
- [ ] Refactor / cleanup
- [ ] Documentation
- [ ] Build / CI / deployment

## Architecture impact

- [ ] Architecture docs updated (`docs/architecture.md`) and reason:
- [ ] No architecture impact. Reason:

## Breaking changes

<!-- Config, API, Docker image, data or client changes users/operators must act on. "None" if none. -->

## Test plan

<!-- How this was verified: commands run, manual steps, environments. -->

- [ ] `python3 -B scripts/ci.py check` passes
- [ ] `python3 -B scripts/ci.py test` passes
- [ ] `python3 -B scripts/ci.py smoke` passes (when server/flow behavior changed)
- [ ] Docker changes: `docker compose config`, build and Compose smoke test pass
- [ ] Native changes: Android static/build and/or iOS Simulator checks ran with prepared toolchains
- [ ] Docs updated; release notes added under `docs/releases/` when preparing a release
- [ ] No secrets, signing material, private state or environment-specific values committed

## Notes for reviewers

<!-- Anything reviewers should focus on, test manually, or be aware of. -->
