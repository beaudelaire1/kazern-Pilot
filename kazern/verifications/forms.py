from django import forms

from kazern.core.formulaires import DateInput
from kazern.materiel.models import Article, Engin, Fonction, TypeEngin

from .models import TOUS_POSTES, Gabarit, Periodicite, Planification, TypeElement

JOURS = [(0, "Lundi"), (1, "Mardi"), (2, "Mercredi"), (3, "Jeudi"), (4, "Vendredi"), (5, "Samedi"), (6, "Dimanche")]
CHOIX_POSTES = [("", TOUS_POSTES), *Fonction.choices]
TYPES_CONCEPTEUR = [(v, libelle) for v, libelle in TypeElement.choices if v != TypeElement.SIGNATURE]


class FormulaireGabarit(forms.ModelForm):
    class Meta:
        model = Gabarit
        fields = ["nom", "type_engin", "fonction", "description"]
        labels = {
            "nom": "Nom de la partie",
            "type_engin": "Type d'engin vérifié",
            "fonction": "Poste chargé de cette partie",
        }
        help_texts = {"nom": "Ex. « VSAV — partie conducteur », « VSAV — cellule sanitaire »."}

    def __init__(self, *args, sdis=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["type_engin"].queryset = TypeEngin.objects.filter(sdis=sdis, actif=True)
        self.fields["fonction"].choices = CHOIX_POSTES


class FormulaireSection(forms.Form):
    titre = forms.CharField(label="Titre de la section", max_length=80)


class FormulaireElement(forms.Form):
    libelle = forms.CharField(label="Point à vérifier", max_length=120)
    type = forms.ChoiceField(label="Réponse attendue", choices=TYPES_CONCEPTEUR)
    critique = forms.BooleanField(
        label="Élément critique", required=False, help_text="Non conforme : indisponibilité proposée"
    )
    aide = forms.CharField(label="Consigne", max_length=200, required=False)
    article = forms.ModelChoiceField(
        label="Article de la dotation",
        queryset=Article.objects.none(),
        required=False,
        help_text="Quantité : l'attendu vient de la dotation de l'engin",
    )
    attendu = forms.IntegerField(label="Quantité attendue", min_value=0, required=False)
    min = forms.DecimalField(label="Seuil bas", required=False, max_digits=8, decimal_places=2)
    max = forms.DecimalField(label="Seuil haut", required=False, max_digits=8, decimal_places=2)
    unite = forms.CharField(label="Unité", max_length=15, required=False)

    def __init__(self, *args, sdis=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["article"].queryset = Article.objects.filter(sdis=sdis, actif=True)

    def clean(self):
        d = super().clean()
        if d.get("type") == TypeElement.QUANTITE and not d.get("article") and d.get("attendu") is None:
            self.add_error("attendu", "Indiquez la quantité attendue ou liez un article de la dotation.")
        if d.get("type") == TypeElement.VALEUR and d.get("min") is None and d.get("max") is None:
            self.add_error("min", "Indiquez au moins un seuil.")
        return d

    def donnees(self) -> dict:
        d = self.cleaned_data
        resultat = {"libelle": d["libelle"], "type": d["type"], "critique": d["critique"], "aide": d["aide"]}
        if d["type"] == TypeElement.QUANTITE:
            resultat |= {"article": d["article"].pk if d["article"] else None, "attendu": d["attendu"]}
        if d["type"] == TypeElement.VALEUR:
            resultat |= {
                "min": float(d["min"]) if d["min"] is not None else None,
                "max": float(d["max"]) if d["max"] is not None else None,
                "unite": d["unite"],
            }
        return resultat


class FormulairePlanification(forms.ModelForm):
    fonction = forms.ChoiceField(label="Assignée au", choices=CHOIX_POSTES, required=False)
    jour_semaine = forms.TypedChoiceField(label="Jour (hebdomadaire)", choices=JOURS, coerce=int, initial=0)

    class Meta:
        model = Planification
        fields = ["periodicite", "engin", "fonction", "jour_semaine", "jour_mois", "date_ponctuelle", "delai_heures"]
        labels = {
            "periodicite": "Périodicité",
            "engin": "Engin",
            "jour_mois": "Jour du mois (mensuelle)",
            "date_ponctuelle": "Date (ponctuelle)",
            "delai_heures": "À faire sous (heures)",
        }
        widgets = {"date_ponctuelle": DateInput()}

    def __init__(self, *args, gabarit=None, cis=None, **kwargs):
        super().__init__(*args, **kwargs)
        engins = Engin.objects.filter(cis=cis)
        if gabarit.type_engin_id:
            engins = engins.filter(type_id=gabarit.type_engin_id)
        self.fields["engin"].queryset = engins
        self.fields["engin"].empty_label = "Tous les engins du type"
        self.fields["periodicite"].choices = Periodicite.choices
        if not self.is_bound:
            # Le poste de la partie sert de valeur par défaut.
            self.fields["fonction"].initial = gabarit.fonction

    def clean(self):
        d = super().clean()
        if d.get("periodicite") == Periodicite.PONCTUELLE and not d.get("date_ponctuelle"):
            self.add_error("date_ponctuelle", "Indiquez la date.")
        return d
