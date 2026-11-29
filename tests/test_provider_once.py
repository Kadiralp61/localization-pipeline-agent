"""Single-request provider smoke test. Prints no secrets."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lpa.translate import (  # noqa: E402
    DEFAULT_GROQ_MODEL,
    DEFAULT_OLLAMA_MODEL,
    DEFAULT_OLLAMA_TEMPERATURE,
    GroqProvider,
    OllamaProvider,
    ProviderConfig,
)

provider_name = sys.argv[1] if len(sys.argv) > 1 else "groq"
sources = ["Play", "Are you sure you want to exit game?", "Button"]

if provider_name == "groq":
    provider = GroqProvider(ProviderConfig(model=DEFAULT_GROQ_MODEL, timeout=60))
else:
    provider = OllamaProvider(
        ProviderConfig(
            model=DEFAULT_OLLAMA_MODEL,
            temperature=DEFAULT_OLLAMA_TEMPERATURE,
            timeout=120,
        )
    )


def notice(message: str) -> None:
    print(message, file=sys.stderr)


started = time.perf_counter()
result = provider.translate_batch(sources, notice)
elapsed = time.perf_counter() - started
print(f"provider={provider.name} model={provider.config.model} sure={elapsed:.1f}s")
for source, translation in zip(sources, result):
    print(f"  {source!r} -> {translation!r}")
