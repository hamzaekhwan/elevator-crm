import re
from typing import ClassVar

from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible
from django.utils.translation import gettext_lazy as _


@deconstructible
class NameValidator:
    pattern: ClassVar[re.Pattern]
    message: ClassVar[str]
    code: ClassVar[str] = _("invalid_name")

    def __call__(self, value: str):
        value = value.strip().replace("  ", " ")
        if not self.pattern.match(value):
            raise ValidationError(self.message, code=self.code)


class ArabicNameValidator(NameValidator):
    pattern: ClassVar[re.Pattern] = re.compile(r"^[\u0621-\u064A\u064B-\u0652\s]+$")
    message: ClassVar[str] = _(
        "Invalid Arabic name, only Arabic letters and spaces are allowed."
    )


class EnglishNameValidator(NameValidator):
    pattern: ClassVar[re.Pattern] = re.compile(r"^[a-zA-Z\s]+$")
    message: ClassVar[str] = _(
        "Invalid English name, only English letters and spaces are allowed."
    )


arabic_name_validator = ArabicNameValidator()
english_name_validator = EnglishNameValidator()
