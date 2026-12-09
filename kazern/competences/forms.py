from django import forms

from kazern.core.formulaires import DateInput, FormulaireKazern

from .models import CompetenceAgent, SeanceMaintien


class FormulaireCompetenceAgent(FormulaireKazern):
    class Meta:
        model = CompetenceAgent
        fields = ["competence", "obtenue_le", "mode", "derniere_validation", "suspendue", "motif_suspension"]

    def __init__(self, *args, sdis=None, **kwargs):
        super().__init__(*args, **kwargs)
        if sdis is not None:
            self.fields["competence"].queryset = sdis.competences.filter(active=True)
        self.fields["derniere_validation"].required = False
        self.fields["derniere_validation"].help_text = "Vide : date d'obtention."

    def clean(self):
        donnees = super().clean()
        if not donnees.get("derniere_validation"):
            donnees["derniere_validation"] = donnees.get("obtenue_le")
            self.instance.derniere_validation = donnees.get("obtenue_le")
        return donnees


class FormulaireSeance(FormulaireKazern):
    class Meta:
        model = SeanceMaintien
        fields = ["date", "heures", "nature", "libelle", "competences"]
        widgets = {"competences": forms.CheckboxSelectMultiple}

    def __init__(self, *args, sdis=None, **kwargs):
        super().__init__(*args, **kwargs)
        if sdis is not None:
            self.fields["competences"].queryset = sdis.competences.filter(active=True)


class FormulaireTestEligibilite(forms.Form):
    competences = forms.ModelMultipleChoiceField(queryset=None, widget=forms.CheckboxSelectMultiple)
    debut = forms.DateTimeField(
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}), input_formats=["%Y-%m-%dT%H:%M"]
    )
    fin = forms.DateTimeField(
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}), input_formats=["%Y-%m-%dT%H:%M"]
    )
    fonction = forms.CharField(required=False, help_text="Ex. conducteur — pour les restrictions d'aptitude")

    def __init__(self, *args, sdis=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["competences"].queryset = sdis.competences.filter(active=True) if sdis else None

    def clean(self):
        donnees = super().clean()
        if donnees.get("debut") and donnees.get("fin") and donnees["fin"] <= donnees["debut"]:
            raise forms.ValidationError("La fin du créneau doit suivre son début.")
        return donnees


__all__ = ["DateInput", "FormulaireCompetenceAgent", "FormulaireSeance", "FormulaireTestEligibilite"]
