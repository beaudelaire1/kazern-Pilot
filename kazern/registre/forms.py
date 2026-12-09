"""Formulaires du registre : saisie rapide (< 30 s), rapport par nature, main courante, passation."""

from datetime import datetime, timedelta

from django import forms
from django.forms import inlineformset_factory
from django.utils import timezone

from kazern.core.formulaires import DateHeureInput
from kazern.materiel.models import Article, Emplacement

from .models import CHAMPS_PAR_NATURE, PARTENAIRES, EvenementMainCourante, MaterielRapport, Nature, Rapport, Victime

JALONS = ("depart", "arrivee", "fin", "retour")


class HeureInput(forms.TimeInput):
    input_type = "time"

    def __init__(self, attrs=None):
        super().__init__(attrs, format="%H:%M")


class FormulaireIntervention(forms.Form):
    """Les horaires se saisissent en heures : un horaire « avant » le précédent passe au lendemain."""

    numero_systel = forms.CharField(
        label="N° d'intervention Systel",
        max_length=30,
        widget=forms.TextInput(attrs={"autocomplete": "off", "inputmode": "numeric", "autofocus": True}),
    )
    nature = forms.ChoiceField(label="Nature", choices=Nature.choices, widget=forms.RadioSelect)
    commune = forms.CharField(label="Commune", max_length=80, widget=forms.TextInput(attrs={"list": "communes"}))
    adresse = forms.CharField(label="Adresse ou lieu-dit", max_length=200, required=False)
    alerte = forms.DateTimeField(label="Alerte", widget=DateHeureInput(), input_formats=["%Y-%m-%dT%H:%M"])
    depart = forms.TimeField(label="Départ", required=False, widget=HeureInput())
    arrivee = forms.TimeField(label="Arrivée sur les lieux", required=False, widget=HeureInput())
    fin = forms.TimeField(label="Fin d'intervention", required=False, widget=HeureInput())
    retour = forms.TimeField(label="Retour au centre", required=False, widget=HeureInput())

    def clean_numero_systel(self):
        return self.cleaned_data["numero_systel"].strip().upper()

    def clean_alerte(self):
        alerte = self.cleaned_data["alerte"]
        if alerte > timezone.now():
            raise forms.ValidationError("Une intervention s'enregistre une fois terminée : l'alerte est dans le futur.")
        return alerte

    def clean(self):
        donnees = super().clean()
        alerte = donnees.get("alerte")
        if not alerte:
            return donnees
        precedent = timezone.localtime(alerte)
        for nom in JALONS:
            heure = donnees.get(nom)
            if heure is None:
                continue
            instant = timezone.make_aware(datetime.combine(precedent.date(), heure), precedent.tzinfo)
            if instant < precedent:
                instant += timedelta(days=1)
            if instant - timezone.localtime(alerte) > timedelta(hours=72):
                self.add_error(nom, "Plus de 72 h après l'alerte : vérifiez l'horaire.")
                continue
            donnees[nom] = instant
            precedent = instant
        if donnees.get("retour") and donnees["retour"] > timezone.now() + timedelta(minutes=5):
            self.add_error("retour", "Le retour ne peut pas être dans le futur.")
        return donnees

    def donnees_intervention(self) -> dict:
        d = self.cleaned_data
        return {
            cle: d.get(cle) or ("" if cle == "adresse" else None)
            for cle in ("numero_systel", "nature", "commune", "adresse", "alerte", *JALONS)
        }


