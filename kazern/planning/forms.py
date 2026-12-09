from django import forms

from kazern.core.formulaires import FormulaireKazern
from kazern.materiel.models import Engin

from .models import Cycle, Equipe, ModeleCreneau

JOURS = [("0", "Lun"), ("1", "Mar"), ("2", "Mer"), ("3", "Jeu"), ("4", "Ven"), ("5", "Sam"), ("6", "Dim")]


class FormulaireModeleCreneau(FormulaireKazern):
    jours_actifs = forms.MultipleChoiceField(
        label="Jours actifs", choices=JOURS, initial=[j for j, _ in JOURS], widget=forms.CheckboxSelectMultiple
    )

    class Meta:
        model = ModeleCreneau
        fields = ["libelle", "code", "heure_debut", "duree_heures", "regime", "nuit", "ordre", "actif"]
        widgets = {"heure_debut": forms.TimeInput(attrs={"type": "time"}, format="%H:%M")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial["jours_actifs"] = [str(i) for i, v in enumerate(self.instance.jours) if v == "1"]

    def clean_duree_heures(self):
        duree = self.cleaned_data["duree_heures"]
        if not 1 <= duree <= 48:
            raise forms.ValidationError("Entre 1 et 48 heures.")
        return duree

    def save(self, commit=True):
        actifs = set(self.cleaned_data["jours_actifs"])
        self.instance.jours = "".join("1" if str(i) in actifs else "0" for i in range(7))
        return super().save(commit)


class FormulaireEngin(FormulaireKazern):
    class Meta:
        model = Engin
        fields = ["type", "indicatif", "numero_parc", "immatriculation", "statut", "ordre"]

    def __init__(self, *args, sdis=None, **kwargs):
        super().__init__(*args, **kwargs)
        if sdis is not None:
            self.fields["type"].queryset = sdis.types_engins.filter(actif=True)


class FormulaireEquipe(FormulaireKazern):
    class Meta:
        model = Equipe
        fields = ["nom", "membres"]
        widgets = {"membres": forms.CheckboxSelectMultiple}

    def __init__(self, *args, agents=None, **kwargs):
        super().__init__(*args, **kwargs)
        if agents is not None:
            self.fields["membres"].queryset = agents


class FormulaireCycle(FormulaireKazern):
    sequence_texte = forms.CharField(
        label="Séquence",
        help_text="Noms d'équipe séparés par des virgules, un tiret pour un jour sans équipe. Ex. 24/48 : A,B,C",
    )

    class Meta:
        model = Cycle
        fields = ["libelle", "modele", "date_reference", "actif"]

    def __init__(self, *args, cis=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.cis = cis
        self.fields["modele"].queryset = ModeleCreneau.objects.filter(cis=cis)
        self.fields["date_reference"].help_text = "Jour où la séquence commence (première équipe)."
        if self.instance.pk:
            noms = dict(Equipe.objects.filter(cis=cis).values_list("id", "nom"))
            self.initial["sequence_texte"] = ",".join(noms.get(i, "-") for i in self.instance.sequence)

    def clean_sequence_texte(self):
        equipes = {e.nom.upper(): e.pk for e in Equipe.objects.filter(cis=self.cis)}
        sequence = []
        for morceau in self.cleaned_data["sequence_texte"].split(","):
            nom = morceau.strip().upper()
            if nom in ("-", ""):
                sequence.append(None)
            elif nom in equipes:
                sequence.append(equipes[nom])
            else:
                raise forms.ValidationError(f"Équipe inconnue : {morceau.strip()}")
        if not any(sequence):
            raise forms.ValidationError("La séquence doit contenir au moins une équipe.")
        return sequence

    def save(self, commit=True):
        self.instance.sequence = self.cleaned_data["sequence_texte"]
        self.instance.cis = self.cis
        return super().save(commit)


class FormulaireEchange(forms.Form):
    remplacant = forms.ModelChoiceField(label="Remplaçant", queryset=None, empty_label="Choisir un agent")
    motif = forms.CharField(label="Motif (facultatif)", max_length=200, required=False)

    def __init__(self, *args, agents=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["remplacant"].queryset = agents
