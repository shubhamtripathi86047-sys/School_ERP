from django.core.management.base import BaseCommand
from django.utils import timezone

from erp.models import FaceProfile


class Command(BaseCommand):
    help = "Remove expired face templates and their enrollment metadata."

    def handle(self, *args, **options):
        count, _ = FaceProfile.objects.filter(expires_on__lt=timezone.localdate()).delete()
        self.stdout.write(self.style.SUCCESS(f"Removed {count} expired face profiles."))
