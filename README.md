# django-llm-cache ⚡

[![PyPI version](https://img.shields.io/badge/pypi-v0.1.0-blue.svg)](https://pypi.org/project/django-llm-cache/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Code style: black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/psf/black)

A modular caching layer for LLM prompts and completions in Django applications.

Reduce repeated LLM provider requests in Django by reusing responses keyed by prompt, model, provider, and supplied generation parameters. Works with application-supplied callables; it does not call providers itself.

---

## 💡 The Problem: The Duplicate Token Burn

Modern AI-enabled web apps, SaaS platforms, and enterprise dashboards suffer from a hidden margin killer: **repetitive LLM prompts**.

* Users repeatedly ask the same questions in chatbots and customer support portals.
* Dashboard widgets and analytics summary cards refresh on every page reload.
* Automated workflow triggers re-process identical document fragments.
* Rate limits on fast inference engines (like Groq) are hit unnecessarily by repeated queries.

### Reproducible local demonstration

The included [cache-hit demo](examples/cache_hit_demo.py) uses Django's in-memory backend and a stub provider, with 100 fixed synthetic requests and 35 distinct prompts. It compares responses and counts provider invocations. No API key, Redis server, or paid network requests are required.

```bash
python -m pip install -e .
python -m examples.cache_hit_demo
```

A local run with Python 3.12.16 and Django 5.2.20 produced 100 simulated provider calls without caching and 35 with caching, for 65 cache hits. This only demonstrates the chosen synthetic workload; cache hit rate, response time, cost savings and rate-limit effects depend on real request patterns, model prices, backends and TTL. No production latency, uptime or savings guarantee is implied.

---

## 🏗️ Architecture & Request Lifecycle

```mermaid
sequenceDiagram
    autonumber
    actor Client as User / Frontend
    participant View as Django View / DRF
    participant Cache as django-llm-cache (LLMResponseCache)
    participant Redis as Django Cache Backend (Redis / Memcached)
    participant LLM as LLM Provider (Groq / OpenAI / Gemini)

    Client->>View: POST /api/chat/ {prompt: "Summarize Q3 report"}
    View->>Cache: cache.get(prompt, provider="groq", model_name="llama-3.3-70b-versatile")
    Cache->>Cache: Generate SHA-256 Key(provider + model + cleaned prompt)
    Cache->>Redis: GET key

    alt Cache Hit
        Redis-->>Cache: Return cached response payload
        Cache-->>View: Cached response
        View-->>Client: 200 OK (cached response; no provider request)
    else Cache Miss / First Query
        Redis-->>Cache: None
        Cache-->>View: None
        View->>LLM: Live API call (Inference)
        LLM-->>View: Return LLM response
        View->>Cache: cache.set(prompt, provider, model, response, timeout=300)
        Cache->>Redis: SET key response (TTL 300s)
        View-->>Client: 200 OK (provider response)
    else Cache Backend Offline / Network Error
        Redis--xCache: ConnectionError / Timeout
        Note over Cache: Caught exception, logged warning.<br/>Fails open without crashing!
        Cache-->>View: None
        View->>LLM: Fallback directly to live API
        LLM-->>View: Return response
        View-->>Client: Return provider response, if successful
    end
```

---

## ✨ Key Features

* **Deterministic SHA-256 Hashing**: Strips prompt whitespace and creates canonical keys combining `provider`, `model_name`, prompt content, and optional deterministic hyperparameters (`temperature`, `system_prompt`).
* **Resilient Fail-Open Design**: If your Redis server crashes, your database runs out of connections, or network lag occurs, `django-llm-cache` catches the error, logs it via Python's standard `logging`, and cleanly returns `None`. The calling application still needs to handle provider failures, timeouts and rate limits.
* **Lazy Django Imports**: Safe to import in CLI scripts, background workers, or standalone scripts without throwing `AppRegistryNotReady` or `ImproperlyConfigured`. Emits clean, non-fatal warnings when settings are unconfigured.
* **Pluggable Cache Backends**: Works with any Django cache backend (`django-redis`, Memcached, Local Memory, FileSystem, or Database cache). You can specify dedicated cache partitions using the `cache_alias` parameter.
* **Flexible Expiration**: Configurable default TTL (default: 300 seconds) with per-call overrides.

---

## 📦 Installation

```bash
pip install django-llm-cache
```

Ensure Django (>=3.2) is configured in your project settings. For the built-in Redis backend shown below, use Django 4.0+ and install `redis`; alternatively choose `LocMemCache` for local development.

```python
# settings.py
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": "redis://127.0.0.1:6379/1",
    }
}
```

---

## 🚀 Quickstart & Code Examples

### 1. Integration with Groq Python SDK

```python
from groq import Groq
from django_llm_cache import LLMResponseCache

# Initialize cache manager (defaults to 300s expiration)
llm_cache = LLMResponseCache(default_timeout=300)
client = Groq()

def ask_groq(prompt: str) -> str:
    provider = "groq"
    model = "llama-3.3-70b-versatile"

    # 1. Check local cache
    cached_content = llm_cache.get(prompt, provider=provider, model_name=model)
    if cached_content is not None:
        return cached_content

    # 2. Cache miss: Execute live API call
    chat_completion = client.chat.completions.create(
        messages=[{"role": "user", "content": prompt}],
        model=model,
    )
    result_text = chat_completion.choices[0].message.content

    # 3. Store result in cache for future calls
    llm_cache.set(prompt, provider=provider, model_name=model, response=result_text)
    return result_text
```

---

### 2. Integration with OpenAI Python SDK

```python
from openai import OpenAI
from django_llm_cache import LLMResponseCache

llm_cache = LLMResponseCache(default_timeout=600)  # 10 minutes TTL
client = OpenAI()

def ask_openai(prompt: str) -> str:
    provider = "openai"
    model = "gpt-4o"

    # One-line lookup or fetch pattern
    def fetch_from_api():
        response = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.choices[0].message.content

    # Automatically checks cache; calls fetch_from_api() only on cache miss!
    return llm_cache.get_or_set(
        prompt=prompt,
        provider=provider,
        model_name=model,
        default_callable=fetch_from_api,
    )
```

---

### 3. Integration with Google Gemini SDK

```python
from google import genai
from django_llm_cache import LLMResponseCache

llm_cache = LLMResponseCache(default_timeout=900)
client = genai.Client()

def ask_gemini(prompt: str) -> str:
    provider = "gemini"
    model = "gemini-2.5-flash"

    cached_text = llm_cache.get(prompt, provider, model)
    if cached_text is not None:
        return cached_text

    response = client.models.generate_content(
        model=model,
        contents=prompt,
    )
    llm_cache.set(prompt, provider, model, response.text)
    return response.text
```

---

### 4. Integration in a Django REST Framework (DRF) View

```python
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django_llm_cache import LLMResponseCache
from groq import Groq

cache = LLMResponseCache(default_timeout=600, key_prefix="customer_chat")
groq_client = Groq()

class AssistantView(APIView):
    def post(self, request):
        user_prompt = request.data.get("prompt", "").strip()
        if not user_prompt:
            return Response({"error": "Prompt is required"}, status=status.HTTP_400_BAD_REQUEST)

        provider = "groq"
        model = "llama-3.3-70b-versatile"

        # Check cache
        cached_response = cache.get(user_prompt, provider, model)
        if cached_response is not None:
            return Response({"answer": cached_response, "source": "cache"})

        # Call live LLM
        completion = groq_client.chat.completions.create(
            messages=[{"role": "user", "content": user_prompt}],
            model=model,
        )
        answer = completion.choices[0].message.content

        # Cache response
        cache.set(user_prompt, provider, model, answer)

        return Response({"answer": answer, "source": "live_api"})
```

---

## ⚙️ Advanced Configuration

### Dedicated Redis Cache Alias

If you want to isolate your LLM cache to a specific Redis database or Redis cluster without polluting your session or template cache:

```python
# settings.py
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    },
    "llm_redis": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": "redis://127.0.0.1:6379/2",
        "TIMEOUT": None,  # Handled per key by django-llm-cache
    },
}
```

Then pass the alias to `LLMResponseCache`:

```python
cache = LLMResponseCache(
    default_timeout=1800,          # 30 minutes
    cache_alias="llm_redis",       # Routes to 'llm_redis' cache in settings.py
    key_prefix="prod_v1",          # Custom key namespace
)
```

### Deterministic Hyperparameter Sensitivity

If responses vary based on sampling parameters like `temperature` or `system_prompt`, pass them as keyword arguments into `.get()`, `.set()`, or `.generate_key()`:

```python
# Keys generated will differ if temperature or system_prompt change
cached = cache.get(
    prompt="Explain photosynthesis",
    provider="openai",
    model_name="gpt-4o",
    temperature=0.2,
    system_prompt="Explain for a 5-year old",
)
```

### Cache scope and limitations

Only cache responses that are safe to reuse for the same key. Include every response-affecting parameter (system prompt, relevant context, generation settings and any tenant/user scope) consistently in both lookups and writes. Avoid caching sensitive or user-specific responses in a shared namespace unless you separately enforce authorization, retention and access controls. `get_or_set` is a convenience wrapper, not a distributed single-flight lock; concurrent misses can still trigger multiple provider calls. A cache failure permits a provider fallback but does not guarantee availability of the provider or application.

### Manual Key Invalidation

```python
# Invalidate a specific prompt entry
cache.delete("Explain photosynthesis", provider="openai", model_name="gpt-4o")
```

---

## 🧪 Running Tests

The `unittest` suite covers deterministic key hashing, get/set/delete, get-or-set, error handling, lazy configuration checks, and cache routing. It uses in-memory caching or mocks and does not require external services. All 12 tests passed locally with Python 3.12.16 / Django 5.2.20. Other Python/Django combinations listed in package metadata have not been verified in this run.

```bash
# Clone the repository
git clone https://github.com/Hafiz-alt/django-llm-cache.git
cd django-llm-cache

# Install and run tests
python -m pip install -e .
python -m unittest discover -s tests -v
```

---

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

---

## 👤 Author & Support

* **Author**: Hafiz Muhammed P H
* **Email**: [hafizmdph88172@gmail.com](mailto:hafizmdph88172@gmail.com)
* **GitHub**: [@Hafiz-alt](https://github.com/Hafiz-alt)
* **Bug Tracker**: [Issues](https://github.com/Hafiz-alt/django-llm-cache/issues)
