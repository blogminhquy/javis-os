"""Khối `on:` của CI: đủ cửa vào, không cửa nào lặng lẽ biến mất, và không commit nào bị kiểm hai lần.

- `pull_request`: cửa duy nhất của mọi PR. PR từ fork KHÔNG sinh sự kiện `push` ở repo gốc, và repo đang có hơn 100 fork,
  nên bỏ dòng này là đóng CI với mọi đóng góp bên ngoài - đúng nhóm PR cần soi nhất.
- `push` chỉ nghe `main`. Từ 0.49.4 tới 2026-12-27 nó nghe thêm `claude/**`, vì lúc phiên đẩy nhánh thì chưa có PR và từng
  có lần mở PR xong GitHub không sinh run. Đo lại 24 đến 27/12: 33/33 PR có lượt `pull_request` cho commit cuối, nên lượt
  `push` chỉ chạy lại y hệt, ngốn một phần ba sức máy và làm các PR xếp hàng. Thêm lại là quay về cảnh đó.
- `workflow_dispatch`: lối thoát cho nhánh chưa có PR, và để chạy lại một commit cũ mà không phải đẩy commit rác.

Test này KHÔNG parse YAML bằng thư viện ngoài (CI chỉ cài requirements.txt + pytest), chỉ
đọc thô khối `on:` - đủ để bắt việc xoá nhầm.
"""
import re  # noqa: E402
from _paths import ROOT  # noqa: E402,F401

CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")

fails = []


def check(name: str, condition: bool) -> None:
    print(("PASS: " if condition else "FAIL: ") + name)
    if not condition:
        fails.append(name)


# Cắt đúng khối `on:` (từ dòng `on:` tới `jobs:`) rồi bỏ hết dòng chú thích. Soi nguyên file
# thì một chữ nằm trong comment cũng làm test xanh oan - đúng kiểu canary vô dụng.
_khoi = CI.split("\non:", 1)[1].split("\njobs:", 1)[0]
ON = "\n".join(d for d in _khoi.splitlines() if not d.strip().startswith("#"))

check("có nghe sự kiện push", re.search(r"^\s*push:\s*$", ON, re.M) is not None)
_br = re.search(r"^\s*branches:\s*\[(.*?)\]\s*$", ON, re.M)
_ten = [t.strip().strip("'\"") for t in _br.group(1).split(",")] if _br else []
check("push vẫn nghe main", "main" in _ten)
# CANARY chính của test này: một nhánh vừa nghe `push` vừa có PR là chạy trọn bộ test hai lần cho cùng một commit.
check("CANARY: push chỉ nghe main, nhánh có PR không bị kiểm hai lần", _ten == ["main"])
# Commit đánh số của release-bot không đổi mã. Danh sách chỉ được gồm đúng mấy file bot sửa: thêm một file mã vào đây là
# file đó lên main mà không ai kiểm.
_bo = re.search(r"^\s*paths-ignore:\s*\n((?:\s*-\s*.+\n)+)", ON, re.M)
_bo = [d.strip().lstrip("- ").strip("'\"") for d in _bo.group(1).splitlines()] if _bo else []
check("push bỏ qua đúng các file release-bot sửa, không file nào khác",
      sorted(_bo) == sorted(["VERSION", "CHANGELOG.md", "CHANGELOG.en.md", "changelog.d/**"]))
check("pull_request còn nguyên (cửa duy nhất của PR từ fork)",
      re.search(r"^\s*pull_request:\s*$", ON, re.M) is not None)
check("pull_request không lọc file (lọc là check `test` không bao giờ báo về và PR kẹt)",
      re.search(r"^  pull_request:[ ]*\n    \S", ON, re.M) is None)
check("workflow_dispatch còn nguyên (lối chạy lại commit cũ)",
      re.search(r"^\s*workflow_dispatch:\s*$", ON, re.M) is not None)
# Lý do của các dòng trên nằm ở chú thích ngay cạnh chúng. Mất chú thích thì người sau
# đọc file chỉ thấy mấy dòng trơ và rất dễ rút gọn hay thêm lại.
check("lý do vì sao KHÔNG nghe claude/** được ghi ngay trong file",
      "claude/**" in CI and "chưa có PR" in CI)
check("lý do vì sao KHÔNG bỏ pull_request được ghi ngay trong file", "fork" in CI)

if fails:
    raise SystemExit(f"\nFAIL - test_ci_trigger: {len(fails)} lỗi")
print("\nOK - test_ci_trigger: tất cả pass")
