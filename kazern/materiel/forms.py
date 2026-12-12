import uuid

from django import forms

from kazern.core.formulaires import DateInput

from .models import Anomalie, Article, Emplacement, Engin, Mouvement, StatutEngin


class FormulaireDisponibilite(forms.Form):
    statut = forms.ChoiceField(label="Disponibilité technique", choices=StatutEngin.choices)
    motif = forms.CharField(label="Motif", max_length=200, required=False)
    retour_prevu = forms.DateField(label="Retour prévu", required=False, widget=DateInput())
    systel_confirme = forms.BooleanField(
        label="J'ai déclaré ce changement dans Systel", required=False, help_text="Procédure du SDIS : Systel fait foi."
    )

    def clean(self):
        donnees = super().clean()
        if donnees.get("statut") in (StatutEngin.INDISPONIBLE, StatutEngin.MAINTENANCE) and not donnees.get("motif"):
            self.add_error("motif", "Indiquez le motif de l'indisponibilité.")
        return donnees


class FormulaireMouvement(forms.Form):
    uid = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)
    nature = forms.ChoiceField(label="Mouvement", choices=Mouvement.Nature.choices)
    article = forms.ModelChoiceField(label="Article", queryset=Article.objects.none())
    quantite = forms.IntegerField(label="Quantité", min_value=1)
    source = forms.ModelChoiceField(
        label="Depuis", queryset=Emplacement.objects.none(), required=False, help_text="Sauf pour une entrée"
    )
    destination = forms.ModelChoiceField(
        label="Vers", queryset=Emplacement.objects.none(), required=False, help_text="Entrée ou transfert"
    )
    peremption = forms.DateField(
        label="Péremption du lot",
        required=False,
        widget=DateInput(),
        help_text="Vide en sortie : le lot le plus ancien",
    )
    commentaire = forms.CharField(label="Commentaire", max_length=200, required=False)

    def __init__(self, *args, cis=None, **kwargs):
        super().__init__(*args, **kwargs)
        # Archivés : plus de nouvelle entrée, mais on peut encore vider leur stock (source).
        self.fields["article"].queryset = Article.objects.filter(
            sdis_id=cis.groupement.sdis_id, serialise=False, actif=True
        )
        emplacements = Emplacement.objects.filter(cis=cis).select_related("engin")
        self.fields["source"].queryset = emplacements
        self.fields["destination"].queryset = emplacements.filter(actif=True)

    def clean(self):
        donnees = super().clean()
        nature = donnees.get("nature")
        if nature == Mouvement.Nature.ENTREE:
            donnees["source"] = None
            if not donnees.get("destination"):
                self.add_error("destination", "Choisissez où entre le stock.")
        elif nature == Mouvement.Nature.TRANSFERT:
            if not donnees.get("source") or not donnees.get("destination"):
                raise forms.ValidationError("Un transfert va d'un emplacement à un autre.")
        elif nature:
            donnees["destination"] = None
            if not donnees.get("source"):
                self.add_error("source", "Choisissez d'où sort le stock.")
        return donnees


class FormulaireAnomalie(forms.ModelForm):
    class Meta:
        model = Anomalie
        fields = ["titre", "engin", "priorite", "description"]
        labels = {"titre": "Problème constaté", "engin": "Engin concerné"}
        widgets = {"description": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, cis=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["engin"].queryset = Engin.objects.filter(cis=cis)
        self.fields["engin"].required = False


class FormulaireTransition(forms.Form):
    vers = forms.ChoiceField(label="Nouvel état")
    destinataire = forms.CharField(label="Atelier ou service", max_length=100, required=False)
    commentaire = forms.CharField(
        label="Commentaire", required=False, widget=forms.Textarea(attrs={"rows": 3}), max_length=300
    )

    def __init__(self, *args, anomalie=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["vers"].choices = anomalie.transitions
        self.fields["destinataire"].initial = anomalie.destinataire
