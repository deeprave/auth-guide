# API standards

The existing baseline is HTTPS, bearer-authenticated FastAPI interfaces with Pydantic validation. Pagination, rate limits, retries and broader error conventions are not established. External infrastructure such as nginx or a load balancer may provide some of these in future; that is not a settled design.
