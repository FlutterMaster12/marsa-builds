# Marsa — Mandatory development and build policy

Applies to all agents, contributors, development tasks, fixes, builds, tests, and release preparations in this repository. Preserve existing project instructions and do not weaken this policy without the owner's explicit approval.

## Cost and build routing
- Prefer local builds and focused local tests. Do not incur paid usage, purchase services, or raise spending limits without the owner's explicit approval.
- Build the redistributable open-source components (PHP, MariaDB, Valkey and eligible dependencies) in the public `marsa-builds` repository on standard GitHub-hosted runners, only where the licenses and GitHub terms permit. Never use public workflows to expose or build proprietary Marsa source, private license-server source, secrets, or signing keys.
- Build and test the Linux application locally on Ubuntu; build and test Windows on the owner's Windows machine or isolated Windows VM. A self-hosted runner, if configured, must be dedicated to trusted private jobs and must not execute untrusted pull-request code or be attached to a public repository.
- Reserve the private repository's included GitHub Actions compute allowance for macOS builds/tests when local macOS is unavailable. Before any hosted private build, confirm remaining included allowance, estimated consumption, and that overage charges are blocked. If these cannot be confirmed or the allocation is insufficient, pause and ask the owner; never spend without approval.
- Trigger hosted builds manually when needed; avoid automatic builds on ordinary edits, redundant rebuilds, and full matrices for unrelated changes. Use reviewed source locks, verified caches, reproducible inputs, and unchanged verified artifacts when appropriate. Keep artifact/cache storage within free allowances. Do not silently change existing workflow triggers or required release gates; propose such changes for review.
- Keep a clear distinction between unit-test success, cross-compilation, native build success, installed-app smoke tests, and release readiness. Report unavailable coverage explicitly.

## Where each build runs (owner decision, 2026-12-18)
This table is binding. Do not move a build elsewhere without the owner's explicit approval.

| What | Where | Cost |
|---|---|---|
| PHP for Linux (amd64, arm64) | public `marsa-builds`, standard runners | free |
| PHP for macOS (Apple silicon and Intel) | public `marsa-builds` (`macos-latest`, `macos-15-intel`) | free |
| MariaDB and Valkey for macOS | public `marsa-builds` | free |
| PHP for Windows; MariaDB and Valkey for Linux/Windows; Node; Composer | not built: fetched from upstream with `marsa-dist fetch` and verified against upstream checksums | free |
| Windows app, installer and their tests | the owner's Windows VM | free |
| Linux app (DEB) and its tests | the owner's Linux machine | free |
| macOS app (`Marsa.app`, DMG) | private `marsa` release workflow, only for a release tag | paid (macOS minutes x10); keep to one run per release |

- The owner's macOS VM runs on a non-Apple PC (ASUS). Never use it to build, sign, notarize or approve anything that ships to customers: Apple's licence allows macOS only on Apple hardware, it is Intel-only and cannot test Apple silicon. Quick UI checks only.
- Public workflows are started by hand (`workflow_dispatch`) and never by push, pull request or schedule. Private workflows run only on a `v*` tag or by hand.
- Release builds only build; tests are run separately, by hand, when needed (owner's rule).
- Never use larger runners (paid even on public repositories). Never raise the Actions budget.
- When adding a new PHP version, build only that version; never rebuild the existing ones.
- Every candidate carries the SHA-256 recorded when it was verified or built; `marsa-dist add` refuses anything else. Do not hand-edit hashes into a candidates file.

## Security and dependencies
- Never bypass checksum, signature, publisher verification, TUF, external-library/dependency inspection, license checks, or integrity gates to get a build to pass.
- Preserve the exact identity of reviewed and verified artifacts through signing, packaging, distribution, and installation. Reject mismatches and record quarantine reasons.
- Bundled services (including MariaDB) must work on supported clean systems without requiring users to install Homebrew or development toolchains. Check native runtime dependencies and redistribution licenses as part of packaging.
- Keep proprietary source, tokens, credentials, signing keys, customer data, and internal reports out of public repositories, logs, artifacts, and workflows.

## Owner-only actions (never done by an agent)
- Typing passwords, passphrases, one-time codes or production secrets (the owner types them).
- Signing: `marsa-dist targets-sign`, `targets-publish` and `timestamp` with the offline keys are run by the owner. Agents prepare the ceremony and commit only `metadata/` afterwards.
- Reading, quoting, copying or moving key material, `~/marsa-release/keys/`, `webhook-secret`, or any file that holds passwords (for example `marsa-production-passwords.txt`). Do not open them even to check them.
- Replacing signing keys unless strictly necessary and approved. Do not use a YubiKey.
- Deploying the licence server or changing production servers.

## Development method
- Establish and document the root cause before fixing a bug. Prefer narrowly scoped fixes; do not rewrite healthy components or broaden the task unnecessarily.
- Work on separate branches or worktrees. Preserve existing changes and customer data; do not reset, delete, or migrate data destructively without approval.
- Maintain compatibility with supported Linux, Windows, and macOS versions. Consider update/rollback paths and existing user configurations.
- Run relevant local tests first. Add regression tests for fixed bugs where practical; if not, report the reason and the required manual test.
- Minimize unnecessary token and compute use: inspect relevant code, reuse verified findings, and avoid repeated broad audits or repeated identical builds. Do not skip required verification for cost or speed.

## Release gates
- Do not equate compilation with a working application. Before a commercial release, verify installers on clean supported OS environments, including install/start/stop, dependency loading, service readiness, update/rollback, uninstall, and safe database recovery as applicable. Native GUI smoke tests are required when relevant.
- Tests that need a real OS or service must not be reported as passed based solely on cross-compilation or static analysis. Document blockers and keep the affected release gate open.
- No merge, signing, production deployment, public release, or publication of customer binaries without the owner’s explicit approval. Keep the owner informed when a required gate cannot be completed within the available free resources.

## Before every publish
List for the owner, before anything is published, every change customers will notice: required reinstalls, changed connection details or ports, new prompts, removed or changed behaviour, data migrations. Then wait for approval.

## Working with the owner
- Reply in Arabic. Avoid mixing Arabic and English in one sentence; put commands, paths and names in code formatting on their own.
- Do the work yourself (run the commands, operate the computer or browser) instead of handing over steps. Decide technical choices yourself and explain briefly; ask only for decisions that are truly the owner's (money, publishing, customer impact).
- Use standard git branches and standard commands; do not hand the owner helper scripts.
- While waiting for long jobs, never use `sleep`; check status with `gh` or the API, report links, status, what is done and what is left, and use the wait for other approved work. Do not repeat a failed command without finding the cause.
- Take screenshots only when the task needs to see something.
- Keep answers short.

## End-of-task report
Briefly state what changed and why; which tests/builds ran and passed or failed; what was not verified; any user-visible change, security risk, resource cost, or unresolved release blocker. Identify the branch and commit(s). Distinguish observed facts from assumptions.
