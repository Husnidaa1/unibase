"""Muddati kelgan avtomatik hisobotlarni yaratadi.

Serverda cron orqali ishga tushiriladi, masalan har soatda:
    0 * * * *  cd /srv/unibase && python manage.py hisobot_rejasi
"""
from django.core.management.base import BaseCommand
from django.utils import timezone

from core.models import RejaHisobot
from core.views_reports import reja_ishga_tushir


class Command(BaseCommand):
    help = "Muddati kelgan avtomatik hisobotlarni yaratadi"

    def handle(self, *args, **opts):
        n = 0
        for r in RejaHisobot.objects.filter(faol=True, keyingi__lte=timezone.now()):
            h = reja_ishga_tushir(r)
            n += 1
            self.stdout.write(f"✓ {r.nomi} → {h.fayl.name}")
        self.stdout.write(self.style.SUCCESS(f"{n} ta hisobot yaratildi."))
