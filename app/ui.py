"""Giao diện desktop (Tkinter) cho tool cập nhật địa chỉ HR."""
from __future__ import annotations

import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .core import (
    STATUS_AMBIGUOUS,
    STATUS_INFERRED,
    STATUS_OK,
    AddressMatcher,
    normalize_text,
)
from .excel_io import process_workbook

PAGE_SIZE = 50
ALL_PROVINCES = "Tất cả"


class AddressApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Cập nhật địa chỉ HR")
        self.geometry("1180x740")
        self.minsize(980, 620)

        self.matcher = AddressMatcher()
        self.catalog_rows: list[dict] = []
        self.filtered_rows: list[dict] = []
        self.page = 0
        self.dirty = False

        self._build_ui()
        self._reload_catalog(reset_page=True)

    # ------------------------------------------------------------------ dựng UI
    def _build_ui(self) -> None:
        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=10, pady=10)

        self.bulk_tab = ttk.Frame(notebook, padding=12)
        self.single_tab = ttk.Frame(notebook, padding=12)
        self.catalog_tab = ttk.Frame(notebook, padding=12)
        notebook.add(self.bulk_tab, text="Xử lý hàng loạt")
        notebook.add(self.single_tab, text="Xử lý đơn lẻ")
        notebook.add(self.catalog_tab, text="Danh mục địa chỉ")

        self._build_bulk_tab()
        self._build_single_tab()
        self._build_catalog_tab()

    # ------------------------------------------------------------ tab hàng loạt
    def _build_bulk_tab(self) -> None:
        frame = self.bulk_tab
        frame.columnconfigure(1, weight=1)

        ttk.Label(frame, text="File danh sách nhân viên (.xlsx):").grid(row=0, column=0, sticky="w")
        self.bulk_path = tk.StringVar()
        ttk.Entry(frame, textvariable=self.bulk_path, state="readonly").grid(
            row=0, column=1, sticky="ew", padx=8
        )
        ttk.Button(frame, text="Chọn file...", command=self._choose_bulk_file).grid(row=0, column=2)

        self.overwrite_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            frame,
            text="Ghi đè file gốc (mặc định tạo file mới '... - đã xử lý.xlsx')",
            variable=self.overwrite_var,
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(8, 8))

        ttk.Button(frame, text="Xử lý", command=self._run_bulk).grid(row=2, column=0, sticky="w")

        ttk.Label(frame, text="Kết quả:").grid(row=3, column=0, sticky="w", pady=(12, 4))
        self.bulk_log = tk.Text(frame, height=22, wrap="word", state="disabled", font=("Segoe UI", 10))
        self.bulk_log.grid(row=4, column=0, columnspan=3, sticky="nsew")
        frame.rowconfigure(4, weight=1)

    def _choose_bulk_file(self) -> None:
        path = filedialog.askopenfilename(
            title="Chọn file danh sách nhân viên",
            filetypes=[("Excel", "*.xlsx"), ("Tất cả", "*.*")],
            initialdir=str(Path.cwd() / "docs"),
        )
        if path:
            self.bulk_path.set(path)

    def _log_bulk(self, text: str) -> None:
        self.bulk_log.configure(state="normal")
        self.bulk_log.insert("end", text + "\n")
        self.bulk_log.see("end")
        self.bulk_log.configure(state="disabled")

    def _run_bulk(self) -> None:
        path = self.bulk_path.get()
        if not path:
            messagebox.showinfo("Thiếu file", "Hãy chọn file danh sách nhân viên trước.")
            return
        self._log_bulk(f"Đang xử lý: {path}")
        try:
            summary = process_workbook(path, self.matcher, overwrite=self.overwrite_var.get())
        except Exception as exc:  # noqa: BLE001 - hiển thị lỗi cho người dùng
            self._log_bulk(f"LỖI: {exc}")
            messagebox.showerror("Xử lý thất bại", str(exc))
            return

        self._log_bulk(f"Tổng số dòng có địa chỉ: {summary.total}")
        self._log_bulk(f"  Chuyển được:      {summary.ok}")
        self._log_bulk(f"  Mơ hồ:            {summary.ambiguous}")
        self._log_bulk(f"  Không tìm thấy:   {summary.not_found}")
        if summary.issues:
            self._log_bulk(f"  Chi tiết các dòng cần kiểm tra: xem sheet '{'Cần kiểm tra'}' trong file kết quả.")
        self._log_bulk(f"Đã ghi: {summary.output_path}")

        if summary.output_path and messagebox.askyesno(
            "Xong", f"Đã xử lý xong.\n\nMở file kết quả?\n{summary.output_path}"
        ):
            os.startfile(summary.output_path)  # type: ignore[attr-defined]

    # -------------------------------------------------------------- tab đơn lẻ
    def _build_single_tab(self) -> None:
        frame = self.single_tab
        frame.columnconfigure(0, weight=1)

        ttk.Label(frame, text="Địa chỉ cũ (các thành phần cách nhau bằng dấu phẩy):").grid(
            row=0, column=0, sticky="w"
        )
        self.single_input = tk.StringVar()
        entry = ttk.Entry(frame, textvariable=self.single_input, font=("Segoe UI", 11))
        entry.grid(row=1, column=0, sticky="ew", pady=(4, 8))
        entry.bind("<Return>", lambda _event: self._run_single())

        ttk.Button(frame, text="Chuyển đổi", command=self._run_single).grid(row=2, column=0, sticky="w")

        result_box = ttk.LabelFrame(frame, text="Kết quả", padding=10)
        result_box.grid(row=3, column=0, sticky="ew", pady=(12, 8))
        result_box.columnconfigure(1, weight=1)

        self.single_values = {}
        for row, (key, label) in enumerate(
            (("province", "Tỉnh mới:"), ("ward", "Xã/phường mới:"), ("address", "Địa chỉ mới:"))
        ):
            ttk.Label(result_box, text=label).grid(row=row, column=0, sticky="w")
            value = tk.StringVar(value="")
            ttk.Label(result_box, textvariable=value, font=("Segoe UI", 11, "bold")).grid(
                row=row, column=1, sticky="w", padx=8
            )
            self.single_values[key] = value

        ttk.Label(frame, text="Ứng viên (khi mơ hồ):").grid(row=4, column=0, sticky="w")
        self.single_candidates = tk.Listbox(frame, height=6, font=("Segoe UI", 10))
        self.single_candidates.grid(row=5, column=0, sticky="nsew", pady=(4, 0))
        frame.rowconfigure(5, weight=1)

    def _run_single(self) -> None:
        address = self.single_input.get().strip()
        if not address:
            return
        result = self.matcher.match(address)
        self.single_values["province"].set(result.new_province or "")
        self.single_values["ward"].set(result.new_ward or "")
        self.single_values["address"].set(result.new_address or "")
        self.single_candidates.delete(0, "end")
        for candidate in result.candidates:
            hint = f" ({', '.join(sorted(candidate.districts))})" if candidate.districts else ""
            self.single_candidates.insert(
                "end", f"{candidate.new_province} / {candidate.new_ward}{hint}"
            )
        if result.status == STATUS_OK:
            self.single_candidates.insert("end", "Khớp chính xác.")
        elif result.status == STATUS_INFERRED:
            self.single_candidates.insert("end", "Suy luận theo huyện/thành phố cũ - nên kiểm tra lại.")
        elif result.status == STATUS_AMBIGUOUS:
            self.single_candidates.insert("end", "Mơ hồ - chọn một ứng viên ở trên để đối chiếu.")
        else:
            self.single_candidates.insert("end", "Không tìm thấy xã/phường cũ trong danh mục.")

    # ------------------------------------------------------------- tab danh mục
    def _build_catalog_tab(self) -> None:
        frame = self.catalog_tab
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(3, weight=1)

        ttk.Label(frame, text="Tìm:").grid(row=0, column=0, sticky="w")
        self.search_var = tk.StringVar()
        search = ttk.Entry(frame, textvariable=self.search_var)
        search.grid(row=0, column=1, sticky="ew", padx=(4, 12))
        search.bind("<KeyRelease>", lambda _event: self._reload_catalog(reset_page=True))

        ttk.Label(frame, text="Tỉnh mới:").grid(row=0, column=2, sticky="w")
        self.province_filter = tk.StringVar(value=ALL_PROVINCES)
        self.province_combo = ttk.Combobox(
            frame, textvariable=self.province_filter, state="readonly", width=24
        )
        self.province_combo.grid(row=0, column=3, sticky="w", padx=4)
        self.province_combo.bind("<<ComboboxSelected>>", lambda _event: self._reload_catalog(reset_page=True))

        columns = ("province", "ward", "old", "district")
        self.tree = ttk.Treeview(frame, columns=columns, show="headings", selectmode="browse")
        for key, title, width in (
            ("province", "Tỉnh/thành mới", 180),
            ("ward", "Xã/phường mới", 240),
            ("old", "Xã/phường cũ", 240),
            ("district", "Huyện/quận cũ (gợi ý)", 180),
        ):
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, anchor="w")
        self.tree.grid(row=3, column=0, columnspan=6, sticky="nsew", pady=(8, 4))
        self.tree.bind("<Double-1>", lambda _event: self._edit_selected())

        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        scroll.grid(row=3, column=6, sticky="ns", pady=(8, 4))
        self.tree.configure(yscrollcommand=scroll.set)

        pagination = ttk.Frame(frame)
        pagination.grid(row=4, column=0, columnspan=4, sticky="w")
        ttk.Button(pagination, text="◀", width=3, command=self._prev_page).pack(side="left")
        self.page_label = ttk.Label(pagination, text="")
        self.page_label.pack(side="left", padx=8)
        ttk.Button(pagination, text="▶", width=3, command=self._next_page).pack(side="left")

        actions = ttk.Frame(frame)
        actions.grid(row=4, column=4, columnspan=3, sticky="e")
        ttk.Button(actions, text="Thêm dòng", command=self._add_row).pack(side="left", padx=4)
        ttk.Button(actions, text="Sửa", command=self._edit_selected).pack(side="left", padx=4)
        ttk.Button(actions, text="Xóa", command=self._delete_selected).pack(side="left", padx=4)
        ttk.Button(actions, text="Lưu JSON", command=self._save_json).pack(side="left", padx=4)

    def _flatten_rows(self) -> list[dict]:
        rows = []
        for province in self.matcher.data.get("provinces", []):
            for ward in province.get("wards", []):
                for entry in ward.get("mergedFrom", []):
                    rows.append({
                        "province": province["name"],
                        "ward": ward["name"],
                        "old": entry["name"],
                        "district": entry.get("district") or "",
                    })
        return rows

    def _reload_catalog(self, reset_page: bool = False) -> None:
        if reset_page:
            self.page = 0
        self.catalog_rows = self._flatten_rows()

        provinces = sorted({row["province"] for row in self.catalog_rows})
        self.province_combo.configure(values=[ALL_PROVINCES] + provinces)

        query = normalize_text(self.search_var.get())
        province = self.province_filter.get()
        rows = self.catalog_rows
        if province and province != ALL_PROVINCES:
            rows = [row for row in rows if row["province"] == province]
        if query:
            rows = [
                row for row in rows
                if query in normalize_text(" ".join(row.values()))
            ]
        self.filtered_rows = rows

        max_page = max(0, (len(rows) - 1) // PAGE_SIZE)
        self.page = min(self.page, max_page)

        self.tree.delete(*self.tree.get_children())
        start = self.page * PAGE_SIZE
        for row in rows[start:start + PAGE_SIZE]:
            self.tree.insert(
                "", "end", values=(row["province"], row["ward"], row["old"], row["district"])
            )
        self.page_label.configure(text=f"Trang {self.page + 1}/{max_page + 1} · {len(rows)} dòng")

    def _prev_page(self) -> None:
        if self.page > 0:
            self.page -= 1
            self._reload_catalog()

    def _next_page(self) -> None:
        max_page = max(0, (len(self.filtered_rows) - 1) // PAGE_SIZE)
        if self.page < max_page:
            self.page += 1
            self._reload_catalog()

    def _selected_row(self) -> dict | None:
        selection = self.tree.selection()
        if not selection:
            return None
        values = self.tree.item(selection[0], "values")
        return {"province": values[0], "ward": values[1], "old": values[2], "district": values[3]}

    def _add_row(self) -> None:
        self._row_dialog(None)

    def _edit_selected(self) -> None:
        row = self._selected_row()
        if row is None:
            messagebox.showinfo("Chưa chọn dòng", "Hãy chọn một dòng trong bảng trước.")
            return
        self._row_dialog(row)

    def _row_dialog(self, original: dict | None) -> None:
        dialog = tk.Toplevel(self)
        dialog.title("Sửa dòng" if original else "Thêm dòng")
        dialog.transient(self)
        dialog.grab_set()
        dialog.resizable(False, False)

        fields = {}
        labels = (
            ("province", "Tỉnh/thành mới"),
            ("ward", "Xã/phường mới"),
            ("old", "Xã/phường cũ"),
            ("district", "Huyện/quận cũ (gợi ý, có thể để trống)"),
        )
        for idx, (key, label) in enumerate(labels):
            ttk.Label(dialog, text=label).grid(row=idx, column=0, sticky="w", padx=10, pady=(10 if idx == 0 else 4, 0))
            value = original[key] if original else ""
            var = tk.StringVar(value=value)
            ttk.Entry(dialog, textvariable=var, width=46).grid(
                row=idx, column=1, sticky="ew", padx=10, pady=(10 if idx == 0 else 4, 0)
            )
            fields[key] = var

        buttons = ttk.Frame(dialog)
        buttons.grid(row=len(labels), column=0, columnspan=2, sticky="e", pady=10, padx=10)

        def on_ok() -> None:
            new = {key: var.get().strip() for key, var in fields.items()}
            if not (new["province"] and new["ward"] and new["old"]):
                messagebox.showwarning("Thiếu thông tin", "Tỉnh mới, xã/phường mới và xã/phường cũ là bắt buộc.")
                return
            if original:
                self._apply_edit(original, new)
            else:
                self._apply_add(new)
            dialog.destroy()

        ttk.Button(buttons, text="Hủy", command=dialog.destroy).pack(side="right", padx=4)
        ttk.Button(buttons, text="Lưu", command=on_ok).pack(side="right")

    # ------------------------------------------------------------ sửa dữ liệu
    def _find_province(self, name: str) -> dict | None:
        return next((p for p in self.matcher.data["provinces"] if p["name"] == name), None)

    def _find_ward(self, province: dict, name: str) -> dict | None:
        return next((w for w in province["wards"] if w["name"] == name), None)

    def _apply_add(self, new: dict) -> None:
        province = self._find_province(new["province"])
        if province is None:
            province = {"name": new["province"], "mergedFrom": [], "wards": []}
            self.matcher.data["provinces"].append(province)
        ward = self._find_ward(province, new["ward"])
        if ward is None:
            ward = {"name": new["ward"], "mergedFrom": []}
            province["wards"].append(ward)
        district = new["district"] or None
        if not any(e["name"] == new["old"] and (e.get("district") or None) == district for e in ward["mergedFrom"]):
            ward["mergedFrom"].append({"name": new["old"], "district": district})
        self._after_edit()

    def _apply_edit(self, original: dict, new: dict) -> None:
        province = self._find_province(original["province"])
        if province is None:
            return

        # Đổi tên tỉnh: đổi cho toàn bộ cây, gộp nếu tên mới đã tồn tại.
        if new["province"] != province["name"]:
            target = self._find_province(new["province"])
            if target is not None and target is not province:
                for ward in province["wards"]:
                    existing = self._find_ward(target, ward["name"])
                    if existing:
                        existing["mergedFrom"].extend(ward["mergedFrom"])
                    else:
                        target["wards"].append(ward)
                for old in province["mergedFrom"]:
                    if old not in target["mergedFrom"]:
                        target["mergedFrom"].append(old)
                self.matcher.data["provinces"].remove(province)
                province = target
            else:
                province["name"] = new["province"]

        ward = self._find_ward(province, original["ward"])
        if ward is None:
            return

        # Đổi tên xã/phường: đổi cho toàn bộ xã, gộp nếu tên mới đã tồn tại.
        if new["ward"] != ward["name"]:
            target = self._find_ward(province, new["ward"])
            if target is not None and target is not ward:
                target["mergedFrom"].extend(ward["mergedFrom"])
                province["wards"].remove(ward)
                ward = target
            else:
                ward["name"] = new["ward"]

        district = new["district"] or None
        entry = next(
            (
                e for e in ward["mergedFrom"]
                if e["name"] == original["old"] and (e.get("district") or None) == (original["district"] or None)
            ),
            None,
        )
        if entry is None:
            return
        entry["name"] = new["old"]
        entry["district"] = district

        seen = set()
        deduped = []
        for e in ward["mergedFrom"]:
            key = (e["name"], e.get("district") or "")
            if key in seen:
                continue
            seen.add(key)
            deduped.append(e)
        ward["mergedFrom"] = deduped
        self._after_edit()

    def _delete_selected(self) -> None:
        row = self._selected_row()
        if row is None:
            messagebox.showinfo("Chưa chọn dòng", "Hãy chọn một dòng trong bảng trước.")
            return
        if not messagebox.askyesno("Xóa", f"Xóa dòng?\n{row['ward']} ← {row['old']}"):
            return
        province = self._find_province(row["province"])
        if province is None:
            return
        ward = self._find_ward(province, row["ward"])
        if ward is None:
            return
        ward["mergedFrom"] = [
            e for e in ward["mergedFrom"]
            if not (e["name"] == row["old"] and (e.get("district") or "") == row["district"])
        ]
        if not ward["mergedFrom"]:
            province["wards"].remove(ward)
        self._after_edit()

    def _after_edit(self) -> None:
        self.matcher.rebuild()
        self.dirty = True
        self.title("Cập nhật địa chỉ HR *")
        self._reload_catalog()

    def _save_json(self) -> None:
        self.matcher.save()
        self.dirty = False
        self.title("Cập nhật địa chỉ HR")
        messagebox.showinfo("Đã lưu", f"Đã lưu danh mục vào:\n{self.matcher.mapping_path}")

    def destroy(self) -> None:
        if self.dirty and not messagebox.askyesno(
            "Chưa lưu", "Danh mục có thay đổi chưa lưu. Thoát và bỏ thay đổi?"
        ):
            return
        super().destroy()


def run() -> None:
    app = AddressApp()
    app.mainloop()
