"""Nhập danh mục địa chỉ từ file xlsx sang data/mapping.json.

Chỉ chạy khi nhập liệu lần đầu (hoặc khi muốn nhập lại từ đầu). Sau đó
data/mapping.json là nguồn dữ liệu chính và được sửa trực tiếp trong app.

Cách chạy:
    python scripts/build_mapping.py
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "docs" / "Danh_Muc_TinhThanh_PhuongXa_CuMoi (1) 2.xlsx"
TARGET = ROOT / "data" / "mapping.json"

DISTRICT_PREFIXES = ("huyện", "quận", "thị xã", "thành phố", "tp.", "tp")


def split_list(value) -> list[str]:
    """Tách chuỗi ngăn cách bằng dấu phẩy thành danh sách."""
    return [p.strip() for p in str(value or "").split(",") if p.strip()]


def clean_name(value) -> str:
    """Bỏ phần chú thích trong ngoặc, chỉ giữ tên đơn vị hành chính."""
    return re.sub(r"\s*\([^)]*\)", "", str(value or "")).strip()


def display_name(value) -> str:
    """Viết hoa chữ cái đầu cho tên hiển thị (dữ liệu gốc có chỗ viết thường)."""
    name = str(value or "").strip()
    return name[:1].upper() + name[1:] if name else name


def district_hint(value) -> str | None:
    """Lấy tên huyện/quận từ chú thích trong ngoặc, nếu có.

    Ví dụ: "Xã Yên Mỹ (huyện Ý Yên)" -> "Ý Yên".
    Các chú thích kiểu "(phần còn lại sau khi sáp nhập vào ...)" bị bỏ qua.
    """
    match = re.search(r"\(([^)]*)\)", str(value or ""))
    if not match:
        return None
    inner = match.group(1).strip()
    low = inner.casefold()
    if low.startswith("phần") or low.startswith("phan"):
        return None
    for prefix in DISTRICT_PREFIXES:
        if low.startswith(prefix + " "):
            return inner[len(prefix):].strip() or None
    return inner or None


def main() -> None:
    workbook = openpyxl.load_workbook(SOURCE, read_only=True, data_only=True)
    sheet = workbook.worksheets[0]

    provinces: list[dict] = []
    by_name: dict[str, dict] = {}
    row_count = 0

    for row in sheet.iter_rows(min_row=5, values_only=True):
        if not row or not row[1] or not row[3]:
            continue
        row_count += 1
        province_name = display_name(row[1])
        old_provinces = [display_name(clean_name(p)) for p in split_list(row[2])]
        ward_name = display_name(row[3])

        merged_wards = []
        for item in split_list(row[4]):
            name = display_name(clean_name(item))
            if not name:
                continue
            merged_wards.append({"name": name, "district": district_hint(item)})

        province = by_name.get(province_name)
        if province is None:
            province = {"name": province_name, "mergedFrom": [], "wards": []}
            by_name[province_name] = province
            provinces.append(province)

        for old_province in old_provinces:
            if old_province not in province["mergedFrom"]:
                province["mergedFrom"].append(old_province)

        ward = next((w for w in province["wards"] if w["name"] == ward_name), None)
        if ward is None:
            ward = {"name": ward_name, "mergedFrom": []}
            province["wards"].append(ward)

        seen = {(w["name"], w["district"]) for w in ward["mergedFrom"]}
        for item in merged_wards:
            key = (item["name"], item["district"])
            if key not in seen:
                ward["mergedFrom"].append(item)
                seen.add(key)

    data = {
        "version": 1,
        "source": {
            "file": SOURCE.name,
            "importedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "rows": row_count,
        },
        "provinces": provinces,
    }

    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    ward_count = sum(len(p["wards"]) for p in provinces)
    pair_count = sum(len(w["mergedFrom"]) for p in provinces for w in p["wards"])
    print(f"Đã ghi {TARGET}")
    print(f"  {len(provinces)} tỉnh/thành, {ward_count} xã/phường mới, {pair_count} cặp xã cũ -> xã mới")


if __name__ == "__main__":
    main()
