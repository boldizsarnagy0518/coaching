from django import forms

from .models import AthleteMemory


class MemoryForm(forms.ModelForm):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput, required=False, min_value=0)

    def clean_expected_revision(self):
        value = self.cleaned_data["expected_revision"]
        if self.instance.pk and value != self.instance.revision:
            raise forms.ValidationError("A bejegyzés közben megváltozott. Nyisd meg újra.")
        return value

    class Meta:
        model = AthleteMemory
        fields = ["category", "content", "exercise", "reason", "observed_on"]
        widgets = {
            "content": forms.Textarea(attrs={"rows": 3, "maxlength": 300}),
            "observed_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }
