from django.apps import AppConfig


class OnboardingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "onboarding"
    verbose_name = "Vendor onboarding"

    def ready(self):
        from . import outcomes  # noqa: F401  registers what happens after each status decision
        from .rules import checks  # noqa: F401  registers every named check with the engine
