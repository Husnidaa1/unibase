import time

from django.apps import AppConfig
from django.db.models.signals import post_migrate

ISHGA_TUSHGAN = time.time()


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core"
    verbose_name = "UniBase"

    def ready(self):
        from .roles import rollarni_yarat
        post_migrate.connect(rollarni_yarat, sender=self)
        from . import audit
        audit.ulash()