class FormulaireRapport(forms.ModelForm):
    partenaires = forms.MultipleChoiceField(
        label="Partenaires présents",
        choices=[(p, p) for p in PARTENAIRES],
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = Rapport
        fields = ["situation", "actions", "moyens", "partenaires", "observations"]
        widgets = {
            "situation": forms.Textarea(attrs={"rows": 3}),
            "actions": forms.Textarea(attrs={"rows": 4}),
            "moyens": forms.Textarea(attrs={"rows": 2}),
            "observations": forms.Textarea(attrs={"rows": 2}),
        }
        help_texts = {
            "situation": "Ce que l'équipe a trouvé en arrivant. Pas de nom, pas de bilan médical.",
            "observations": "Aucune donnée médicale ni nominative.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        nature = self.instance.intervention.nature
        self.champs_nature = []
        for cle, libelle, genre, choix in CHAMPS_PAR_NATURE.get(nature, []):
            nom = f"d_{cle}"
            initial = (self.instance.details or {}).get(cle)
            if genre == "choix":
                champ = forms.ChoiceField(label=libelle, choices=[("", "—")] + [(c, c) for c in choix], required=False)
            elif genre == "nombre":
                champ = forms.DecimalField(label=libelle, required=False, min_value=0, max_digits=9, decimal_places=1)
            else:
                champ = forms.BooleanField(label=libelle, required=False)
            champ.initial = initial
            self.fields[nom] = champ
            self.champs_nature.append(nom)

    def champs_communs(self):
        return [self[n] for n in ("situation", "actions", "moyens", "observations")]

    def champs_specifiques(self):
        return [self[n] for n in self.champs_nature]

    def save(self, commit=True):
        rapport = super().save(commit=False)
        details = {}
        for nom in self.champs_nature:
            valeur = self.cleaned_data.get(nom)
            if valeur in (None, "", False):
                continue
            details[nom[2:]] = float(valeur) if hasattr(valeur, "as_tuple") else valeur
        rapport.details = details
        if commit:
            rapport.save()
        return rapport


class FormulaireVictime(forms.ModelForm):
    class Meta:
        model = Victime
        fields = ["nombre", "tranche_age", "sexe", "gravite", "devenir"]
        labels = {"tranche_age": "Tranche d'âge", "gravite": "Gravité"}
        widgets = {"nombre": forms.NumberInput(attrs={"min": 1, "max": 99})}


class FormulaireMateriel(forms.ModelForm):
    class Meta:
        model = MaterielRapport
        fields = ["nature", "article", "emplacement", "quantite", "commentaire"]
        labels = {
            "nature": "Consommé ou endommagé",
            "emplacement": "Pris dans",
            "quantite": "Quantité",
            "commentaire": "Précision",
        }

    def __init__(self, *args, cis=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["article"].queryset = Article.objects.filter(sdis_id=cis.groupement.sdis_id).order_by("libelle")
        self.fields["emplacement"].queryset = Emplacement.objects.filter(cis=cis).select_related("engin")
        self.fields["emplacement"].help_text = "Obligatoire pour décompter un consommable"
        self.fields["quantite"].widget.attrs.update({"min": 1})

    def clean(self):
        donnees = super().clean()
        if (
            donnees.get("nature") == MaterielRapport.Nature.CONSOMME
            and donnees.get("article")
            and not donnees.get("emplacement")
        ):
            self.add_error("emplacement", "Indiquez d'où vient le consommable pour décrémenter le bon stock.")
        return donnees


VictimesFormSet = inlineformset_factory(Rapport, Victime, form=FormulaireVictime, extra=1, can_delete=True, max_num=50)
MaterielsFormSet = inlineformset_factory(
    Rapport, MaterielRapport, form=FormulaireMateriel, extra=1, can_delete=True, max_num=50
)


class FormulaireEvenement(forms.Form):
    categorie = forms.ChoiceField(
        label="Catégorie",
        choices=[c for c in EvenementMainCourante.Categorie.choices if c[0] not in ("passation", "intervention")],
    )
    texte = forms.CharField(label="Événement", widget=forms.Textarea(attrs={"rows": 2}), max_length=2000)
    horodatage = forms.DateTimeField(
        label="Heure de l'événement",
        required=False,
        widget=DateHeureInput(),
        input_formats=["%Y-%m-%dT%H:%M"],
        help_text="Vide : maintenant",
    )
    rectifie = forms.IntegerField(widget=forms.HiddenInput, required=False)


class FormulairePassation(forms.Form):
    points = forms.CharField(
        label="Points à transmettre",
        widget=forms.Textarea(attrs={"rows": 4}),
        max_length=4000,
        help_text="Consignes, suites à donner, événements de la garde.",
    )
    materiel_manquant = forms.CharField(
        label="Matériel manquant ou à réapprovisionner",
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
        max_length=2000,
    )


class FormulaireMotif(forms.Form):
    commentaire = forms.CharField(label="Commentaire", max_length=250, required=False)
