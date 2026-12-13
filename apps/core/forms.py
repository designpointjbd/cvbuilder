from __future__ import annotations

from django import forms


class BootstrapMixin:
    """Give every widget the right Bootstrap 5 classes and sane attributes.

    Mixed into all project forms so templates stay free of widget plumbing.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for name, field in self.fields.items():
            widget = field.widget
            existing = widget.attrs.get("class", "")

            if isinstance(widget, forms.CheckboxInput):
                css = "form-check-input"
            elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
                css = "form-select"
            elif isinstance(widget, forms.Textarea):
                css = "form-control"
                widget.attrs.setdefault("rows", 4)
            else:
                css = "form-control"

            classes = existing.split()
            if css not in classes:
                widget.attrs["class"] = f"{existing} {css}".strip()

            if isinstance(widget, forms.PasswordInput):
                widget.attrs.setdefault("autocomplete", "new-password")
            if widget.attrs.get("autocomplete") == "off" and name not in {"password"}:
                widget.attrs.pop("autocomplete", None)

    def _post_clean(self):
        super()._post_clean()
        # Mark invalid fields so Bootstrap renders red borders.
        for name in self.errors:
            if name in self.fields:
                widget = self.fields[name].widget
                classes = widget.attrs.get("class", "")
                if "is-invalid" not in classes:
                    widget.attrs["class"] = f"{classes} is-invalid".strip()
