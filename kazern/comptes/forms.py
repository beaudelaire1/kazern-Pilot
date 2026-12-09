from django import forms
from django.contrib.auth.forms import AuthenticationForm

from . import services


class FormulaireConnexion(AuthenticationForm):
    error_messages = {
        "invalid_login": "Identifiant ou mot de passe incorrect. Vérifiez la saisie et réessayez.",
        "inactive": "Ce compte est désactivé. Contactez votre gestionnaire RH.",
        "verrouille": "Trop de tentatives. Patientez quelques minutes avant de réessayer.",
    }

    def __init__(self, request=None, *args, **kwargs):
        super().__init__(request, *args, **kwargs)
        self.fields["username"].label = "Identifiant"
        self.fields["username"].widget.attrs.update({"autocomplete": "username", "autofocus": True})
        self.fields["password"].widget.attrs.update({"autocomplete": "current-password"})

    def _adresse_ip(self) -> str:
        return self.request.META.get("REMOTE_ADDR", "") if self.request else ""

    def clean(self):
        identifiant = self.cleaned_data.get("username") or ""
        if services.est_verrouille(identifiant, self._adresse_ip()):
            raise forms.ValidationError(self.error_messages["verrouille"], code="verrouille")
        try:
            donnees = super().clean()
        except forms.ValidationError:
            services.enregistrer_echec(identifiant, self._adresse_ip())
            raise
        services.reinitialiser(identifiant, self._adresse_ip())
        return donnees
