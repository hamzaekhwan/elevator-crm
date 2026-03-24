"""
Django management command to test warehouse movements report generation
"""
import os

from django.core.management.base import BaseCommand

from apps.inventory.models import Warehouse
from apps.inventory.report_services import (
    ExcelWarehouseMovementReportGenerator,
    WarehouseMovementReportService,
)


class Command(BaseCommand):
    help = "Test warehouse movements report generation"

    def add_arguments(self, parser):
        parser.add_argument(
            "--warehouse",
            type=int,
            help="Warehouse ID to test (optional, will use first warehouse if not provided)",
        )
        parser.add_argument(
            "--from-date",
            type=str,
            help="Start date filter (YYYY-MM-DD)",
        )
        parser.add_argument(
            "--to-date",
            type=str,
            help="End date filter (YYYY-MM-DD)",
        )

    def handle(self, *args, **options):
        """Test generating warehouse movements report"""

        self.stdout.write("Testing warehouse movements report...")

        # Get warehouse
        warehouse_id = options.get("warehouse")
        if warehouse_id:
            try:
                warehouse = Warehouse.objects.get(id=warehouse_id)
            except Warehouse.DoesNotExist:
                self.stdout.write(
                    self.style.ERROR(f"Warehouse with ID {warehouse_id} not found")
                )
                return
        else:
            warehouse = Warehouse.objects.first()
            if not warehouse:
                self.stdout.write(self.style.ERROR("No warehouses found in database"))
                return
            warehouse_id = warehouse.id

        self.stdout.write(f"\n[INFO] Using warehouse: {warehouse.name} (ID: {warehouse_id})")

        # Get date filters
        from_date = options.get("from_date")
        to_date = options.get("to_date")

        if from_date:
            self.stdout.write(f"[INFO] From date: {from_date}")
        if to_date:
            self.stdout.write(f"[INFO] To date: {to_date}")

        # Test 1: Get report data
        self.stdout.write("\n1. Fetching warehouse movements data...")
        try:
            warehouse_name, report_data = (
                WarehouseMovementReportService.get_warehouse_movements_report(
                    warehouse_id=warehouse_id,
                    from_date=from_date,
                    to_date=to_date,
                )
            )

            self.stdout.write(
                self.style.SUCCESS(
                    f"   [OK] Found {len(report_data)} movements for '{warehouse_name}'"
                )
            )

            if report_data:
                self.stdout.write("\n   Sample movements (first 3):")
                for i, movement in enumerate(report_data[:3], 1):
                    self.stdout.write(f"\n   {i}. {movement.reference_number}")
                    self.stdout.write(f"      Date: {movement.transaction_date}")
                    self.stdout.write(f"      Type: {movement.transaction_type}")
                    self.stdout.write(
                        f"      Direction: {movement.movement_direction}"
                    )
                    self.stdout.write(
                        f"      Counterpart: {movement.counterpart_warehouse}"
                    )
                    self.stdout.write(f"      Items: {len(movement.items)} product(s)")
                    if movement.items:
                        for item in movement.items[:2]:
                            self.stdout.write(
                                f"         • {item.product_name} - {item.quantity} {item.unit_name}"
                            )

                # Count IN/OUT
                in_count = sum(
                    1 for m in report_data if m.movement_direction == "IN"
                )
                out_count = sum(
                    1 for m in report_data if m.movement_direction == "OUT"
                )
                self.stdout.write(f"\n   Summary:")
                self.stdout.write(f"      IN movements: {in_count}")
                self.stdout.write(f"      OUT movements: {out_count}")

        except Exception as e:
            self.stdout.write(self.style.ERROR(f"   [ERROR] Failed to fetch data: {e!s}"))
            return

        # Test 2: Generate Excel file
        self.stdout.write("\n2. Generating Excel file...")
        try:
            generator = ExcelWarehouseMovementReportGenerator()
            excel_bytes = generator.generate(
                warehouse_name=warehouse_name,
                report_data=report_data,
                from_date=from_date,
                to_date=to_date,
            )

            # Save to file
            output_path = f"warehouse_movements_{warehouse_id}_test.xlsx"
            with open(output_path, "wb") as f:
                f.write(excel_bytes)

            self.stdout.write(
                self.style.SUCCESS(
                    f"   [OK] Excel file saved: {os.path.abspath(output_path)}"
                )
            )
            self.stdout.write(f"   File size: {len(excel_bytes):,} bytes")

        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f"   [ERROR] Failed to generate Excel: {e!s}")
            )
            return

        self.stdout.write(self.style.SUCCESS("\n[SUCCESS] All tests completed!"))
