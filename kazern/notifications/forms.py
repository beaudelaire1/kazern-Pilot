from django import forms

from .models import Preferences


class FormulairePreferences(forms.ModelForm):
    class Meta:
        model = Preferences
        fields = ["push", "sms", "email", "silence_debut", "silence_fin"]
        widgets = {
            "silence_debut": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "silence_fin": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        }
        help_texts = {
            "silence_debut": "Ex. 22:00. Les notifications critiques passent toujours.",
            "silence_fin": "Ex. 07:00.",
        }

    def clean(self):
        donnees = super().clean()
        if bool(donnees.get("silence_debut")) != bool(donnees.get("silence_fin")):
            raise forms.ValidationError("Indiquez le début et la fin de la plage de silence, ou aucun des deux.")
        return donnees
