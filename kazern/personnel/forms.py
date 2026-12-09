from django import forms

from kazern.core.formulaires import DateInput, FormulaireKazern
from kazern.organisation.models import CIS

from .models import (
    Absence,
    AffectationCIS,
    Agent,
    DemandeRectification,
    Engagement,
    HistoriqueGrade,
    StatutAptitude,
    Titre,
    TypeDocument,
)


class FormulaireAgent(FormulaireKazern):
    class Meta:
        model = Agent
        fields = [
            "matricule",
            "nom",
            "prenom",
            "statut",
            "grade",
            "date_entree",
            "date_sortie",
            "actif",
            "telephone",
            "email_personnel",
            "adresse",
            "contact_urgence",
        ]
        widgets = {"adresse": forms.Textarea(attrs={"rows": 2}), "contact_urgence": forms.TextInput()}

    def __init__(self, *args, sdis=None, **kwargs):
        super().__init__(*args, **kwargs)
        if sdis is not None:
            self.fields["grade"].queryset = sdis.grades.all()


class FormulaireNouvelAgent(FormulaireAgent):
    cis = forms.ModelChoiceField(label="CIS d'affectation principale", queryset=CIS.objects.none())
    email_compte = forms.EmailField(
        label="E-mail pour l'invitation",
        required=False,
        help_text="Renseigné : un compte est créé et l'agent reçoit une invitation à usage unique.",
    )

    def __init__(self, *args, cis_possibles=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["cis"].queryset = cis_possibles if cis_possibles is not None else CIS.objects.none()


class FormulaireAffectation(FormulaireKazern):
    class Meta:
        model = AffectationCIS
        fields = ["cis", "principale", "debut", "fin"]

    def __init__(self, *args, cis_possibles=None, **kwargs):
        super().__init__(*args, **kwargs)
        if cis_possibles is not None:
            self.fields["cis"].queryset = cis_possibles

    def clean(self):
        donnees = super().clean()
        if donnees.get("fin") and donnees.get("debut") and donnees["fin"] < donnees["debut"]:
            raise forms.ValidationError("La fin doit suivre le début.")
        return donnees


class FormulaireGrade(FormulaireKazern):
    class Meta:
        model = HistoriqueGrade
        fields = ["grade", "date_effet"]


class FormulaireEngagement(FormulaireKazern):
    class Meta:
        model = Engagement
        fields = ["debut", "fin"]


class FormulaireTitre(FormulaireKazern):
    class Meta:
        model = Titre
        fields = ["type", "obtenu_le", "valide_jusqu_au"]


class FormulaireAbsence(FormulaireKazern):
    class Meta:
        model = Absence
        fields = ["motif", "debut", "fin"]
        help_texts = {"motif": "Motif générique uniquement : aucun détail médical."}

    def clean(self):
        donnees = super().clean()
        if donnees.get("debut") and donnees.get("fin") and donnees["fin"] <= donnees["debut"]:
            raise forms.ValidationError("La fin de l'absence doit suivre son début.")
        return donnees


class FormulaireDocument(forms.Form):
    type = forms.ChoiceField(choices=TypeDocument.choices)
    titre = forms.CharField(max_length=150)
    date_document = forms.DateField(label="Date du document", required=False, widget=DateInput())
    echeance = forms.DateField(label="Échéance", required=False, widget=DateInput())
    fichier = forms.FileField(help_text="PDF, JPEG ou PNG, 10 Mo au maximum. Stocké chiffré.")


class FormulaireAptitude(forms.Form):
    statut = forms.ChoiceField(choices=StatutAptitude.choices)
    decide_le = forms.DateField(label="Date de la décision", widget=DateInput())
    valide_jusqu_au = forms.DateField(label="Valable jusqu'au", required=False, widget=DateInput())
    prochaine_visite = forms.DateField(required=False, widget=DateInput())
    fonctions_interdites = forms.CharField(
        label="Fonctions interdites",
        required=False,
        help_text="Une par ligne (ex. conducteur, port de l'ARI). Jamais de diagnostic.",
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def clean_fonctions_interdites(self):
        return [ligne.strip() for ligne in self.cleaned_data["fonctions_interdites"].splitlines() if ligne.strip()]


class FormulaireRectification(FormulaireKazern):
    class Meta:
        model = DemandeRectification
        fields = ["message"]
        labels = {"message": "Qu'est-ce qui est inexact ?"}
        widgets = {"message": forms.Textarea(attrs={"rows": 4})}
