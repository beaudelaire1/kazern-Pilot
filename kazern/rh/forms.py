"""Formulaires du module RH."""

from django import forms
from django.core.exceptions import ValidationError

from kazern.core.formulaires import FormulaireKazern

from .models import ArticleTenue, DemandeTenue, MouvementTenue, SessionFormation, TaillesAgent, VisiteMedicale


class FormulaireVisite(FormulaireKazern):
    class Meta:
        model = VisiteMedicale
        fields = ["nature", "rendez_vous", "lieu", "commentaire"]


class FormulaireSession(FormulaireKazern):
    class Meta:
        model = SessionFormation
        fields = [
            "nature",
            "competence",
            "intitule",
            "modalite",
            "debut",
            "fin",
            "jours",
            "lieu",
            "formateurs",
            "places",
            "heures",
        ]

    def __init__(self, *args, sdis, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["competence"].queryset = self.fields["competence"].queryset.filter(sdis=sdis, active=True)
        self.fields["heures"].help_text = "Pour une FMPA : heures créditées à chaque présent."
        self.fields["debut"].help_text = "Premier jour et heure de début de chaque séance."
        self.fields[
            "fin"
        ].help_text = "Dernier jour et heure de fin de chaque séance (séance unique : fin de la séance)."
        self.fields["places"].help_text = "Vide : sans limite. Au-delà, les inscrits passent en liste d'attente."
        self.fields["modalite"].required = False
        self.fields["jours"].required = False

    def clean_modalite(self):
        return self.cleaned_data.get("modalite") or SessionFormation.Modalite.UNIQUE

    def clean_jours(self):
        return self.cleaned_data.get("jours") or "1111100"


class FormulaireInscription(forms.Form):
    agents = forms.MultipleChoiceField(label="Agents à inscrire", widget=forms.CheckboxSelectMultiple, choices=())

    def __init__(self, *args, agents, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["agents"].choices = [(str(a.pk), f"{a.nom.upper()} {a.prenom}") for a in agents]


class FormulaireTailles(forms.ModelForm):
    class Meta:
        model = TaillesAgent
        fields = ["veste", "pantalon", "chaussures", "haut", "tete", "gants"]
        help_texts = {"veste": "Ex. 2, M, 104", "chaussures": "Ex. 42"}


class FormulaireDemande(forms.ModelForm):
    class Meta:
        model = DemandeTenue
        fields = ["article", "taille", "quantite", "motif", "precision"]

    def __init__(self, *args, sdis, tailles=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["article"].queryset = ArticleTenue.objects.filter(sdis=sdis, actif=True)
        self.fields["taille"].help_text = "Laissée vide, votre taille enregistrée est reprise."
        self.tailles = tailles

    def clean(self):
        donnees = super().clean()
        article = donnees.get("article")
        if article and not donnees.get("taille") and self.tailles is not None:
            donnees["taille"] = self.tailles.taille_pour(article.type_taille)
        return donnees


class FormulaireMouvement(forms.Form):
    NATURES = [
        (MouvementTenue.Nature.ENTREE, "Entrée (livraison)"),
        (MouvementTenue.Nature.REBUT, "Mise au rebut (sortie)"),
        (MouvementTenue.Nature.INVENTAIRE, "Correction d'inventaire (+ ou −)"),
    ]
    article = forms.ModelChoiceField(queryset=ArticleTenue.objects.none())
    taille = forms.CharField(max_length=10, required=False, help_text="Vide pour un article en taille unique")
    nature = forms.ChoiceField(choices=NATURES)
    quantite = forms.IntegerField(label="Quantité")
    commentaire = forms.CharField(max_length=250, required=False)

    def __init__(self, *args, sdis, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["article"].queryset = ArticleTenue.objects.filter(sdis=sdis, actif=True)

    def quantite_signee(self) -> int:
        quantite, nature = self.cleaned_data["quantite"], self.cleaned_data["nature"]
        if nature == MouvementTenue.Nature.INVENTAIRE:
            return quantite
        if quantite <= 0:
            raise ValidationError("La quantité doit être positive.")
        return quantite if nature == MouvementTenue.Nature.ENTREE else -quantite


class FormulaireRecuperation(forms.Form):
    taille_rendue = forms.CharField(label="Taille de la pièce rendue", max_length=10, required=False)
    remise_en_stock = forms.BooleanField(label="En bon état : la remettre en stock", required=False)
    commentaire = forms.CharField(max_length=200, required=False)
