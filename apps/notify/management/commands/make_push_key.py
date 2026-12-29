import base64

from cryptography.hazmat.primitives.asymmetric import ec
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Print a new VAPID_PRIVATE_KEY for browser notifications."

    def handle(self, **options):
        number = ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value
        self.stdout.write("VAPID_PRIVATE_KEY=" + base64.urlsafe_b64encode(
            number.to_bytes(32, "big")).rstrip(b"=").decode())
