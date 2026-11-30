"""Every named check, one module per stage. Importing this package registers them
with the engine (onboarding.apps.OnboardingConfig.ready does it at startup).
Stage 5 (risk) starts with RISK_DETAILS_CHANGED (issue 3.3); issue 4.1 adds the rest."""

from . import stage0, stage1, stage2, stage3, stage4, stage5  # noqa: F401
