"""
Unit and integration test suite for django-llm-cache.
"""

from __future__ import annotations

import hashlib
import logging
import unittest
from unittest.mock import MagicMock, patch

from django.conf import settings

# Configure minimal Django settings for testing in-memory cache
if not settings.configured:
    settings.configure(
        CACHES={
            "default": {
                "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
                "LOCATION": "django-llm-cache-test-default",
            },
            "custom_redis": {
                "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
                "LOCATION": "django-llm-cache-test-redis",
            },
        }
    )

from django.core.cache import cache as default_django_cache
from django_llm_cache.cache import LLMResponseCache


class TestLLMResponseCacheHashing(unittest.TestCase):
    """Verify deterministic SHA-256 prompt and key generation."""

    def setUp(self) -> None:
        self.cache = LLMResponseCache()

    def test_deterministic_key_generation(self) -> None:
        """Verify identical inputs generate the exact same cache key."""
        prompt_1 = "Explain quantum computing in simple terms."
        prompt_2 = "   Explain quantum computing in simple terms.  \n\t"

        key1 = self.cache.generate_key(prompt_1, provider="openai", model_name="gpt-4o")
        key2 = self.cache.generate_key(prompt_2, provider="OpenAI", model_name="GPT-4O ")

        self.assertEqual(key1, key2)
        self.assertTrue(key1.startswith("django_llm_cache:"))

        # Verify hash matches direct sha256 calculation
        expected_raw = "openai:gpt-4o:Explain quantum computing in simple terms."
        expected_hash = hashlib.sha256(expected_raw.encode("utf-8")).hexdigest()
        self.assertEqual(key1, f"django_llm_cache:{expected_hash}")

    def test_different_models_produce_different_keys(self) -> None:
        """Verify different models for the same prompt produce distinct keys."""
        prompt = "Hello world"
        key_gpt4 = self.cache.generate_key(prompt, "openai", "gpt-4o")
        key_gpt35 = self.cache.generate_key(prompt, "openai", "gpt-3.5-turbo")
        key_llama = self.cache.generate_key(prompt, "groq", "llama-3.3-70b-versatile")

        self.assertNotEqual(key_gpt4, key_gpt35)
        self.assertNotEqual(key_gpt4, key_llama)

    def test_extra_parameters_are_deterministic(self) -> None:
        """Verify kwargs are sorted deterministically regardless of insertion order."""
        prompt = "Summarize this article."
        key1 = self.cache.generate_key(
            prompt, "openai", "gpt-4o", temperature=0.7, max_tokens=100
        )
        key2 = self.cache.generate_key(
            prompt, "openai", "gpt-4o", max_tokens=100, temperature=0.7
        )
        self.assertEqual(key1, key2)


class TestLLMResponseCacheOperations(unittest.TestCase):
    """Verify get, set, delete, and get_or_set behavior against configured Django cache."""

    def setUp(self) -> None:
        self.cache = LLMResponseCache(default_timeout=60)
        default_django_cache.clear()

    def test_cache_miss_returns_none(self) -> None:
        """Cache miss should cleanly return None."""
        result = self.cache.get("Non-existent prompt", "groq", "llama-3.3-70b-versatile")
        self.assertIsNone(result)

    def test_cache_set_and_get_success(self) -> None:
        """Successfully store and retrieve string, dict, and complex payloads."""
        prompt = "Translate 'hello' to French"
        provider = "openai"
        model = "gpt-4o"
        response_payload = {
            "choices": [{"message": {"content": "Bonjour"}}],
            "usage": {"total_tokens": 12},
        }

        stored = self.cache.set(prompt, provider, model, response_payload)
        self.assertTrue(stored)

        retrieved = self.cache.get(prompt, provider, model)
        self.assertEqual(retrieved, response_payload)

    def test_cache_delete(self) -> None:
        """Verify deletion removes the cached key."""
        prompt = "Will it rain tomorrow?"
        provider = "gemini"
        model = "gemini-2.0-flash"

        self.cache.set(prompt, provider, model, "Probably yes")
        self.assertEqual(self.cache.get(prompt, provider, model), "Probably yes")

        deleted = self.cache.delete(prompt, provider, model)
        self.assertTrue(deleted)
        self.assertIsNone(self.cache.get(prompt, provider, model))

    def test_get_or_set_callable(self) -> None:
        """Verify get_or_set calls the fallback callable only once."""
        prompt = "Write a haiku about Python"
        provider = "anthropic"
        model = "claude-3-5-sonnet"

        call_count = 0

        def api_call():
            nonlocal call_count
            call_count += 1
            return "Code lines pure and neat,\nIndentation brings the flow,\nPython runs with grace."

        # First call: executes callable
        res1 = self.cache.get_or_set(prompt, provider, model, api_call)
        self.assertEqual(call_count, 1)
        self.assertIn("Code lines", res1)

        # Second call: served directly from cache without hitting callable
        res2 = self.cache.get_or_set(prompt, provider, model, api_call)
        self.assertEqual(call_count, 1)
        self.assertEqual(res1, res2)

    def test_custom_cache_alias(self) -> None:
        """Verify custom cache aliases route to the correct cache."""
        custom_cache = LLMResponseCache(cache_alias="custom_redis")
        prompt = "Test custom alias"
        custom_cache.set(prompt, "openai", "gpt-4o", "Cached in custom_redis")

        self.assertEqual(
            custom_cache.get(prompt, "openai", "gpt-4o"), "Cached in custom_redis"
        )


