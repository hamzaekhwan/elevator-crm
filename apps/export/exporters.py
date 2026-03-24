import contextlib
from abc import ABC, abstractmethod
from io import BytesIO

import pandas as pd
import pandas.api.types as pdt

from apps.export.formats import EXCEL_DATETIME_FORMAT


class Exporter(ABC):
    @abstractmethod
    def export(self, data) -> BytesIO:
        pass


class ExcelExporter(Exporter):
    def export(self, data) -> BytesIO:
        df = pd.DataFrame(data)

        # Convert object columns that look like datetimes
        for col in df.select_dtypes(include=["object"]).columns:
            with contextlib.suppress(TypeError, ValueError):
                df[col] = pd.to_datetime(df[col])

        # Make timezone-aware datetimes naive and round to nearest second
        for col in df.columns:
            if pdt.is_datetime64_any_dtype(df[col]):
                if pdt.is_datetime64tz_dtype(df[col]):
                    df[col] = df[col].dt.tz_convert(None)
                df[col] = df[col].dt.round("S")

        output = BytesIO()
        with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
            df.to_excel(writer, index=False, sheet_name="Sheet1")
            workbook = writer.book
            worksheet = writer.sheets["Sheet1"]

            datetime_fmt = workbook.add_format({"num_format": EXCEL_DATETIME_FORMAT})

            for idx, col in enumerate(df.columns):
                if pdt.is_datetime64_any_dtype(df[col]):
                    worksheet.set_column(idx, idx, 25, datetime_fmt)
                else:
                    column_len = max(df[col].astype(str).map(len).max(), len(col))
                    worksheet.set_column(idx, idx, column_len)

        output.seek(0)
        return output
