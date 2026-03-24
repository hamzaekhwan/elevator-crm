from apps.core.selectors.base import BaseSelector
from apps.purchasing.models import Supplier


class SupplierSelector(BaseSelector[Supplier]):
    model_class = Supplier
