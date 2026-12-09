from django import forms
from django.contrib.auth import password_validation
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


class FormulaireCodeTOTP(forms.Form):
    code = forms.CharField(
        label="Code à 6 chiffres",
        max_length=7,
        widget=forms.TextInput(
            attrs={"inputmode": "numeric", "autocomplete": "one-time-code", "autofocus": True, "pattern": "[0-9 ]*"}
        ),
    )


class FormulaireMotDePasse(forms.Form):
    mot_de_passe = forms.CharField(
        label="Mot de passe", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"})
    )
    confirmation = forms.CharField(
        label="Confirmation", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"})
    )

    def __init__(self, utilisateur, *args, **kwargs):
        self.utilisateur = utilisateur
        super().__init__(*args, **kwargs)
        self.fields["mot_de_passe"].help_text = "Au moins 12 caractères, sans rapport avec votre identité."

    def clean(self):
        donnees = super().clean()
        if donnees.get("mot_de_passe") != donnees.get("confirmation"):
            raise forms.ValidationError("Les deux mots de passe ne correspondent pas. Saisissez-les à l'identique.")
        if donnees.get("mot_de_passe"):
            password_validation.validate_password(donnees["mot_de_passe"], self.utilisateur)
        return donnees


class FormulaireChangementImpose(FormulaireMotDePasse):
    """Premier changement du mot de passe provisoire reçu par e-mail."""

    actuel = forms.CharField(
        label="Mot de passe provisoire (reçu par e-mail)",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )
    field_order = ["actuel", "mot_de_passe", "confirmation"]

    def clean_actuel(self):
        actuel = self.cleaned_data["actuel"]
        if not self.utilisateur.check_password(actuel):
            raise forms.ValidationError("Mot de passe provisoire incorrect.")
        return actuel

    def clean(self):
        donnees = super().clean()
        if donnees.get("actuel") and donnees.get("actuel") == donnees.get("mot_de_passe"):
            raise forms.ValidationError("Choisissez un mot de passe différent du mot de passe provisoire.")
        return donnees
