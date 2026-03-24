"""
Django management command to test stock status filter
"""
from django.core.management.base import BaseCommand

from apps.inventory.filters import ProductFilter
from apps.inventory.views import ProductViewSet


class Command(BaseCommand):
    help = "Test stock status filter functionality"

    def handle(self, *args, **options):
        """Test stock status filter"""

        self.stdout.write("Testing stock status filter...")

        # Get the base queryset from ProductViewSet
        viewset = ProductViewSet()
        viewset.action = "list"
        base_queryset = viewset.get_queryset()

        self.stdout.write(f"\nTotal products: {base_queryset.count()}")

        # Test filter initialization
        filter_instance = ProductFilter()

        self.stdout.write("\n[OK] ProductFilter initialized successfully")

        # Check that stock_status field exists
        if "stock_status" in filter_instance.filters:
            self.stdout.write("[OK] stock_status filter field exists")
        else:
            self.stdout.write(self.style.ERROR("[ERROR] stock_status filter field NOT found"))
            return

        # Check filter choices
        stock_status_filter = filter_instance.filters["stock_status"]
        choices = stock_status_filter.extra.get("choices", [])

        self.stdout.write(f"\n[OK] Stock status filter has {len(choices)} choices:")
        for choice_value, choice_label in choices:
            self.stdout.write(f"   - {choice_value}: {choice_label}")

        # Test filtering (even with empty database)
        self.stdout.write("\nTesting filter application:")

        test_values = ["out_of_stock", "below_min", "above_max", "normal"]

        for value in test_values:
            try:
                filtered = ProductFilter(
                    {"stock_status": value}, queryset=base_queryset
                ).qs
                count = filtered.count()
                self.stdout.write(f"   [OK] {value}: {count} products")
            except Exception as e:
                self.stdout.write(
                    self.style.ERROR(f"   [ERROR] {value}: Error - {e!s}")
                )

        self.stdout.write(self.style.SUCCESS("\nAll tests completed!"))
