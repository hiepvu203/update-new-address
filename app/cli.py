"""Giao diện dòng lệnh để thử nhanh không cần mở app.

Ví dụ:
    python -m app.cli match "440 Vũ Hữu Lợi, Cửa Nam, Thành phố Nam Định, Nam Định"
    python -m app.cli process "docs/Địa chỉ cũ.xlsx"
"""
from __future__ import annotations

import argparse
import json

from .core import AddressMatcher
from .excel_io import process_workbook


def main() -> None:
    parser = argparse.ArgumentParser(description="Tool cập nhật địa chỉ HR")
    sub = parser.add_subparsers(dest="command", required=True)

    match_parser = sub.add_parser("match", help="Chuyển một địa chỉ cũ")
    match_parser.add_argument("address")

    process_parser = sub.add_parser("process", help="Xử lý cả file xlsx")
    process_parser.add_argument("file")
    process_parser.add_argument("--overwrite", action="store_true")

    args = parser.parse_args()
    matcher = AddressMatcher()

    if args.command == "match":
        result = matcher.match(args.address)
        print(json.dumps(result.as_dict(), ensure_ascii=False, indent=2))
    elif args.command == "process":
        summary = process_workbook(args.file, matcher, overwrite=args.overwrite)
        print(f"Tổng: {summary.total} | Chuyển được: {summary.ok} | Mơ hồ: {summary.ambiguous} | Không tìm thấy: {summary.not_found}")
        print(f"File kết quả: {summary.output_path}")


if __name__ == "__main__":
    main()
