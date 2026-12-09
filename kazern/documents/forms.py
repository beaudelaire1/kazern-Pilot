"""Formulaires : rédaction guidée (champs propres au type), diffusion, charte du centre."""

from datetime import date, datetime

from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from kazern.core.charte import contraste
from kazern.personnel.models import Agent

from .models import Charte, DocumentCIS
from .nettoyage import est_vide, nettoyer
from .types import ROLES_LECTEURS, TypeDocument


def _champ_formulaire(champ) -> forms.Field:
    options = {"label": champ.libelle, "required": champ.obligatoire, "help_text": champ.aide}
    if champ.nature == "date":
        return forms.DateField(widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"), **options)
    if champ.nature == "dateheure":
        return forms.DateTimeField(
            widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"), **options
        )
    if champ.nature == "long":
        return forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), max_length=2000, **options)
    return forms.CharField(max_length=250, **options)


def _vers_json(valeur):
    if isinstance(valeur, datetime):
        return (
            timezone.localtime(valeur).strftime("%Y-%m-%dT%H:%M")
            if timezone.is_aware(valeur)
            else valeur.strftime("%Y-%m-%dT%H:%M")
        )
    if isinstance(valeur, date):
        return valeur.isoformat()
    return valeur or ""


class FormulaireDocument(forms.ModelForm):
    """Champs communs, puis ceux du type (préfixés « c_ »), puis le texte riche prérempli par la trame."""

    class Meta:
        model = DocumentCIS
        fields = ["objet", "date_document", "agent_concerne", "signataire", "qualite_signataire", "corps"]
        widgets = {
            "date_document": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "corps": forms.Textarea(attrs={"rows": 14, "data-editeur": ""}),
        }

    def __init__(self, *args, definition: TypeDocument, cis, **kwargs):
        super().__init__(*args, **kwargs)
        self.definition = definition
        self.cis = cis
        jour = timezone.localdate()
        if definition.nominatif:
            self.fields["agent_concerne"].queryset = (
                Agent.objects.filter(
                    Q(affectations__fin__isnull=True) | Q(affectations__fin__gte=jour),
                    affectations__cis=cis,
                    affectations__debut__lte=jour,
                )
                .select_related("grade")
                .distinct()
                .order_by("nom", "prenom")
            )
            self.fields["agent_concerne"].label = "Agent concerné"
            self.fields["agent_concerne"].help_text = "Il reçoit le document et doit en accuser la lecture."
            self.fields["agent_concerne"].label_from_instance = lambda a: f"{a.nom.upper()} {a.prenom} ({a.matricule})"
        else:
            del self.fields["agent_concerne"]
        for champ in definition.champs:
            cle = f"c_{champ.cle}"
            self.fields[cle] = _champ_formulaire(champ)
            if self.instance.pk and champ.cle in self.instance.champs:
                self.initial[cle] = self.instance.champs[champ.cle]
        if not definition.confidentiel:
            self.fields["roles_lecteurs"] = forms.MultipleChoiceField(
                label="Lisible aussi par",
                choices=ROLES_LECTEURS,
                required=False,
                widget=forms.CheckboxSelectMultiple,
                help_text="En plus des destinataires, une fois diffusé. Sans accusé de lecture.",
                initial=list(self.instance.roles_lecteurs) if self.instance.pk else list(definition.lecteurs),
            )
        self.fields["corps"].label = "Texte"
        self.fields[
            "corps"
        ].help_text = "La trame proposée se complète ou se remplace. Gras, italique, listes et titres."
        self.fields["objet"].widget.attrs["placeholder"] = "Objet du document, en une ligne"
        # Ordre : l'essentiel, les champs du type, le texte, la signature, la diffusion.
        ordre = ["objet", "date_document", "agent_concerne"]
        ordre += [f"c_{c.cle}" for c in definition.champs]
        ordre += ["corps", "signataire", "qualite_signataire", "roles_lecteurs"]
        self.order_fields(ordre)

    def clean_corps(self):
        corps = nettoyer(self.cleaned_data.get("corps", ""))
        if est_vide(corps):
            raise ValidationError("Le texte du document est vide.")
        return corps

    def save(self, commit=True):
        document = super().save(commit=False)
        document.type = self.definition.cle
        document.cis = self.cis
        document.champs = {c.cle: _vers_json(self.cleaned_data.get(f"c_{c.cle}")) for c in self.definition.champs}
        if "roles_lecteurs" in self.fields:
            document.roles_lecteurs = list(self.cleaned_data.get("roles_lecteurs") or [])
        if commit:
            document.save()
        return document


class FormulaireDiffusion(forms.Form):
    groupes = forms.MultipleChoiceField(
        label="Groupes", required=False, widget=forms.CheckboxSelectMultiple, choices=()
    )
    personnes = forms.MultipleChoiceField(
        label="Personnes", required=False, widget=forms.CheckboxSelectMultiple, choices=()
    )

    def __init__(self, *args, groupes, personnes, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["groupes"].choices = groupes
        self.fields["personnes"].choices = personnes


class FormulaireCharte(forms.ModelForm):
    fichier_logo_pompiers = forms.ImageField(
        label="Logo des sapeurs-pompiers (SDIS)",
        required=False,
        help_text="PNG ou JPEG, 2 Mo au plus. En haut à gauche.",
    )
    retirer_logo_pompiers = forms.BooleanField(label="Retirer ce logo", required=False)
    fichier_logo_cis = forms.ImageField(
        label="Logo du centre", required=False, help_text="PNG ou JPEG, 2 Mo au plus. En haut à droite."
    )
    retirer_logo_cis = forms.BooleanField(label="Retirer ce logo", required=False)

    class Meta:
        model = Charte
        fields = ["intitule", "adresse", "telephone", "courriel", "ville", "pied_de_page", "couleur"]
        widgets = {
            "adresse": forms.Textarea(attrs={"rows": 3}),
            "couleur": forms.TextInput(attrs={"type": "color"}),
        }

    def clean_couleur(self):
        couleur = self.cleaned_data["couleur"].upper()
        if contraste("#FFFFFF", couleur) < 4.5:
            raise ValidationError(
                "Couleur trop claire : le texte blanc posé dessus ne serait pas lisible (contraste < 4,5)."
            )
        return couleur
