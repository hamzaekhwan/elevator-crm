"""
Django management command to test category movement report generation
"""
import os

from django.core.management.base import BaseCommand

from apps.inventory.report_services import (
    CategoryMovementReportService,
    ExcelCategoryMovementReportGenerator,
)


class Command(BaseCommand):
    help = "Test category movement report generation"

    def handle(self, *args, **options):
        """Test generating category movement report"""

        self.stdout.write("Generating category movement report...")

        # Test 1: Get all category movements (no filters)
        self.stdout.write("\n1. Testing with no filters (all categories, all dates)...")
        report_data = CategoryMovementReportService.get_category_movement_report()

        self.stdout.write(self.style.SUCCESS(f"   Found {len(report_data)} product movements"))

        if report_data:
            self.stdout.write("   Sample data:")
            for i, data in enumerate(report_data[:5]):  # Show first 5
                self.stdout.write(f"      {i+1}. {data.category_name} - {data.product_name}")
                self.stdout.write(
                    f"         IN: {data.quantity_in}, OUT: {data.quantity_out}, NET: {data.net_movement}"
                )

        # Test 2: Generate Excel file
        self.stdout.write("\n2. Generating Excel file...")
        generator = ExcelCategoryMovementReportGenerator()
        excel_bytes = generator.generate(report_data)

        # Save to file
        output_path = "category_movement_report_test.xlsx"
        with open(output_path, "wb") as f:
            f.write(excel_bytes)

        self.stdout.write(self.style.SUCCESS(f"   Excel file saved: {os.path.abspath(output_path)}"))
        self.stdout.write(f"   File size: {len(excel_bytes)} bytes")

        self.stdout.write(self.style.SUCCESS("\nAll tests completed successfully!"))
