# Requirements

1. The package version in `pyproject.toml` and its project entry in `uv.lock` SHALL be `0.8.0`; the built package metadata SHALL agree.
2. `CHANGELOG.md` SHALL contain a concise `v0.8.0` entry summarising material features, added API endpoints, fixes and other user-facing changes since `v0.7.1`, based on the actual release candidate. Existing changelog history SHALL be preserved.
3. The entry SHALL describe material API behaviour changes accurately, including the self-service current-password requirement. Security email SHALL be described as an asynchronous hand-off when SMTP is configured, without promising delivery. An upgrade procedure is not required for this reference implementation.
4. `README.md` SHALL distinguish public signup, login, verification and recovery endpoints from bearer-protected operations and describe the credentials used by session inspection, logout and refresh.
5. The release change SHALL follow the configured branch, review and PR workflow and project quality gates. After the change reaches `main`, release publication SHALL use the existing Publish workflow against the exact verified release commit; it SHALL not bypass its CI, version, tag or release checks.
6. Verification SHALL check version and lockfile consistency, distribution metadata, changelog and README accuracy against the code and history since `v0.7.1`.
