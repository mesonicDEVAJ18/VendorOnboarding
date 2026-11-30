"""Every named check, one module per stage. Importing this package registers them
with the engine (onboarding.apps.OnboardingConfig.ready does it at startup)."""

from . import stage0  # noqa: F401
