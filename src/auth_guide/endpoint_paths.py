"""Shared endpoint namespace and version composition."""

from dataclasses import dataclass

DEFAULT_API_PREFIX = "/api"
DEFAULT_BROWSER_PREFIX = "/rest"
DEFAULT_API_VERSION = "v1"
LEGACY_GUIDE_AUTHENTICATION = "/v1/authenticate"


@dataclass(frozen=True, slots=True)
class EndpointPaths:
    """Compose provider and browser namespaces from supplied routing inputs."""

    api_prefix: str = DEFAULT_API_PREFIX
    browser_prefix: str = DEFAULT_BROWSER_PREFIX
    version: str = DEFAULT_API_VERSION

    @property
    def api(self) -> str:
        return f"{self.api_prefix.rstrip('/')}/{self.version.strip('/')}"

    @property
    def browser(self) -> str:
        return f"{self.browser_prefix.rstrip('/')}/{self.version.strip('/')}"
