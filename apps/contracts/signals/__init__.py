from django.db.models.signals import Signal


contract_status_changed = Signal(use_caching=True)
