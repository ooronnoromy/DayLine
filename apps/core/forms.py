from django import forms
from django.forms import modelform_factory

from .models import Owned


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self, **kwargs):
        super().__init__(format="%Y-%m-%d", **kwargs)


class TimeInput(forms.TimeInput):
    input_type = "time"

    def __init__(self, **kwargs):
        super().__init__(format="%H:%M", **kwargs)


class DateTimeInput(forms.DateTimeInput):
    input_type = "datetime-local"

    def __init__(self, **kwargs):
        super().__init__(format="%Y-%m-%dT%H:%M", **kwargs)


def style(form):
    """Give every field its look, whichever form it is in."""
    for name, item in form.fields.items():
        widget = item.widget
        if isinstance(widget, forms.CheckboxInput):
            widget.attrs.setdefault("class", "tickbox")
        elif isinstance(widget, (forms.CheckboxSelectMultiple, forms.RadioSelect)):
            widget.attrs.setdefault("class", "tickbox")
        else:
            widget.attrs.setdefault("class", "field")
        if isinstance(widget, forms.Textarea):
            widget.attrs["rows"] = 12 if name in ("code", "body", "documentation") else 3
            if name == "code":
                widget.attrs["class"] += " font-mono"
                widget.attrs["spellcheck"] = "false"


class OwnedForm(forms.ModelForm):
    """A form that can only ever offer and accept the student's own records."""

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.instance.user = user
        for name, item in self.fields.items():
            if isinstance(item, forms.ModelChoiceField):
                self.limit(name, item)
            if isinstance(item, forms.DateTimeField):
                item.widget = DateTimeInput()
            elif isinstance(item, forms.DateField):
                item.widget = DateInput()
            elif isinstance(item, forms.TimeField):
                item.widget = TimeInput()
        style(self)

    def limit(self, name, item):
        model = item.queryset.model
        if not issubclass(model, Owned):
            raise TypeError(f"{name} does not point to a personal record")
        rows = model.objects.mine(self.user)
        chosen = getattr(self.instance, name + "_id", None)
        if chosen:  # keep an archived choice that is already saved
            rows = rows | model.objects.of(self.user).filter(pk=chosen)
        if model is type(self.instance) and self.instance.pk:
            rows = rows.exclude(pk=self.instance.pk)
        item.queryset = rows
        if isinstance(item, forms.ModelMultipleChoiceField):
            item.widget = forms.CheckboxSelectMultiple(choices=item.choices)

    def clean(self):
        data = super().clean()
        parent = data.get("parent")
        seen = {self.instance.pk}
        while parent is not None:  # a page cannot end up inside itself
            if parent.pk in seen:
                raise forms.ValidationError("A page cannot be inside itself.")
            seen.add(parent.pk)
            parent = parent.parent
        # Unique rules include the hidden user field, so Django would skip them.
        try:
            for name, value in data.items():
                if name in self.fields and not isinstance(
                        self.fields[name], forms.ModelMultipleChoiceField):
                    setattr(self.instance, name, value)
            if not self.errors:
                self.instance.validate_constraints()
        except forms.ValidationError:
            raise forms.ValidationError("You already have one like this, or the dates or times "
                                        "are in the wrong order.")
        return data


def form_for(module):
    return modelform_factory(module.model, form=OwnedForm, fields=module.fields)
