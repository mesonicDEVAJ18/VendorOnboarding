"""Every named check, one module per stage. Importing this package registers them
with the engine (onboarding.apps.OnboardingConfig.ready does it at startup).
Stage 5 (risk) arrives with issue 4.1."""

from . import stage0, stage1, stage2, stage3, stage4  # noqa: F401
