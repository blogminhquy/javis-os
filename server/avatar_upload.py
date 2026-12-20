"""Ảnh đại diện tự tải lên cho trợ lý và nhóm làm việc (0.176.0).

Chủ repo 16/10/2026: "ngoài avatar mặc định của Javis thêm một lựa chọn để tải avatar của họ lên, ở cả agent và nhóm".
Hình Javis (hình dáng, màu, mắt trong agent_avatar.py) vẫn là mặc định; ảnh tải lên chỉ là một lựa chọn thêm, xoá đi là
trở về đúng hình Javis cũ.

Cách lưu:
  - Một kho chung `STATE_DIR/avatars/`, tên file là băm nội dung (20 ký tự hex) + đuôi theo loại ảnh thật. Cùng một ảnh
    tải hai lần là một file; file không bao giờ bị ghi đè nên trình duyệt giữ được lâu (immutable).
  - File trợ lý chỉ ghi TÊN ảnh (`avatar.image` trong frontmatter), nhóm ghi tên ảnh ở cột `avatar_image`. Không ai ghi
    đường dẫn: tên đi qua `hop_le` trước khi chạm ổ đĩa, nên một tên lạ trong frontmatter không mở được file nào khác.
  - Chỉ nhận PNG, JPEG, WEBP, GIF, nhận diện bằng mấy byte đầu chứ không tin đuôi tên file hay Content-Type. Không nhận
    SVG: SVG là tài liệu có thể chạy script.
  - Trình duyệt đã cắt vuông và thu về 256px trước khi gửi (agent-avatar.js), nên trần dung lượng ở đây chỉ là chốt an toàn.
  - Large copy (2026-12-05): the browser also sends the whole picture, uncropped, at most 2048px on its long side and
    re-encoded (so no EXIF location). It lives in `avatars/full/` under the avatar's own hash, for the zoom view in
    the settings panel. Optional: avatars uploaded before have none, and the avatar itself never depends on it.
"""
import hashlib
import os
import re
import tempfile
from pathlib import Path

from config import STATE_DIR

DIR = Path(STATE_DIR) / "avatars"
MAX_BYTES = 2 * 1024 * 1024
FULL_DIR = DIR / "full"
FULL_MAX_BYTES = 8 * 1024 * 1024
_FULL_EXTS = ("webp", "jpg", "png", "gif")
_TEN = re.compile(r"[0-9a-f]{20}\.(png|jpg|webp|gif)")


def loai_anh(data: bytes) -> str:
    """Đuôi file theo nội dung thật, "" khi không phải ảnh nhận được."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return ""


def well_formed(name) -> bool:
    """A name of the form this store gives, without checking the file is still there (reads a record off the disk)."""
    return isinstance(name, str) and bool(_TEN.fullmatch(name))


def hop_le(name) -> bool:
    """Tên ảnh đúng dạng do chính kho này đặt VÀ file còn trên đĩa."""
    return isinstance(name, str) and bool(_TEN.fullmatch(name)) and (DIR / name).is_file()


def duong_dan(name):
    return DIR / name if hop_le(name) else None


def luu(data: bytes) -> str:
    """Lưu ảnh, trả tên. ValueError("avatar_empty" | "avatar_too_big" | "avatar_type") khi không nhận."""
    return _save_into(DIR, data, MAX_BYTES)


def _save_into(folder: Path, data: bytes, limit: int) -> str:
    if not data:
        raise ValueError("avatar_empty")
    if len(data) > limit:
        raise ValueError("avatar_too_big")
    ext = loai_anh(data)
    if not ext:
        raise ValueError("avatar_type")
    name = hashlib.sha256(data).hexdigest()[:20] + "." + ext
    dich = folder / name
    if not dich.is_file():
        _write_atomic(dich, data)
    return name


# Each person's own profile picture (2026-12-20, profile_picture.py) lives in its own folder, apart from the assistants'
# and teams' pictures: only GET /accounts/{id}/avatar serves it, and a picture nobody names any more is deleted
# (person_delete), which is safe here because every name of this folder is on an account record or the owner's profile.
PEOPLE_DIR = DIR / "people"


def person_ok(name) -> bool:
    """A person picture name of this store's form whose file is in the people folder."""
    return well_formed(name) and (PEOPLE_DIR / name).is_file()


def person_path(name):
    return PEOPLE_DIR / name if person_ok(name) else None


def person_save(data: bytes, limit: int) -> str:
    """Store a person picture and return its name; same refusals as `luu`, with `limit` as the size cap."""
    return _save_into(PEOPLE_DIR, data, limit)


def person_delete(name) -> None:
    """Delete a person picture file. The caller has checked that nobody names it any more."""
    if well_formed(name):
        try:
            (PEOPLE_DIR / name).unlink()
        except FileNotFoundError:
            pass


def _write_atomic(dest: Path, data: bytes) -> None:
    # Ghi ra file tạm rồi đổi tên: hai lần tải cùng lúc hay máy tắt giữa chừng không để lại ảnh cụt.
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tam = tempfile.mkstemp(dir=str(dest.parent), prefix=".tai-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tam, dest)
    except Exception:
        try:
            os.unlink(tam)
        except OSError:
            pass
        raise


def full_path(name):
    """The large copy of avatar `name`, or None (an unknown name, or an avatar uploaded before large copies existed)."""
    if not hop_le(name):
        return None
    stem = name.split(".", 1)[0]
    for ext in _FULL_EXTS:
        p = FULL_DIR / (stem + "." + ext)
        if p.is_file():
            return p
    return None


def save_full(name: str, data: bytes) -> bool:
    """Keep the large copy of the avatar `name` that was just saved. False when it is not taken (unknown avatar, empty,
    over FULL_MAX_BYTES, not a picture by its first bytes); the avatar itself is unaffected either way. The first copy
    stays, like the avatar files: the same avatar always opens the same large picture."""
    if not hop_le(name) or not data or len(data) > FULL_MAX_BYTES:
        return False
    ext = loai_anh(data)
    if not ext:
        return False
    if full_path(name) is None:
        try:
            _write_atomic(FULL_DIR / (name.split(".", 1)[0] + "." + ext), data)
        except OSError:
            # A full disk or a quota that held the small avatar: the avatar is saved, only the large view is missing.
            return False
    return True
