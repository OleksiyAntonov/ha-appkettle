<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Development workflow

Develop on a persistent `dev` branch and merge into the protected `main`
branch by pull request. CI and Docs validate the change; neither publishes
a release or deploys the site. Follow [Versioning and releases](versioning.md)
when the merged commit is ready to publish.

## Set up GitHub

1. Keep `main` as the default branch. Under **Settings → Rules → Rulesets**,
   create an active `protect_main` ruleset targeting only `refs/heads/main`.
   Require a PR with resolved conversations (no automatic Copilot review;
   request it manually when needed), CodeQL code scanning (high or higher
   security alerts, errors), restrict
   deletion, block force pushes, and leave the bypass list empty. Do not use
   classic branch protection. Protect `refs/tags/v*` with the `Enforce v*`
   ruleset (deletion, update and force-push blocked).
   For solo development, require zero approvals and no Code Owner review.
   Keep the persistent `dev` branch protected by a separate active
   `protect_dev` ruleset targeting only `refs/heads/dev` that restricts
   deletion, with no bypass actors; automatic head-branch deletion would
   otherwise remove `dev` after a `dev` → `main` merge.
   Dependabot version-update PRs target `dev`; promote them to `main` through
   the normal `dev` → `main` pull request after review and validation.
2. Require the GitHub Actions checks `ci / lint`,
   `ci / test (ubuntu-latest)`, `ci / build`, `ci / Build documentation`,
   `test (HA 2026.3.4)`, `test (HA 2026.10.4)`, `validate / hassfest` and
   `validate / hacs`. The `ci /` and `validate /` jobs come from the reusable
   workflows of [belaypin](https://github.com/OleksiyAntonov/belaypin),
   pinned to a release tag; GitHub names them `<caller job> / <job>`. The HA
   compatibility matrix and `test-library-main` are extra jobs of the CI
   caller. Enable **Require branches to be up to date before merging**.
   Select the exact names from a recent run. Do not require
   `test-library-main`; it is an early warning, not a check of the shipped
   library pin.
   Code scanning uses the CodeQL advanced setup in
   `.github/workflows/codeql.yml` (Python and GitHub Actions on pushes to
   `main`, pull requests and weekly). Keep **Settings → Code security →
   CodeQL analysis** on advanced setup; do not also enable default setup.
3. Under **Settings → General → Pull Requests**, enable **Automatically
   delete head branches** and allow merge commits. Temporary PR branches are
   deleted after merging; persistent branches such as `dev` must be protected
   from deletion by their own ruleset. Use **Create a merge commit** for `dev`
   PRs rather than squash or rebase.
4. On the repository home page, edit **About → Topics** and add
   `home-assistant` and `hacs`. HACS checks repository topics, not a file in
   a commit.
5. In **Settings → Pages**, set the source to **GitHub Actions**. Under
   **Settings → Environments → github-pages**, choose **Selected branches
   and tags**, add a rule of type **Tag** with the pattern `v*`, and remove
   the `main` branch rule. Keep the existing `v*` tag ruleset to protect
   published tags from updates and deletion.

## Work on dev

The commands below assume the GitHub remote is named `github`. Use `origin`
instead if that is the name of the GitHub remote in your clone. Create the
branch once from the public `main`:

```bash
git fetch github
git switch -c dev github/main
git push -u github dev
```

Commit and push changes to `dev`. Open a PR with base `main` and compare
`dev`, wait for the required checks, and use **Create a merge commit**.
Keep `dev` and fast-forward it after the merge:

```bash
git switch dev
git fetch github
git merge --ff-only github/main
git push github dev
```

## Manual discovery capture

The manual `scripts/capture_discovery.py` helper requires `--interface NAME`
on Linux or macOS. Select the kettle-facing interface for either `--host`
or `--broadcast`: replies are broadcasts in both modes. If the interface
cannot be selected or UDP port 15103 cannot be bound, the helper exits
without sending a probe.

## Verify requirements before release

Run `make check` and review the [traceability matrix](requirements/traceability.md).
`make check` checks matrix freshness; it does not certify that all behavior
has been verified. Review the referenced tests, design inspection and owner
observations against the full scope of each requirement. Record only
anonymized outcomes in the repository: no timestamps, device names,
addresses, network details or raw captures. Automated tests must not contact a
real kettle, and a replica or mock cannot replace outstanding live checks.

Before tagging, `uv run belaypin trace --require-verified`
must pass. It checks both the integration requirement tables and the manifest
shipped by the pinned library, without rewriting the matrix. Missing evidence
or partially implemented requirements block release. Change statuses only
after verification; do not relabel an unresolved requirement to let CI pass.
