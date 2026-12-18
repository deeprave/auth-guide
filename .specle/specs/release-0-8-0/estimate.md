# Estimate

## T-shirt size: S

Approximately 2–3 modified release files and 4–5 tasks. The version bump and changelog are bounded, but their accuracy depends on reviewing the complete `v0.7.1..HEAD` history and current behaviour.

## Risks

The self-service password request changed; the changelog should describe its current behaviour accurately. No upgrade procedure is required for this reference implementation. The Publish workflow requires a successful test workflow for the exact merged `main` commit and creates the release only after PyPI publication.

## Confidence

High: release mechanics exist and the version and documentation changes are bounded.

## Recommendation

Proceed to test-first tasks, changelog and package verification. Review the README against current reference-implementation behaviour.

## Similar past work

The previous release is `v0.7.1`; inspect its tag and the existing Publish workflow.
