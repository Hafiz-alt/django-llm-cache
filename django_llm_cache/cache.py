"""
Core caching implementation for django-llm-cache.

Provides deterministic prompt hashing, resilient cache lookups,
and fail-safe fallbacks for LLM responses.
"""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any, Callable, Optional

# Native Python logger
logger = logging.getLogger("django_llm_cache")


def _verify_django_environment() -> None:
    """
    Check if the host environment is running within an initialized Django application.
    Logs a warning if Django or its settings are unavailable without crashing.
    """
    try:
        from django.conf import settings

        if not settings.configured:
            logger.warning(
                "django-llm-cache: Django settings are not configured. "
                "Operating in safe fallback mode (lookups will return None)."
            )
    except ImportError:
        logger.warning(
            "django-llm-cache: Django is not installed in the active environment. "
            "Operating in safe fallback mode (lookups will return None)."
        )
    except Exception as exc:  # pragma: no cover
        logger.warning(
            "django-llm-cache: Unexpected error checking Django configuration (%s). "
            "Operating in safe fallback mode.",
            exc,
        )


# Run diagnostic check at import time
_verify_django_environment()


class LLMResponseCache:
    """
    High-performance, production-ready cache wrapper for LLM responses.

    Attributes:
        DEFAULT_TIMEOUT (int): Default cache lifetime in seconds (300s = 5 minutes).
        default_timeout (int): Configured instance timeout in seconds.
        cache_alias (str): Django cache backend alias (default: 'default').
        key_prefix (str): Namespace prefix prepended to all generated cache keys.
    """

    DEFAULT_TIMEOUT: int = 300

    def __init__(
        self,
        default_timeout: int = DEFAULT_TIMEOUT,
        cache_alias: str = "default",
        key_prefix: str = "django_llm_cache",
    ) -> None:
        """
        Initialize the LLM response cache manager.

        Args:
            default_timeout: Cache expiration time in seconds (defaults to 300).
            cache_alias: The Django cache alias defined in CACHES setting (e.g. 'default', 'redis').
            key_prefix: String prefix to namespace cache keys.
        """
        self.default_timeout: int = (
            default_timeout if default_timeout is not None else self.DEFAULT_TIMEOUT
        )
        self.cache_alias: str = cache_alias
        self.key_prefix: str = key_prefix

    def _get_cache(self) -> Optional[Any]:
        """
        Lazily import and return the configured Django cache backend.

        Safely handles environments where Django is missing, unconfigured,
        or when the cache backend encounters connection issues.

        Returns:
            Django cache backend instance if available, otherwise None.
        """
        try:
            from django.conf import settings

            if not settings.configured:
                logger.warning(
                    "django-llm-cache: Cannot access cache because Django settings are not configured."
                )
                return None

            from django.core.cache import cache, caches

            if self.cache_alias and self.cache_alias != "default":
                return caches[self.cache_alias]
            return cache

        except ImportError:
            logger.warning(
                "django-llm-cache: 'django.core.cache' cannot be imported. Is Django installed?"
            )
            return None
        except Exception as exc:
            logger.warning(
                "django-llm-cache: Failed to initialize Django cache backend '%s': %s",
                self.cache_alias,
                exc,
            )
            return None

    def generate_key(
        self,
        prompt: str,
        provider: str,
        model_name: str,
        **extra_params: Any,
    ) -> str:
        """
        Generate a deterministic SHA-256 unique string representation of the prompt query.

        Combines provider, model_name, and the cleaned (stripped) prompt string.
        Any additional deterministic parameters (e.g. temperature, system prompt)
        are canonically sorted and hashed.

        Args:
            prompt: Raw prompt text sent to the LLM.
            provider: Model vendor/provider (e.g., 'openai', 'groq', 'gemini').
            model_name: Identifier for the model (e.g., 'gpt-4o', 'llama-3.3-70b-versatile').
            **extra_params: Optional keyword arguments affecting generation determinism.

        Returns:
            A deterministic namespaced SHA-256 cache key string.
        """
        cleaned_prompt = prompt.strip() if isinstance(prompt, str) else str(prompt).strip()
        normalized_provider = (
            provider.strip().lower() if isinstance(provider, str) else str(provider).strip().lower()
        )
        normalized_model = (
            model_name.strip().lower()
            if isinstance(model_name, str)
            else str(model_name).strip().lower()
        )

        # Base deterministic payload
        payload = f"{normalized_provider}:{normalized_model}:{cleaned_prompt}"

        # If extra parameters are passed, serialize canonically to ensure deterministic hashing
        if extra_params:
            try:
                sorted_extras = json.dumps(extra_params, sort_keys=True, default=str)
                payload = f"{payload}:{sorted_extras}"
            except Exception:
                sorted_extras = str(sorted(extra_params.items()))
                payload = f"{payload}:{sorted_extras}"

        sha256_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        return f"{self.key_prefix}:{sha256_hash}"

    def get(
        self,
        prompt: str,
        provider: str,
        model_name: str,
        **kwargs: Any,
    ) -> Optional[Any]:
        """
        Retrieve a cached LLM response for the given prompt, provider, and model.

        If the cache backend is offline, misconfigured, or experiences a network
        partition, this method catches the exception, logs it, and returns None,
        guaranteeing uninterrupted execution of live API calls (fail-open).

        Args:
            prompt: Prompt query string.
            provider: LLM provider name.
            model_name: Model name.
            **kwargs: Extra parameters used during key generation.

        Returns:
            Cached response payload if a hit occurs; None on miss or error.
        """
        cache_backend = self._get_cache()
        if cache_backend is None:
            return None

        cache_key = self.generate_key(
            prompt=prompt,
            provider=provider,
            model_name=model_name,
            **kwargs,
        )

        try:
            cached_value = cache_backend.get(cache_key)
            if cached_value is not None:
                logger.debug("django-llm-cache HIT for key: %s", cache_key)
            else:
                logger.debug("django-llm-cache MISS for key: %s", cache_key)
            return cached_value
        except Exception as exc:
            logger.error(
                "django-llm-cache: Cache lookup failed for key '%s' due to backend error: %s. "
                "Failing open to allow live API call.",
                cache_key,
                exc,
                exc_info=True,
            )
            return None

    def set(
        self,
        prompt: str,
        provider: str,
        model_name: str,
        response: Any,
        timeout: Optional[int] = None,
        **kwargs: Any,
    ) -> bool:
        """
        Store an LLM response in the cache.

        If the cache backend is offline or encounters an error, this method
        catches the exception, logs it, and returns False so the caller's pipeline
        proceeds uninterrupted.

        Args:
            prompt: Prompt query string.
            provider: LLM provider name.
            model_name: Model name.
            response: Response object, string, or dictionary to store.
            timeout: Cache duration in seconds. If None, uses default_timeout.
            **kwargs: Extra parameters used during key generation.

        Returns:
            True if stored successfully; False on error or if cache is unavailable.
        """
        cache_backend = self._get_cache()
        if cache_backend is None:
            return False

        cache_key = self.generate_key(
            prompt=prompt,
            provider=provider,
            model_name=model_name,
            **kwargs,
        )

        effective_timeout = (
            self.default_timeout if timeout is None else timeout
        )

        try:
            cache_backend.set(cache_key, response, timeout=effective_timeout)
            logger.debug(
                "django-llm-cache STORED key: %s (TTL: %ss)",
                cache_key,
                effective_timeout,
            )
            return True
        except Exception as exc:
            logger.error(
                "django-llm-cache: Cache write failed for key '%s' due to backend error: %s. "
                "Continuing without caching.",
                cache_key,
                exc,
                exc_info=True,
            )
            return False

    def delete(
        self,
        prompt: str,
        provider: str,
        model_name: str,
        **kwargs: Any,
    ) -> bool:
        """
        Invalidate a specific prompt's cached response.

        Args:
            prompt: Prompt query string.
            provider: LLM provider name.
            model_name: Model name.
            **kwargs: Extra parameters used during key generation.

        Returns:
            True if deletion succeeded; False otherwise.
        """
        cache_backend = self._get_cache()
        if cache_backend is None:
            return False

        cache_key = self.generate_key(
            prompt=prompt,
            provider=provider,
            model_name=model_name,
            **kwargs,
        )

        try:
            cache_backend.delete(cache_key)
            logger.debug("django-llm-cache DELETED key: %s", cache_key)
            return True
        except Exception as exc:
            logger.error(
                "django-llm-cache: Cache deletion failed for key '%s': %s",
                cache_key,
                exc,
                exc_info=True,
            )
            return False

    def get_or_set(
        self,
        prompt: str,
        provider: str,
        model_name: str,
        default_callable: Callable[[], Any],
        timeout: Optional[int] = None,
        **kwargs: Any,
    ) -> Any:
        """
        Convenience wrapper that retrieves a cached response, or executes the
        provided callable to fetch a fresh response from the live LLM API, stores it,
        and returns the result.

        Args:
            prompt: Prompt query string.
            provider: LLM provider name.
            model_name: Model name.
            default_callable: Zero-argument callable returning the fresh LLM response.
            timeout: Cache duration in seconds.
            **kwargs: Extra parameters for key generation.

        Returns:
            Cached or newly computed LLM response.
        """
        cached_result = self.get(
            prompt=prompt,
            provider=provider,
            model_name=model_name,
            **kwargs,
        )
        if cached_result is not None:
            return cached_result

        # Execute live query
        fresh_response = default_callable()

        # Cache live response (fail-safe)
        if fresh_response is not None:
            self.set(
                prompt=prompt,
                provider=provider,
                model_name=model_name,
                response=fresh_response,
                timeout=timeout,
                **kwargs,
            )

        return fresh_response


# Global default instance
default_cache = LLMResponseCache()
