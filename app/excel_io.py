"""Đọc file danh sách nhân viên (xlsx) và ghi kết quả địa chỉ mới."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.styles import Font

from .core import AddressMatcher, MatchResult, normalize_text

REVIEW_SHEET = "Cần kiểm tra"


@dataclass
class ProcessSummary:
    total: int = 0
    ok: int = 0
    ambiguous: int = 0
    not_found: int = 0
    output_path: Path | None = None
    issues: list[tuple[int, str, MatchResult]] = field(default_factory=list)


def _header_map(sheet) -> tuple[int, dict[str, int]]:
    """Tìm dòng header và vị trí các cột cần dùng."""
    for row_idx, row in enumerate(sheet.iter_rows(min_row=1, max_row=15, values_only=True), start=1):
        headers = {normalize_text(v): i for i, v in enumerate(row) if v is not None}
        if "tinh moi" in headers or "dia chi cu" in headers:
            return row_idx, headers
    return 1, {}


def process_workbook(
    input_path: Path | str,
    matcher: AddressMatcher,
    output_path: Path | str | None = None,
    overwrite: bool = False,
) -> ProcessSummary:
    """Xử lý cả file: điền 3 cột kết quả và thêm sheet các dòng cần kiểm tra."""
    input_path = Path(input_path)
    if output_path is None:
        output_path = input_path.with_name(input_path.stem + " - đã xử lý.xlsx")
    output_path = Path(output_path)
    if overwrite:
        output_path = input_path

    workbook = load_workbook(input_path)
    sheet = workbook.active
    header_row, headers = _header_map(sheet)

    # Cột địa chỉ cũ: cột "Địa chỉ cũ" nằm bên trái cột "Tỉnh mới" (ưu tiên cột phải nhất).
    province_col = headers.get("tinh moi")
    address_candidates = [
        idx for name, idx in headers.items()
        if name == "dia chi cu" and (province_col is None or idx < province_col)
    ]
    address_col = max(address_candidates) if address_candidates else 2

    out_cols = {}
    for key, header in (("province", "Tỉnh mới"), ("ward", "Phường xã mới"), ("address", "địa chỉ mới")):
        out_cols[key] = headers.get(normalize_text(header))
    next_col = max(headers.values(), default=3) + 1
    for key, header in (("province", "Tỉnh mới"), ("ward", "Phường xã mới"), ("address", "Địa chỉ mới")):
        if out_cols[key] is None:
            out_cols[key] = next_col
            sheet.cell(row=header_row, column=next_col + 1, value=header).font = Font(bold=True)
            next_col += 1

    summary = ProcessSummary()
    for row_idx in range(header_row + 1, sheet.max_row + 1):
        address = sheet.cell(row=row_idx, column=address_col + 1).value
        if address is None or not str(address).strip():
            continue
        summary.total += 1
        result = matcher.match(str(address))

        if result.status in ("ok", "inferred"):
            summary.ok += 1
            sheet.cell(row=row_idx, column=out_cols["province"] + 1, value=result.new_province)
            sheet.cell(row=row_idx, column=out_cols["ward"] + 1, value=result.new_ward)
            sheet.cell(row=row_idx, column=out_cols["address"] + 1, value=result.new_address)
            if result.status == "inferred":
                summary.issues.append((row_idx, str(address), result))
        else:
            if result.status == "ambiguous":
                summary.ambiguous += 1
            else:
                summary.not_found += 1
            # Tỉnh mới vẫn có thể xác định được dù xã chưa chắc.
            if result.candidates:
                provinces = {c.new_province for c in result.candidates}
                if len(provinces) == 1:
                    sheet.cell(row=row_idx, column=out_cols["province"] + 1, value=next(iter(provinces)))
            summary.issues.append((row_idx, str(address), result))

    if summary.issues:
        review = workbook.create_sheet(REVIEW_SHEET)
        review.append(["Dòng", "Địa chỉ cũ", "Trạng thái", "Ứng viên (tỉnh mới / xã mới / huyện cũ)"])
        for cell in review[1]:
            cell.font = Font(bold=True)
        for row_idx, address, result in summary.issues:
            candidates = "; ".join(
                f"{c.new_province} / {c.new_ward}"
                + (f" ({', '.join(sorted(c.districts))})" if c.districts else "")
                for c in result.candidates
            )
            review.append([row_idx, address, result.status, candidates])
        review.column_dimensions["B"].width = 60
        review.column_dimensions["D"].width = 70

    workbook.save(output_path)
    summary.output_path = output_path
    return summary
