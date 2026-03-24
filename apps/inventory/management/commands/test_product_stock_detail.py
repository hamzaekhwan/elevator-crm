"""
Django management command to test product stock detail report generation
"""
import os

from django.core.management.base import BaseCommand

from apps.inventory.report_services import (
    ExcelProductStockDetailReportGenerator,
    ProductStockDetailReportService,
)


class Command(BaseCommand):
    help = "Test product stock detail report generation"

    def handle(self, *args, **options):
        """Test generating product stock detail report"""

        self.stdout.write("Generating product stock detail report...")

        # Test 1: Get all product stock details (no filters)
        self.stdout.write("\n1. Testing with no filters (all products, all dates)...")
        report_data = ProductStockDetailReportService.get_product_stock_detail_report()

        self.stdout.write(self.style.SUCCESS(f"   Found {len(report_data)} products"))

        if report_data:
            self.stdout.write("   Sample data:")
            for i, data in enumerate(report_data[:3]):  # Show first 3
                self.stdout.write(f"      {i+1}. {data.product_name} ({data.product_code})")
                self.stdout.write(f"         Category: {data.category_name}")
                self.stdout.write(f"         Current Stock: {data.current_stock} {data.unit_name}")
                if data.warehouse_name:
                    self.stdout.write(f"         Warehouse: {data.warehouse_name}")
                self.stdout.write(f"         Total Transactions: {len(data.transactions)}")

        # Test 2: Generate Excel file
        self.stdout.write("\n2. Generating Excel file...")
        generator = ExcelProductStockDetailReportGenerator()
        excel_bytes = generator.generate(report_data)

        # Save to file
        output_path = "product_stock_detail_report_test.xlsx"
        with open(output_path, "wb") as f:
            f.write(excel_bytes)

        self.stdout.write(self.style.SUCCESS(f"   Excel file saved: {os.path.abspath(output_path)}"))
        self.stdout.write(f"   File size: {len(excel_bytes)} bytes")

        self.stdout.write(self.style.SUCCESS("\nAll tests completed successfully!"))
