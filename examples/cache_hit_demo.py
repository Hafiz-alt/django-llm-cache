"""Local, synthetic cache-hit demonstration (no external model requests).

Run from the repository root after installing the package:
    python -m examples.cache_hit_demo
"""
import platform
from collections import Counter

import django
from django.conf import settings

settings.configure(
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "llm-cache-demo",
        }
    }
)
from django.core.cache import cache as django_cache
from django_llm_cache import LLMResponseCache

# Fixed synthetic workload: 100 requests, 35 distinct prompts.
prompts = [f"Demo question {i % 35}" for i in range(100)]
calls = Counter()

def simulated_provider(prompt):
    """Stub an inference request without API credentials or a network call."""
    calls[prompt] += 1
    return f"Demo answer for {prompt}"

def main():
    response_cache = LLMResponseCache(default_timeout=300, key_prefix="local-demo")
    django_cache.clear()
    calls.clear()

    baseline = [simulated_provider(prompt) for prompt in prompts]
    baseline_calls = sum(calls.values())
    calls.clear()

    cached = [
        response_cache.get_or_set(
            prompt,
            provider="demo-provider",
            model_name="demo-model",
            default_callable=lambda p=prompt: simulated_provider(p),
        )
        for prompt in prompts
    ]

    cached_calls = sum(calls.values())
    hits = len(prompts) - cached_calls
    assert cached == baseline, "Cached responses differ from baseline"
    assert cached_calls == len(set(prompts)), "Unexpected number of provider calls"

    print(f"Python {platform.python_version()}, Django {django.get_version()}")
    print("Backend: Django LocMemCache; synthetic workload; no network calls")
    print(f"Requests: {len(prompts)}; distinct prompts: {len(set(prompts))}")
    print(f"Without caching: {baseline_calls} simulated provider calls")
    print(f"With caching: {cached_calls} simulated provider calls")
    print(f"Cache hits: {hits} ({hits / len(prompts):.0%})")
    print("Counts are workload-specific; no latency or cost guarantee.")

if __name__ == "__main__":
    main()
