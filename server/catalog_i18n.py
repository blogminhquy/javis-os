"""Bản dịch chữ HIỂN THỊ của kho Kết nối, phủ lên lúc trả cho giao diện (0.67.0).

`system/mcp-catalog.json` viết bằng tiếng Việt và là nguồn gốc. Bản cho thứ tiếng khác nằm
trong `system/mcp-catalog.<mã>.json`, khoá theo id connector, chỉ chứa chữ hiển thị: tên, mô tả,
dòng nhóm, cảnh báo quyền, hướng dẫn, nhãn và placeholder của ô nhập, các bước wizard, nhãn link
cài đặt. Thêm một ngôn ngữ = thêm một file dữ liệu, không sửa mã.

Vì sao là lớp phủ chứ không đổi các trường trong catalog gốc thành map {"vi":…, "en":…}: những
trường đó còn được nhiều chỗ khác đọc dưới dạng chuỗi (mô tả đi vào prompt của model, `category`
làm khoá lọc). Phủ đúng ở MỘT chỗ, lúc dựng bản cho UI (`mcp_catalog.public_catalog`), thì không
chỗ nào khác phải biết là có bản dịch.

Bước và link cài đặt khớp với bản gốc theo VỊ TRÍ. Lệch số lượng (ai đó thêm bước vào bản gốc mà
quên bản dịch) thì bước đó giữ chữ gốc, không bao giờ lệch nghĩa sang bước khác; test
`test_catalog_ban_dich.py` canh chuyện số lượng.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import lang_registry
import localefmt

_THU_MUC = Path(__file__).resolve().parent.parent / "system"
_CACHE: dict = {}   # mã -> (mtime, dữ liệu)


def _doc_lop_phu(ma: str) -> dict:
    p = _THU_MUC / f"mcp-catalog.{ma}.json"
    try:
        mt = p.stat().st_mtime
    except OSError:
        return {}
    cu = _CACHE.get(ma)
    if cu and cu[0] == mt:
        return cu[1]
    try:
        data = (json.loads(p.read_text(encoding="utf-8")) or {}).get("connectors") or {}
    except Exception:
        data = {}   # file dịch hỏng thì hiện chữ gốc, không làm sập trang Ứng dụng
    _CACHE[ma] = (mt, data)
    return data


def lop_phu(ma: str) -> dict:
    """Bản dịch cho ngôn ngữ `ma`. Ngôn ngữ gốc của catalog thì không cần gì. Thứ tiếng chưa có
    file riêng thì dùng của DU_PHONG_GIAO_DIEN, cùng luật suy biến với chữ trên dashboard."""
    ma = lang_registry.chuan_hoa(ma) or lang_registry.MAC_DINH
    if ma == lang_registry.MAC_DINH:
        return {}
    du_phong = ({} if lang_registry.DU_PHONG_GIAO_DIEN == lang_registry.MAC_DINH
                else _doc_lop_phu(lang_registry.DU_PHONG_GIAO_DIEN))
    rieng = _doc_lop_phu(ma)
    if not rieng or rieng is du_phong:
        return du_phong
    # Suy biến THEO TỪNG connector: file tiếng Thái dịch dở thì connector chưa dịch hiện bản
    # tiếng Anh, không rơi thẳng về tiếng Việt gốc.
    return {**du_phong, **rieng}


def _dat(dich: dict, goc: dict, khoa: str) -> None:
    v = dich.get(khoa) if isinstance(dich, dict) else None
    if isinstance(v, str) and v.strip():
        goc[khoa] = v


def phu(muc: list, ma: str | None = None) -> list:
    """Phủ bản dịch lên danh sách connector đã dựng cho UI. Không đụng tới dữ liệu gốc."""
    ban = lop_phu(ma if ma is not None else localefmt.ngon_ngu_giao_dien())
    if not ban:
        return muc
    for c in muc:
        d = ban.get(c.get("id"))
        if not isinstance(d, dict):
            continue
        apply_translation(c, d)
    return muc


def apply_translation(entry: dict, translation: dict) -> None:
    """Copy display text only. Field keys, permissions, URLs and wizard actions belong to the original."""
    for key in ("name", "description", "group_line", "guide", "risk"):
        _dat(translation, entry, key)
    fields = translation.get("fields")
    if isinstance(fields, dict):
        for field in entry.get("fields") or []:
            translated = fields.get(field.get("key"))
            for key in ("label", "placeholder"):
                _dat(translated, field, key)
    steps = entry.get("steps") or []
    translated_steps = translation.get("steps")
    if isinstance(translated_steps, list) and len(steps) == len(translated_steps):
        for step, translated in zip(steps, translated_steps):
            for key in ("text", "link_label"):
                _dat(translated, step, key)
    setup = translation.get("setup")
    links = setup.get("links") if isinstance(setup, dict) else None
    original = entry.get("setup")
    if (isinstance(links, list) and links and isinstance(original, dict)
            and isinstance(original.get("links"), list) and len(links) == len(original["links"])):
        # The setup object is shared with the cached connector, including across users.
        entry["setup"] = copy.deepcopy(original)
        for link, translated in zip(entry["setup"]["links"], links):
            if isinstance(link, dict):
                _dat(translated, link, "label")
