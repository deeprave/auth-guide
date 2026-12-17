# GitHub Actions dependencies

Workflow action dependencies are recorded in `workflows/actions.lock`. After changing an action reference or adding a workflow, install the GitHub CLI extension with `gh extension install github/gh-actions-lock` if needed, then run `gh actions-lock` from the repository root. Review both the workflow and lockfile changes. Use `gh actions-lock --verify` to check the lockfile against GitHub, or `gh actions-lock --verify-local` for an offline coverage check. Dependabot updates the lockfile when it updates onboarded actions.
