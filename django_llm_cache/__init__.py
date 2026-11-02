"""
django-llm-cache
~~~~~~~~~~~~~~~~

A high-performance, production-grade drop-in caching layer for LLM queries in Django.
Saves token expenses and eliminates latency for duplicate LLM API calls.
"""

from django_llm_cache.cache import LLMResponseCache, default_cache

__version__ = "0.1.0"
__author__ = "Hafiz Muhammed P H"
__email__ = "hafizmdph88172@gmail.com"

__all__ = [
    "LLMResponseCache",
    "default_cache",
    "__version__",
    "__author__",
    "__email__",
]
