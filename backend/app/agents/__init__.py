"""AI agents. Importing the package registers their deterministic mock implementations, so the
whole pipeline also runs offline (LLM_PROVIDER=mock) in tests, CI and keyless demos."""
from app.agents import mock_handlers  # noqa: F401