class TestResilienceAndFailOpen(unittest.TestCase):
    """Verify graceful degradation when cache is offline or throws exceptions."""

    def setUp(self) -> None:
        self.cache = LLMResponseCache()

    def test_cache_get_exception_fails_open(self) -> None:
        """When cache backend raises an unexpected error on .get(), return None and log."""
        mock_backend = MagicMock()
        mock_backend.get.side_effect = ConnectionError("Redis server went away")

        with patch.object(self.cache, "_get_cache", return_value=mock_backend):
            with self.assertLogs("django_llm_cache", level="ERROR") as cm:
                result = self.cache.get("Any prompt", "openai", "gpt-4o")
                self.assertIsNone(result)
                self.assertTrue(
                    any("Failing open" in record.getMessage() for record in cm.records)
                )

    def test_cache_set_exception_fails_open(self) -> None:
        """When cache backend raises an unexpected error on .set(), return False and log."""
        mock_backend = MagicMock()
        mock_backend.set.side_effect = TimeoutError("Cache write timed out")

        with patch.object(self.cache, "_get_cache", return_value=mock_backend):
            with self.assertLogs("django_llm_cache", level="ERROR") as cm:
                result = self.cache.set("Any prompt", "openai", "gpt-4o", "Response")
                self.assertFalse(result)
                self.assertTrue(
                    any(
                        "Continuing without caching" in record.getMessage()
                        for record in cm.records
                    )
                )

    def test_cache_delete_exception_handled(self) -> None:
        """When cache backend raises an error on .delete(), return False and log."""
        mock_backend = MagicMock()
        mock_backend.delete.side_effect = RuntimeError("Broken pipe")

        with patch.object(self.cache, "_get_cache", return_value=mock_backend):
            with self.assertLogs("django_llm_cache", level="ERROR") as cm:
                result = self.cache.delete("Any prompt", "openai", "gpt-4o")
                self.assertFalse(result)
                self.assertTrue(
                    any("Cache deletion failed" in record.getMessage() for record in cm.records)
                )

    def test_unconfigured_django_fails_safely(self) -> None:
        """When Django settings are unconfigured, get returns None, set returns False, and warning is logged."""
        cache_instance = LLMResponseCache()
        with patch.object(type(settings), "configured", False):
            with self.assertLogs("django_llm_cache", level="WARNING") as cm:
                res_get = cache_instance.get("Prompt", "openai", "gpt-4o")
                self.assertIsNone(res_get)
                res_set = cache_instance.set("Prompt", "openai", "gpt-4o", "Data")
                self.assertFalse(res_set)
                self.assertTrue(
                    any("Django settings are not configured" in r.getMessage() for r in cm.records)
                )


if __name__ == "__main__":
    unittest.main()
