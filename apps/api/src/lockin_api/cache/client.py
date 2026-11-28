from typing import cast

from valkey import Valkey
from valkey.backoff import NoBackoff
from valkey.exceptions import ValkeyError
from valkey.retry import Retry

from lockin_api.core.config import Settings
from lockin_api.core.exceptions import DependencyUnavailable


class CacheClient:
    def __init__(self, client: Valkey, namespace: str) -> None:
        self._client = client
        self.namespace = namespace

    def key(self, suffix: str) -> str:
        if (
            not suffix
            or any(character.isspace() for character in suffix)
            or "\x00" in suffix
        ):
            raise ValueError(
                "Cache key suffix must be nonempty and contain no whitespace"
            )
        return f"{self.namespace}:{suffix}"

    def ping(self) -> bool:
        try:
            return bool(self._client.ping())
        except ValkeyError:
            raise DependencyUnavailable("Cache unavailable") from None

    def set(self, suffix: str, value: str, *, ttl_seconds: int) -> None:
        if ttl_seconds <= 0:
            raise ValueError("Cache TTL must be positive")
        try:
            self._client.set(self.key(suffix), value, ex=ttl_seconds)
        except ValkeyError:
            raise DependencyUnavailable("Cache unavailable") from None

    def get(self, suffix: str) -> str | None:
        try:
            return cast(str | None, self._client.get(self.key(suffix)))
        except ValkeyError:
            raise DependencyUnavailable("Cache unavailable") from None

    def delete(self, suffix: str) -> None:
        try:
            self._client.delete(self.key(suffix))
        except ValkeyError:
            raise DependencyUnavailable("Cache unavailable") from None

    def close(self) -> None:
        try:
            try:
                self._client.close()
            finally:
                self._client.connection_pool.disconnect()
        except ValkeyError:
            raise DependencyUnavailable("Cache cleanup failed") from None


def create_cache_client(settings: Settings) -> CacheClient:
    client = Valkey.from_url(
        settings.redis_url.get_secret_value(),
        decode_responses=True,
        socket_connect_timeout=settings.cache_connect_timeout,
        socket_timeout=settings.cache_operation_timeout,
        max_connections=settings.cache_max_connections,
        retry=Retry(NoBackoff(), 0),
        retry_on_timeout=False,
    )
    return CacheClient(client, settings.cache_key_namespace)
