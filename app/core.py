"""Lõi xử lý: chuẩn hóa địa chỉ và đối chiếu địa chỉ cũ sang địa chỉ mới.

Dữ liệu nguồn là data/mapping.json (do scripts/build_mapping.py sinh ra lần đầu,
sau đó được sửa trực tiếp trong app).
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_MAPPING = Path(__file__).resolve().parent.parent / "data" / "mapping.json"

# Tiền tố đơn vị hành chính (đã bỏ dấu), xếp dài trước ngắn để cắt đúng.
ADMIN_PREFIXES = (
    "thi tran", "thi xa", "thanh pho", "huyen", "quan",
    "phuong", "xa", "tinh", "tp", "tt", "p", "x",
)

STATUS_OK = "ok"
STATUS_INFERRED = "inferred"
STATUS_AMBIGUOUS = "ambiguous"
STATUS_WARD_NOT_FOUND = "ward_not_found"
STATUS_PROVINCE_NOT_FOUND = "province_not_found"


def normalize_text(value) -> str:
    """Chữ thường, bỏ dấu tiếng Việt, bỏ ký tự đặc biệt, gộp khoảng trắng."""
    text = str(value or "").strip().casefold().replace("đ", "d")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def strip_admin_prefix(text: str) -> str:
    """Bỏ tiền tố 'Xã', 'Phường', 'Huyện'... khỏi chuỗi đã chuẩn hóa."""
    for prefix in ADMIN_PREFIXES:
        if text == prefix:
            return text
        if text.startswith(prefix + " "):
            return text[len(prefix) + 1:]
    return text


def norm_place(value) -> str:
    """Chuẩn hóa tên địa danh để so khớp (bỏ dấu, bỏ tiền tố hành chính)."""
    return strip_admin_prefix(normalize_text(value))


def split_address(address: str) -> list[str]:
    return [part.strip() for part in str(address or "").split(",") if part.strip()]


@dataclass
class Candidate:
    new_province: str
    new_ward: str
    districts: set[str] = field(default_factory=set)

    def as_dict(self) -> dict:
        return {
            "newProvince": self.new_province,
            "newWard": self.new_ward,
            "districts": sorted(self.districts),
        }


@dataclass
class MatchResult:
    status: str
    old_address: str = ""
    detail: str = ""
    old_ward: str = ""
    old_district: str = ""
    old_province: str = ""
    new_province: str = ""
    new_ward: str = ""
    new_address: str = ""
    candidates: list[Candidate] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "status": self.status,
            "oldAddress": self.old_address,
            "detail": self.detail,
            "oldWard": self.old_ward,
            "oldDistrict": self.old_district,
            "oldProvince": self.old_province,
            "newProvince": self.new_province,
            "newWard": self.new_ward,
            "newAddress": self.new_address,
            "candidates": [c.as_dict() for c in self.candidates],
        }


class AddressMatcher:
    def __init__(self, mapping_path: Path | str = DEFAULT_MAPPING, data: dict | None = None):
        self.mapping_path = Path(mapping_path)
        self.data = data if data is not None else json.loads(self.mapping_path.read_text(encoding="utf-8"))
        self._build_index()

    # ------------------------------------------------------------------ index
    def _build_index(self) -> None:
        self.province_alias: dict[str, set[str]] = {}
        self.ward_index: dict[tuple[str, str], list[Candidate]] = {}
        self.global_index: dict[str, list[Candidate]] = {}
        self.ward_districts: dict[tuple[str, str], set[str]] = {}

        for province in self.data.get("provinces", []):
            new_province = province["name"]
            old_provinces = province.get("mergedFrom", [])
            for old in old_provinces:
                self.province_alias.setdefault(norm_place(old), set()).add(new_province)
            # Tên tỉnh mới cũng có thể là tên tỉnh cũ người dùng đã dùng.
            self.province_alias.setdefault(norm_place(new_province), set()).add(new_province)

            for ward in province.get("wards", []):
                for entry in ward.get("mergedFrom", []):
                    ward_norm = norm_place(entry["name"])
                    if not ward_norm:
                        continue
                    district = norm_place(entry.get("district")) if entry.get("district") else ""
                    candidate = Candidate(new_province, ward["name"])
                    if district:
                        candidate.districts.add(district)
                        self.ward_districts.setdefault(
                            (new_province, ward["name"]), set()
                        ).add(district)
                    for old in old_provinces:
                        self._add_index(self.ward_index, (norm_place(old), ward_norm), candidate)
                    self._add_index(self.global_index, ward_norm, candidate)

        self.district_names = set().union(*self.ward_districts.values()) if self.ward_districts else set()

    def _districts_of(self, candidate: Candidate) -> set[str]:
        return candidate.districts | self.ward_districts.get(
            (candidate.new_province, candidate.new_ward), set()
        )

    @staticmethod
    def _add_index(index: dict, key, candidate: Candidate) -> None:
        bucket = index.setdefault(key, [])
        for existing in bucket:
            if (existing.new_province, existing.new_ward) == (candidate.new_province, candidate.new_ward):
                existing.districts.update(candidate.districts)
                return
        bucket.append(candidate)

    # ------------------------------------------------------------------ match
    def match(self, address: str) -> MatchResult:
        parts = split_address(address)
        result = MatchResult(status=STATUS_WARD_NOT_FOUND, old_address=str(address or ""))
        if len(parts) < 2:
            return result

        result.old_province = parts[-1]
        province_norm = norm_place(parts[-1])
        new_provinces = self.province_alias.get(province_norm, set())

        # Vị trí xã: ưu tiên dạng đủ [chi tiết, xã, huyện, tỉnh] khi địa chỉ có từ 4 phần.
        # Địa chỉ 3 phần thường là [xã, huyện, tỉnh] (không có phần chi tiết), nên
        # vẫn thử vị trí đầu tiên sau cùng.
        if len(parts) == 2:
            positions = (0,)
        elif len(parts) == 3:
            positions = (1, 0)
        else:
            positions = (len(parts) - 3, len(parts) - 2, 0)

        best: tuple[int, int, list[Candidate], str] | None = None
        # Hai lượt: ưu tiên khớp trong phạm vi tỉnh cũ, chỉ dò toàn cục khi không có.
        for allow_global in (False, True):
            for position in positions:
                if allow_global and position == 0 and len(parts) > 2:
                    # Vị trí đầu chỉ là phương án cuối khi địa chỉ có đúng 2 phần.
                    continue
                ward_norm = norm_place(parts[position])
                if not ward_norm:
                    continue
                candidates = list(self.ward_index.get((province_norm, ward_norm), []))
                if not candidates:
                    if not allow_global:
                        continue
                    # Dự phòng: dò toàn cục khi tỉnh cũ bị sai/không có trong danh mục.
                    candidates = list(self.global_index.get(ward_norm, []))
                if not candidates:
                    continue

                district = parts[position + 1] if position + 1 <= len(parts) - 2 else ""
                district_norm = norm_place(district)
                score = 0

                # Ưu tiên các ứng viên có huyện cũ khớp với huyện trong địa chỉ.
                if district_norm:
                    matched = [
                        c for c in candidates
                        if district_norm in self._districts_of(c)
                        or any(district_norm in d or d in district_norm for d in self._districts_of(c))
                    ]
                    if matched:
                        candidates = matched
                        score += 5

                unique = {(c.new_province, c.new_ward) for c in candidates}
                if len(unique) > 1:
                    # Xã mới trùng tên xã cũ là tín hiệu mạnh (vd Bình Minh -> Xã Bình Minh).
                    same_name = [
                        (province, ward) for province, ward in unique
                        if norm_place(ward) == ward_norm
                    ]
                    if len(same_name) == 1:
                        candidates = [
                            c for c in candidates
                            if (c.new_province, c.new_ward) == same_name[0]
                        ]
                        unique = set(same_name)
                if len(unique) == 1:
                    score += 2
                if new_provinces and any(c.new_province in new_provinces for c in candidates):
                    score += 1
                # Xã mới giữ nguyên tên xã cũ là một tín hiệu nhẹ.
                if any(norm_place(c.new_ward) == ward_norm for c in candidates):
                    score += 1
                best = (score, position, candidates, district)
                break
            if best is not None:
                break

        if best is None:
            inferred = self._infer_missing_ward(parts, new_provinces)
            if inferred is not None:
                detail, district, ward, candidate = inferred
                return self._fill(result, STATUS_INFERRED, detail, district, ward, candidate)
            result.status = STATUS_PROVINCE_NOT_FOUND if not new_provinces else STATUS_WARD_NOT_FOUND
            return result

        _, position, candidates, district = best
        unique = {(c.new_province, c.new_ward): c for c in candidates}

        # Khớp được token sát tỉnh trong địa chỉ 4+ phần và token đó cũng là tên
        # huyện: nhiều khả năng đó là huyện, còn xã cũ không có trong danh mục.
        if (
            len(unique) == 1
            and position == len(parts) - 2
            and len(parts) >= 4
            and norm_place(parts[position]) in self.district_names
        ):
            inferred = self._infer_missing_ward(parts, new_provinces)
            if inferred is not None:
                detail, district, ward, candidate = inferred
                return self._fill(result, STATUS_INFERRED, detail, district, ward, candidate)

        if len(unique) == 1:
            candidate = next(iter(unique.values()))
            return self._fill(
                result, STATUS_OK,
                ", ".join(parts[:position]), district, parts[position], candidate,
            )

        result.status = STATUS_AMBIGUOUS
        result.old_ward = parts[position]
        result.old_district = district
        result.detail = ", ".join(parts[:position])
        result.candidates = candidates
        return result

    @staticmethod
    def _fill(result: MatchResult, status: str, detail: str, district: str,
              ward: str, candidate: Candidate) -> MatchResult:
        result.status = status
        result.detail = detail
        result.old_district = district
        result.old_ward = ward
        result.new_province = candidate.new_province
        result.new_ward = candidate.new_ward
        result.candidates = [candidate]
        pieces = [p for p in (detail, candidate.new_ward, candidate.new_province) if p]
        result.new_address = ", ".join(pieces)
        return result

    def _infer_missing_ward(self, parts: list[str], new_provinces: set[str]):
        """Suy luận khi không tìm thấy xã cũ.

        Địa chỉ đủ 4 phần: token áp cuối là huyện cũ -> tìm xã mới trùng tên huyện
        (ví dụ TP Nam Định -> Phường Nam Định). Địa chỉ ngắn hơn: thử tìm xã mới
        trùng tên xã cũ. Trả về (detail, district, ward, candidate) hoặc None.
        """
        if len(parts) < 2:
            return None
        if len(parts) >= 4:
            district, ward = parts[-2], parts[-3]
            detail = ", ".join(parts[:-3])
            target = district
        else:
            district, ward = "", parts[-2]
            detail = ", ".join(parts[:-2])
            target = ward

        target_norm = norm_place(target)
        if not target_norm:
            return None
        matches: list[Candidate] = []
        provinces = new_provinces or {p["name"] for p in self.data.get("provinces", [])}
        for province in self.data.get("provinces", []):
            if province["name"] not in provinces:
                continue
            for ward_node in province.get("wards", []):
                if norm_place(ward_node["name"]) == target_norm:
                    matches.append(Candidate(province["name"], ward_node["name"]))
        unique = {(c.new_province, c.new_ward): c for c in matches}
        if len(unique) != 1:
            return None
        return detail, district, ward, next(iter(unique.values()))

    # ------------------------------------------------------------------ edits
    def find_province(self, name: str) -> dict | None:
        target = norm_place(name)
        for province in self.data.get("provinces", []):
            if norm_place(province["name"]) == target:
                return province
        return None

    def find_ward(self, province: dict, name: str) -> dict | None:
        target = norm_place(name)
        for ward in province.get("wards", []):
            if norm_place(ward["name"]) == target:
                return ward
        return None

    def save(self, path: Path | str | None = None) -> Path:
        target = Path(path) if path else self.mapping_path
        target.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        return target

    def rebuild(self) -> None:
        """Dựng lại chỉ mục sau khi dữ liệu danh mục bị sửa."""
        self._build_index()
