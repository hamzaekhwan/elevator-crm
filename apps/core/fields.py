from django.db import models, transaction


class AutoReferenceField(models.CharField):
    def __init__(self, prefix="REF", *args, **kwargs):
        self.prefix = prefix
        kwargs["max_length"] = kwargs.get("max_length", 50)
        kwargs["unique"] = True
        kwargs["editable"] = False
        kwargs["blank"] = True
        self.use_sequence_table = kwargs.pop("use_sequence_table", False)
        super().__init__(*args, **kwargs)

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        kwargs["prefix"] = self.prefix
        return name, path, args, kwargs

    def pre_save(self, model_instance, add):
        if add and not getattr(model_instance, self.attname):
            value = self.generate_reference(model_instance)
            setattr(model_instance, self.attname, value)
            return value
        return super().pre_save(model_instance, add)

    def generate_reference(self, instance):
        from django.db.models import F

        with transaction.atomic():
            if self.use_sequence_table:
                from .models import ReferenceSequence

                sequence_type = f"{instance._meta.app_label}.{instance._meta.model_name}.{self.attname}"

                sequence, created = (
                    ReferenceSequence.objects.select_for_update().get_or_create(
                        sequence_type=sequence_type, defaults={"last_number": 0}
                    )
                )

                sequence.last_number = F("last_number") + 1
                sequence.save()
                sequence.refresh_from_db()

                new_number = sequence.last_number
            else:
                import re

                model_class = instance.__class__

                last_instance = (
                    model_class.objects.select_for_update()
                    .filter(**{f"{self.attname}__startswith": f"{self.prefix}-"})
                    .order_by(f"-{self.attname}")
                    .first()
                )

                last_number = 0
                if last_instance:
                    last_ref = getattr(last_instance, self.attname)
                    match = re.search(r"-(\d+)$", last_ref)
                    if match:
                        last_number = int(match.group(1))

                new_number = last_number + 1

            return f"{self.prefix}-{new_number:03d}"
