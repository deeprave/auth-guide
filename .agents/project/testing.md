# Testing

Run pytest locally using the installed project Python environment (currently Python 3.13). CI verifies the supported Python 3.12–3.15 version matrix. Run Ruff lint and formatting, ty, Bandit, and a package build locally. Run the configured pre-commit hooks, including Betterleaks, before merge. There is no coverage target currently. Tests must exercise observable behaviour. Run every pytest invocation in a foreground terminal and wait for completion, including invocations from hooks.
