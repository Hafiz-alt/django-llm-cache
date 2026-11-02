#!/usr/bin/env python
"""
Setup and distribution configuration for django-llm-cache.
"""

from pathlib import Path
from setuptools import find_packages, setup

# Read the contents of README.md for long_description
this_directory = Path(__file__).parent
readme_path = this_directory / "README.md"
long_description = (
    readme_path.read_text(encoding="utf-8")
    if readme_path.exists()
    else "A high-performance caching layer for LLM responses in Django."
)

setup(
    name="django-llm-cache",
    version="0.1.0",
    author="Hafiz Muhammed P H",
    author_email="hafizmdph88172@gmail.com",
    description=(
        "Production-grade, drop-in caching utility for LLM API prompts and "
        "responses in Django, cutting token costs and latency."
    ),
    long_description=long_description,
    long_description_content_type="text/markdown",
    url="https://github.com/Hafiz-alt/django-llm-cache",
    project_urls={
        "Documentation": "https://github.com/Hafiz-alt/django-llm-cache#readme",
        "Source": "https://github.com/Hafiz-alt/django-llm-cache",
        "Tracker": "https://github.com/Hafiz-alt/django-llm-cache/issues",
    },
    packages=find_packages(exclude=["tests*", "examples*"]),
    package_data={"django_llm_cache": ["py.typed"]},
    include_package_data=True,
    python_requires=">=3.8",
    install_requires=[
        "Django>=3.2",
    ],
    extras_require={
        "dev": [
            "pytest>=7.0",
            "pytest-django>=4.5",
            "flake8>=5.0",
            "black>=22.0",
            "twine>=4.0",
            "build>=0.10.0",
        ],
    },
    classifiers=[
        "Development Status :: 5 - Production/Stable",
        "Environment :: Web Environment",
        "Framework :: Django",
        "Framework :: Django :: 3.2",
        "Framework :: Django :: 4.0",
        "Framework :: Django :: 4.1",
        "Framework :: Django :: 4.2",
        "Framework :: Django :: 5.0",
        "Framework :: Django :: 5.1",
        "Framework :: Django :: 6.0",
        "Intended Audience :: Developers",
        "Intended Audience :: Information Technology",
        "License :: OSI Approved :: MIT License",
        "Natural Language :: English",
        "Operating System :: OS Independent",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.8",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Topic :: Internet :: WWW/HTTP",
        "Topic :: Software Development :: Libraries :: Application Frameworks",
        "Topic :: Software Development :: Libraries :: Python Modules",
        "Topic :: Scientific/Engineering :: Artificial Intelligence",
        "Typing :: Typed",
    ],
    keywords=[
        "django",
        "llm",
        "cache",
        "openai",
        "gemini",
        "groq",
        "claude",
        "anthropic",
        "tokens",
        "caching",
        "redis",
        "ai",
    ],
    zip_safe=False,
)
