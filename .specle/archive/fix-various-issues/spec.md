# Fix various issues

## Purpose and scope

Address defects accepted during triage of the user-supplied feedback on the 0.9.0 release. Scope is limited to the accepted findings recorded in `review-findings.json`.

## Accepted: CSRF-rejected mutations renew the session

Unsafe browser requests resolve and renew their server-side session before checking the CSRF header. A request with a valid session and session-bound CSRF cookie but a missing or invalid header therefore receives 403 after extending the session idle expiry.

Require a valid CSRF header before renewing an unsafe request. Preserve 401 for an invalid session and 403 for an invalid header on a valid session. Safe requests do not require the CSRF header. The existing requirement for a valid session-bound CSRF cookie continues to apply to protected browser requests.

Reproduce the behaviour with browser mutation requests, and establish regression evidence that rejected requests do not renew the server-side idle expiry while valid requests and safe reads retain their intended behaviour.

## Accepted: managed account-data write errors

If a managed target account expires or is deleted after route resolution, a write can misidentify the failure as invalid caller identity or insufficient authorisation. Distinguish an invalid caller (401), insufficient authority (403), and an unavailable managed target (404) without weakening authorisation. Establish regression evidence for target loss both before reading the data and before the conditional write.

## Accepted: bound application-data resource use

Application-data request bodies have no application-level size cap. Enforce a configurable request-body size limit across the API, defaulting to 100,000 bytes. Do not impose a stored-document size limit. Establish regression evidence for the default and configured limits, and that rejected requests leave stored data unchanged. Reject oversized requests with HTTP 413 without processing them. If a valid Content-Length exceeds the configured limit, reject it before reading the body. For HTTP/1.1, close the connection when rejecting with unread request data. Continue counting received bytes regardless of the declared length. A separate patch-expansion limit was declined.

## Accepted: malformed PATCH error classification

Malformed JSON and empty PATCH bodies currently return `invalid_data`, while malformed patch representations should return `invalid_patch`. Return the latter for malformed PATCH input and retain `invalid_data` for malformed PUT input. Establish regression evidence without exposing submitted values.

## Accepted: browser session response schema

The browser session OpenAPI description omits `account_id`, `grants`, `notifications` and `access_expires_at` from the authenticated response. Describe both authenticated and unauthenticated response shapes and all fields returned, and verify the published schema against the observable response.

## Accepted: expired-session regression coverage

The existing expired-session data test omits the session-bound CSRF cookie and therefore receives 401 before checking expiry. Repair the test setup so that it exercises expiry.

## Boundaries

The user declined separate patch-expansion and nesting limits, model database-default changes, storage-error remapping, missing-key handling, empty-key restrictions, forwarded-cookie changes, additional pre-patch authorisation checks, and changes to the JSON comparison strategy. Do not implement those declined findings.

## Accepted review coverage

Verify malformed PATCH requests on managed-account and session-data routes, and verify that expired or revoked browser sessions with an invalid CSRF header are rejected as 401. Additional managed-account disappearance coverage was declined.
