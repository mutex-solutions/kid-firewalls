# Contributing to Kid Firewalls

Thanks for your interest in improving Kid Firewalls. This guide covers local checks, branch/commit conventions, pull requests and the release flow.

By participating you agree to keep the project a safe, synthetic-only lab: never commit private data, captured traffic, real account details, state databases, credentials or signing material.

## Local checks

Use Python 3.11 or newer and Docker with Compose v2:

```sh
python3 -B scripts/ci.py check
python3 -B scripts/ci.py test
python3 -B scripts/ci.py smoke
docker compose config
docker compose up -d --build
curl -fsS http://127.0.0.1:18745/api/state
docker compose down -v
```

Native client changes need a prepared toolchain: Gradle/JDK/Android SDK for `python3 -B scripts/ci.py android`, and Xcode with a Simulator runtime for `python3 -B scripts/ci.py ios`. See [Building and testing](TESTING.md) for details.

## Branch and commit rules

1. Branch from `main` using a descriptive prefix such as `feat/`, `fix/`, `docs/`, `chore/` or `ci/`. Example: `feat/docker-release-ci`.
2. Keep commits focused and write **Conventional Commit** subjects:
   - `feat: ...` / `feat(scope): ...`
   - `fix: ...` / `fix(scope): ...`
   - `docs: ...`
   - `ci: ...`
   - `chore(release): ...`
   - `refactor: ...`
3. Do not mix unrelated documentation, formatting or generated changes into a feature commit.
4. Never commit secrets, `.env` files, signing profiles/keys, local SQLite databases or private state. Use placeholders or protected environment settings instead.

## Pull requests

Open a pull request against `main` and fill in [.github/pull_request_template.md](.github/pull_request_template.md). A pull request should include:

- the problem and the chosen approach;
- the exact checks run and their results;
- documentation updates for user-visible behavior;
- release notes in `docs/releases/vX.Y.Z.md` when the pull request prepares a release;
- confirmation that no secrets or environment-specific values were committed.

CI must be green before merge. `check`, `test`, `smoke`, Android static/build and iOS Simulator checks run on pull requests; `docker.yml` builds both images and runs the Compose smoke test. The `docker` workflow builds without pushing on pull requests.

Security checks: `security-scan.yml` runs Trivy filesystem and image scans, and the `security-gate` job must pass. Dependabot version updates are configured in `.github/dependabot.yml`; Dependabot alerts are enabled through the repo's vulnerability-alert setting. Do not disable or bypass the security gate without maintainer approval.

## Release rules

Releases follow the same shape as the sibling ProxCloud repository:

1. Version metadata lives in `config/defaults.json`; keep Android/iOS versions and build numbers consistent (`python3 -B scripts/ci.py check`).
2. Release tags are `vX.Y.Z` (and optional `vX.Y.Z-rc.N` for release candidates).
3. Pushing a `v*` tag makes `docker.yml` build and push two images to GitHub Container Registry:
   - `ghcr.io/mutex-solutions/kid-firewalls-backend`
   - `ghcr.io/mutex-solutions/kid-firewalls-web`
   It then creates a **notes-only** GitHub Release. Do not attach Android or iOS binary artifacts to GitHub Releases.
4. Android and iOS builds are distributed separately through the manual `mobile-release.yml` workflow: Android to Firebase App Distribution and iOS to TestFlight.
5. Release images are multi-architecture (`linux/amd64`, `linux/arm64`); the Compose stack builds locally when no image is pulled and accepts `KIDFW_IMAGE_TAG` to select a published tag.

## Security and reporting

Please report security-sensitive issues privately to the maintainers rather than opening a public issue with exploit details or secrets. The lab is a simulator, not a parental-control or network-enforcement product; see the non-goals in [docs/architecture.md](docs/architecture.md).

## License

By contributing, you agree that your contributions are licensed under the [Apache License, Version 2.0](LICENSE).
