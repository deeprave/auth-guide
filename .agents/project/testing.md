# Testing

Use the CI checks as the baseline: pytest on Python 3.12–3.15, Ruff lint and formatting, ty, Bandit, and a package build. Run the configured pre-commit hooks, including Betterleaks, before merge. There is no coverage target currently. Tests must exercise observable behaviour. Run every pytest invocation in a foreground terminal and wait for completion, including invocations from hooks.
