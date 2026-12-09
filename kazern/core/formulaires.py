"""Widgets et mixins de formulaires communs : champs date natifs, cibles tactiles larges."""

from django import forms


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self, attrs=None):
        super().__init__(attrs, format="%Y-%m-%d")


class DateHeureInput(forms.DateTimeInput):
    input_type = "datetime-local"

    def __init__(self, attrs=None):
        super().__init__(attrs, format="%Y-%m-%dT%H:%M")


class FormulaireKazern(forms.ModelForm):
    """Applique les widgets natifs aux champs date et date-heure."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for champ in self.fields.values():
            if isinstance(champ, forms.DateTimeField):
                champ.widget = DateHeureInput()
                champ.input_formats = ["%Y-%m-%dT%H:%M"]
            elif isinstance(champ, forms.DateField):
                champ.widget = DateInput()
