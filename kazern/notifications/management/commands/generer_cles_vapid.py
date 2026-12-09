"""Génère une paire de clés VAPID pour le Web Push (à placer dans KAZERN_VAPID_PRIVEE)."""

import base64

from cryptography.hazmat.primitives.asymmetric import ec
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Affiche une nouvelle clé privée VAPID (variable KAZERN_VAPID_PRIVEE) et sa clé publique."

    def handle(self, *args, **options):
        cle = ec.generate_private_key(ec.SECP256R1())
        brute = cle.private_numbers().private_value.to_bytes(32, "big")
        privee = base64.urlsafe_b64encode(brute).rstrip(b"=").decode()
        self.stdout.write(f"KAZERN_VAPID_PRIVEE={privee}")
        self.stdout.write("Conservez-la secrète ; la changer oblige les agents à réactiver les notifications push.")
