# Delivery

Use a GitHub shared upstream with a branch and pull request. The remote is `origin` and target is `main`.

Branch format: `<type>/<issue-unless-declined>-<slug>`, with type `feature`, `bugfix`, `refactor`, `chore`, `release` or `docs`. Omit the issue component when issue tracking is declined.

Commit title: `<issue-unless-declined>: <type> <short description>`; omit the issue and its colon when tracking is declined. The message must contain a concise description of the changes. Do not bypass checks or signing.

PR title: `<issue-unless-declined> <short description>`. The description has Summary, Changes, Impact and, when applicable, Notes sections. Notes are for reviewers. Avoid bragging, test details including pass reports, internal references and references unrelated to the current change.

Pass configured pre-commit gates, including Betterleaks, and CI checks before merge. Use a standard merge commit; do not rebase or squash. On the first `complete`, request PR auto-merge.

Agents may create or update Linear issues and GitHub branches and PRs as part of an explicitly requested workflow. Reply to applicable PR review comments with final triage dispositions, then check thread status. Sourcery may resolve its own threads after a reply; ask the user before manually resolving any remaining threads.

Commit durable `.specle/` records with the work they describe; retain `.specle/.gitignore` exclusions for local state. Other external write authority is not established.
