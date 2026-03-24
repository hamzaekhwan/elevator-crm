"""
Django management command to generate a sample transaction report
"""
import os

from django.core.management.base import BaseCommand

from apps.inventory.models import Transaction
from apps.inventory.report_services import (
    ExcelTransactionDetailReportGenerator,
    TransactionDetailReportService,
)


class Command(BaseCommand):
    help = "Generate a sample transaction detail report with supplier name"

    def handle(self, *args, **options):
        """Generate a sample transaction report"""

        # Find a transaction of type IN with a supplier
        transaction = (
            Transaction.objects.filter(
                transaction_type=Transaction.TransactionType.IN,
                supplier__isnull=False,
            )
            .select_related("supplier")
            .first()
        )

        if not transaction:
            self.stdout.write(
                self.style.WARNING(
                    "No IN transaction with supplier found. Creating test data..."
                )
            )
            self.stdout.write("Please add a product to warehouse with a supplier first.")
            return

        self.stdout.write(
            self.style.SUCCESS(f"Found transaction: {transaction.reference_number}")
        )
        self.stdout.write(f"  Type: {transaction.get_transaction_type_display()}")
        self.stdout.write(
            f"  Supplier: {transaction.supplier.name if transaction.supplier else 'None'}"
        )
        self.stdout.write(f"  Invoice: {transaction.invoice_number or 'None'}")
        self.stdout.write(f"  Date: {transaction.date}")

        # Generate report data
        self.stdout.write("\nGenerating report data...")
        report_data = TransactionDetailReportService.get_transaction_detail_report(
            transaction_id=transaction.id
        )

        self.stdout.write(self.style.SUCCESS("Report data created"))
        self.stdout.write(f"  - Transaction ID: {report_data.transaction_id}")
        self.stdout.write(f"  - Reference: {report_data.reference_number}")
        self.stdout.write(f"  - Supplier: {report_data.supplier_name}")
        self.stdout.write(f"  - Invoice: {report_data.invoice_number}")
        self.stdout.write(f"  - Items count: {len(report_data.items)}")

        # Generate Excel file
        self.stdout.write("\nGenerating Excel file...")
        generator = ExcelTransactionDetailReportGenerator(report_data)
        excel_bytes = generator.generate()

        # Save to file
        output_path = "transaction_report_sample.xlsx"
        with open(output_path, "wb") as f:
            f.write(excel_bytes)

        self.stdout.write(self.style.SUCCESS("\nReport generated successfully!"))
        self.stdout.write(f"Saved to: {os.path.abspath(output_path)}")
        self.stdout.write(f"File size: {len(excel_bytes)} bytes")
