"""Plugin bundled: tool `javis_add_mcp` - đấu thêm MCP server vào kho Kết nối của Javis.

Vì sao tool này tồn tại
=======================
Người dùng bảo "thêm MCP này cho anh" thì trước bản này Javis không có đường nào ĐÚNG để làm.
Kho kết nối chỉ ghi được qua endpoint `/connect/add`, mà endpoint đó nằm sau lớp đăng nhập nên
chỉ trang web gọi được. Còn lại Javis chỉ có hai lối, cả hai đều hỏng theo cách riêng:

1. Chạy `claude mcp add ...` bằng Bash. Server đó rơi vào config RIÊNG của Claude Code, nên
   (a) chỉ mỗi engine Claude thấy, sáu bộ não còn lại đứng ngoài, (b) trên trang Ứng dụng nó
   không nằm ở khu "Đã kết nối" mà lọt xuống khu gập "Kết nối sẵn của Claude Code và Codex",
   khu này mặc định ĐÓNG và chỉ tải khi bấm mở. Người dùng nhìn trang Ứng dụng thấy y như cũ và
   kết luận Javis nói dối. Đó chính là bug được báo.
2. Nói suông "anh vào trang Ứng dụng tự thêm nhé". Đúng nhưng vô dụng, vì việc này Javis làm được.

Tool này đi thẳng vào `mcp_store` - CÙNG một kho mà trang Ứng dụng đọc (`/connect/catalog`), nên
thêm xong là thấy ngay ở khu "Đã kết nối", dùng chung cho MỌI bộ não qua hub, có phân quyền và
nhật ký như tài khoản đấu bằng tay.

An toàn (BẮT BUỘC, không tham số nào mở được)
=============================================
- `op=add` cần mức Toàn quyền (full), `op=find` chỉ cần safe; chatbot trả lời khách không thấy tool này
  (OWNER_ONLY_TOOLS trong mcp_hub.py). Vá bảo mật 2026-11-05: trước đó op=add chỉ cần safe, nên một
  chatbot mức "auto" do người lạ điều khiển, hay một việc nền mức auto, cắm được máy chủ MCP lạ vào kho
  CHUNG của mọi brain và bắt máy chủ Javis gọi tới địa chỉ bất kỳ, kể cả mạng nội bộ.
- Mức quyền mặc định là `readonly`. Luật `CLAUDE.md`: "Javis KHÔNG tự nâng quyền - user tự nâng ở
  trang Ứng dụng". Model chỉ được truyền `perm` cao hơn khi người dùng nói rõ họ muốn vậy, và câu
  trả lời phải nói ra mình đã đặt mức nào.
- Transport `stdio` = CHẠY MỘT LỆNH trên máy chủ Javis. Thêm xong để TẮT, không thử kết nối, vì
  chỉ riêng việc dial thử đã là chạy lệnh đó. Người dùng tự đọc lệnh rồi bật ở trang Ứng dụng.
  Không có tham số nào bật thẳng được: engine API vốn không có Bash, cho nó đẻ một stdio tự chạy
  là mở cửa hậu đúng bằng Bash.
- Supported key-based cards use the same encrypted fields as Apps. Interactive sign-in,
  command-backed cards and credential exchanges stay in the dashboard.
"""
from __future__ import annotations

import asyncio
import json
import re
import shlex
from urllib.parse import parse_qsl, urlsplit

import key_box
import mcp_catalog
import mcp_store

# Trần ký tự cho phần liệt kê ở op=find. Kết quả tool đi thẳng vào ngữ cảnh lượt chat và engine
# API còn bị cắt ở 8000 ký tự (engine._clip_tool_result) - kể cả kho 30 connector cũng không được
# nuốt mất câu hỏi của người dùng.
_FIND_MAX = 12

_TEN_HOP_LE = re.compile(r"^[^\x00-\x1f]{1,60}$")


def _chuoi(v) -> str:
    return str(v or "").strip()


def _cap_key_value(raw, dau_phan_cach) -> dict:
    """Đọc header/env model gõ ra. Nhận cả ba dạng vì mỗi model quen một kiểu: dict thật, chuỗi
    JSON, hoặc nhiều dòng "Khoá: giá trị" / "KHOA=giá trị". Dạng lạ thì bỏ qua chứ không nổ."""
    if isinstance(raw, dict):
        return {_chuoi(k): _chuoi(v) for k, v in raw.items() if _chuoi(k) and _chuoi(v)}
    text = _chuoi(raw)
    if not text:
        return {}
    if text.startswith("{"):
        try:
            d = json.loads(text)
            if isinstance(d, dict):
                return {_chuoi(k): _chuoi(v) for k, v in d.items() if _chuoi(k) and _chuoi(v)}
        except ValueError:
            pass
    out = {}
    for dong in text.replace("\\n", "\n").split("\n"):
        dong = dong.strip().lstrip("-").strip()
        if not dong or dau_phan_cach not in dong:
            continue
        k, v = dong.split(dau_phan_cach, 1)
        if _chuoi(k) and _chuoi(v):
            out[_chuoi(k)] = _chuoi(v)
    return out


def _tham_so(raw) -> list:
    """args của lệnh stdio: nhận mảng sẵn, hoặc chuỗi kiểu dòng lệnh ("-y abc --port 3000")."""
    if isinstance(raw, (list, tuple)):
        return [_chuoi(x) for x in raw if _chuoi(x)]
    text = _chuoi(raw)
    if not text:
        return []
    try:
        return [x for x in shlex.split(text) if x]
    except ValueError:
        return [x for x in text.split() if x]


def _chuan_url(u: str) -> str:
    return _chuoi(u).rstrip("/").lower()


def _trung(url: str, command: str, args: list):
    """Connection ĐÃ CÓ trỏ cùng chỗ, hoặc None. Chặn đẻ bản sao khi người dùng nhờ hai lần."""
    u = _chuan_url(url)
    cmd = _chuoi(command)
    for c in mcp_store.list_connections():
        if "brains" in c:
            continue        # made for some brains only (mcp_store.brains_of): the owner may still add a shared one
        if u and _chuan_url(c.get("url")) == u:
            return c
        if cmd and _chuoi(c.get("command")) == cmd and list(c.get("args") or []) == list(args):
            return c
    return None


def _tu_kho(tu_khoa: str) -> list:
    """Connector trong Kho kết nối khớp từ khoá (tìm trong tên, id, mô tả, nhóm)."""
    q = _chuoi(tu_khoa).lower()
    if not q:
        return []
    tu = [t for t in re.split(r"[^\w]+", q, flags=re.UNICODE) if len(t) >= 2]
    out = []
    for c in mcp_catalog.public_catalog():
        moi = " ".join([c.get("id", ""), c.get("name", ""), c.get("group", ""),
                        c.get("category", ""), c.get("description", "")]).lower()
        if q in moi or (tu and all(t in moi for t in tu)):
            out.append(c)
    return out


_KEY_FIELDS = ("api_key", "api_token", "mcp_key")


def _accepts_key(card):
    """Only cards with a real remote or built-in service and a non-interactive API key."""
    auth = (card or {}).get("auth") or {}
    return bool(card and card.get("status") != "soon" and auth.get("type") == "apikey"
                and not (card.get("command") or card.get("needs_local_browser") or auth.get("exchange"))
                and (card.get("transport") == "internal" or
                     (card.get("transport") in ("http", "sse") and (card.get("url") or "").startswith("https://")))
                and not card.get("url_template")
                and any(f.get("key") in _KEY_FIELDS for f in auth.get("fields") or []))


def _mo_ta_card(c: dict) -> str:
    o = [f"- {c.get('name')} (card '{c.get('group') or c.get('name')}' trong Kho kết nối"
         + (f", nhóm {c.get('category')}" if c.get("category") else "") + ")"]
    if _accepts_key(mcp_catalog.get(c["id"])):
        keys = [f["key"] + (" (optional)" if f.get("optional") else "") for f in c["fields"]]
        o.append(f"  op=add, name=<account label>, connector_id={c['id']}, fields: " + ", ".join(keys))
        if c["id"] == "http-api":
            o.append("  Use a REST base URL, auth_style such as X-API-Key: {key} and a read-only test_path.")
    elif c.get("auth_type") == "oauth":
        o.append("  Cần ĐĂNG NHẬP (OAuth) nên phải bấm ở trang Ứng dụng, Javis không đăng nhập hộ được.")
    else:
        ten_o = ", ".join(f.get("label") or f.get("key") for f in (c.get("fields") or []))
        o.append("  Cần điền: " + (ten_o or "không rõ, xem tại trang Ứng dụng") + ".")
    return "\n".join(o)


def _xem_o_dau(cid: str) -> str:
    return (f"Xem và chỉnh ở trang Ứng dụng, khu 'Đã kết nối' (mã {cid}): đổi tên, nâng mức quyền, "
            "bật/tắt, xoá.")


def _tim(args, ctx) -> str:
    q = _chuoi((args or {}).get("name")) or _chuoi((args or {}).get("url"))
    kho = _tu_kho(q)
    dang_co = [c for c in mcp_store.list_connections() if "brains" not in c]
    dong = []
    if kho:
        dong.append(f"Kho kết nối có sẵn {len(kho)} dịch vụ khớp '{q}':")
        dong += [_mo_ta_card(c) for c in kho[:_FIND_MAX]]
        if len(kho) > _FIND_MAX:
            dong.append(f"…(+{len(kho) - _FIND_MAX} dịch vụ nữa, xem đủ ở trang Ứng dụng)")
        dong.append("Dịch vụ trong kho thì đấu bằng card của nó chứ ĐỪNG thêm kiểu tự khai URL - "
                    "card mới có sẵn mẫu đăng nhập và phân loại tool đọc/ghi.")
    else:
        dong.append(f"Kho kết nối không có dịch vụ nào khớp '{q}'. Nếu người dùng đưa được địa chỉ "
                    "MCP (URL) hoặc lệnh chạy thì gọi lại tool này với op=add để tự khai.")
    if dang_co:
        dong.append("")
        dong.append("Đang đấu sẵn: " + ", ".join(
            f"{c.get('label')}{'' if c.get('enabled') else ' (đang tắt)'}" for c in dang_co[:_FIND_MAX]))
    return "\n".join(dong)


def _turn_chat() -> str:
    """`web:<session id>` of the dashboard chat running this tool, read from what the host set, never from the model."""
    try:
        import turn_context
        t = turn_context.current() or {}
    except Exception:
        return ""
    sid = str(t.get("session_id") or "").strip()
    return "web:" + sid if t.get("kenh") == "dashboard" and sid else ""


async def _sign_in_link(cid, name, url, perm, error, ctx) -> str:
    """A 401 from a server that speaks MCP OAuth: open the sign-in and hand the link back. A 401 with no OAuth: say it
    wants an API key. "" when it is neither, so the caller keeps its generic message.

    The same probe as the "Add MCP" form (mcp_probe) decides, so chat and form agree. The connection stays OFF; the
    callback switches it on and tells this chat once the token arrives. Without a public address the provider cannot
    send the browser back here, so it falls back to the card's Sign in button."""
    try:
        import oauth_mcp
        if not oauth_mcp.looks_unauthorized(error):
            return ""
        import mcp_probe
        verdict = await mcp_probe.probe_mcp(url)
        if verdict.get("kind") == "key":
            return (f"Đã thêm '{name}' vào trang Ứng dụng, ĐỂ TẮT: máy chủ đòi API key và không có đăng nhập OAuth. "
                    "Xin key bằng javis_key op=ask (người dùng lấy ở trang quản trị của nhà cung cấp), rồi gọi lại op=add với "
                    "headers 'Authorization: Bearer {{key:TEN_KHOA}}' (bỏ bản đang tắt này ở trang Ứng dụng, hoặc sửa nó và dán key). "
                    + _xem_o_dau(cid))
        if verdict.get("kind") != "oauth":
            return ""
        import routes.domain as domain
        base = domain.public_base_url()
    except Exception:
        return ""
    if not base:
        return (f"Đã thêm '{name}' vào trang Ứng dụng, ĐỂ TẮT: máy chủ đòi đăng nhập (401). Javis chưa biết địa chỉ "
                "public của mình nên không tạo được link ở đây. Nói người dùng mở trang Ứng dụng, bấm nút Đăng nhập "
                "trên thẻ của nó. " + _xem_o_dau(cid))
    res = await oauth_mcp.begin_custom_sign_in(
        cid, base.rstrip("/") + "/connect/oauth/callback",
        after={"enable": True, "chat": _turn_chat(), "brain": str(getattr(ctx, "vault_root", "") or "")})
    if not res.get("ok") or not res.get("url"):
        return ""
    if res.get("paste"):
        # #2289: this server only sends the browser back to 127.0.0.1, which does not load off this machine. The card
        # opens a box for the address of that page; a chat link would end on it with nothing to paste into.
        return (f"Added '{name}' to the Apps page, OFF until signed in: this server uses OAuth but only returns "
                "to the machine's own address (127.0.0.1), so a link here would end on a page that does not load. Tell "
                "the user to open the Apps page and press Sign in on its card; after signing in, they paste "
                "the address of the page that did not load into the box Javis opens. " + _xem_o_dau(cid))
    return (f"Đã thêm '{name}' vào trang Ứng dụng, đang TẮT chờ đăng nhập: máy chủ này dùng OAuth. Đưa NGUYÊN link "
            f"này cho người dùng bấm để đăng nhập (dùng một lần, hết hạn sau 10 phút):\n{res['url']}\n"
            f"Đăng nhập xong kết nối TỰ BẬT ở mức quyền {perm} và Javis tự báo lại vào chat này, không cần làm gì "
            "thêm. Link hết hạn thì bấm nút Đăng nhập trên thẻ ở trang Ứng dụng. " + _xem_o_dau(cid))


_map_imports = set()


async def _import_map(cid):
    import api_map
    try:
        await api_map.import_for_connection(cid, new=True)
    except Exception:
        # Discovery is optional. Never log a third-party URL or response from this task.
        pass


def _from_saved_keys(args):
    """(args with `{{key:NAME}}` replaced by the value from the key box, what to remember about it, why not).

    The same door as javis_key: only the owner's own live chat may put a saved key anywhere (key_box.caller)."""
    if not key_box.has_slot(args):
        return args, [], ""
    who = key_box.caller()
    if who.why:
        return args, [], who.why
    places = {"fields": args.get("fields") if isinstance(args.get("fields"), dict) else {},
              "headers": _cap_key_value(args.get("headers"), ":"), "env": _cap_key_value(args.get("env"), "=")}
    if key_box.has_slot({k: v for k, v in args.items() if k not in places}):
        return args, [], "ERROR: A saved key goes only into fields, headers or env."
    box = key_box.current()
    if box is None:
        return args, [], "ERROR: The key box is not ready yet."
    try:
        filled, slots = box.fill(places)
    except key_box.KeyBoxError as e:
        return args, [], f"ERROR: {e}"
    names = {s["name"] for s in slots}
    why = box.refusal(who, names)
    if why:
        return args, [], why
    box.used(who, names)
    return {**args, **{k: v for k, v in filled.items() if v}}, slots, ""


_KEY_NOTE = " Made from a saved key: chatbots that answer customers cannot use it, and a new value of the key reaches it."


async def _add_card(args, label, slots=()):
    import mcp_client
    import mcp_hub

    card_id = _chuoi(args.get("connector_id"))
    card = mcp_catalog.get(card_id)
    if not _accepts_key(card):
        return "ERROR: This card needs the Apps page or is unavailable. Check op=find."
    if any(args.get(k) for k in ("url", "command", "args", "env", "headers", "transport")):
        return "ERROR: Use only the card fields for a catalog connection."
    supplied = args.get("fields")
    schema = {f["key"]: f for f in card["auth"]["fields"]}
    if (not isinstance(supplied, dict) or supplied.keys() - schema.keys()
            or not all(isinstance(v, str) for v in supplied.values())):
        return "ERROR: Supply a fields object with the exact text fields from op=find."
    fields = {k: str(supplied.get(k, f.get("default") or "")).strip() for k, f in schema.items()}
    missing = [k for k, f in schema.items() if not f.get("optional") and not fields[k]]
    if missing:
        return "ERROR: Missing fields: " + ", ".join(missing)
    perm = _chuoi(args.get("perm")) or "readonly"
    if perm not in mcp_catalog.PERM_RANK:
        return "ERROR: Invalid permission."
    is_api = mcp_catalog.is_api_gateway(card)
    path = _chuoi(args.get("test_path"))
    if path and (not is_api or path.startswith("//") or any(c in path for c in (":", "?", "#", "\\", ".."))):
        return "ERROR: test_path must be a relative GET path on the custom API."
    for k in _KEY_FIELDS:
        secret = fields.get(k)
        if secret and any(secret in v for v in [label, path, *(v for name, v in fields.items() if name != k)]):
            return "ERROR: Keep the key in its credential field only."
    if is_api:
        try:
            base = urlsplit(fields["base_url"])
            if (base.scheme != "https" or not base.hostname or base.username is not None
                    or base.query or base.fragment or "\\" in base.netloc):
                return "ERROR: Use a plain HTTPS API base URL without credentials or query parameters."
            fields["base_url"] = fields["base_url"].rstrip("/")
        except ValueError:
            return "ERROR: Invalid API base URL."

    # A pending account is invisible to tool discovery. Only enable the exact row we checked.
    cid, existing = mcp_store.stage_catalog_account(card_id, label, fields, perm)
    if existing:
        state = "on" if existing["enabled"] else "off"
        return (f"Already registered with that name or configuration in Apps: {existing['id']}, "
                f"{state}, {existing['perm']}. No changes made.")
    if not cid:
        return "ERROR: Could not save this card."
    if slots:                        # before it is switched on, so no chatbot ever sees it
        key_box.current().link(cid, slots)
    passed = False
    status = None
    try:
        options = {"api_test_path": path} if is_api else {}
        result = await mcp_hub.validate_connection(cid, **options)
        status = result.get("status")
        passed = bool(result.get("ok"))
    except Exception:
        # Upstream exceptions can contain the request URL, credentials or account data.
        pass
    finally:
        finished = mcp_store.finish_catalog_check(cid, label, fields, perm, passed=passed)
        if not passed:
            mcp_client.pool.invalidate(cid)
            if slots:
                key_box.current().store.unlink(cid)
        mcp_hub.invalidate_cache()

    if not finished:
        return "ERROR: Account changed during validation. Check its current state in Apps."
    if not passed:
        reason = f"HTTP {status}" if status else "connection check failed"
        hint = " Supply a valid GET test_path." if is_api and not path else ""
        return f"ERROR: {reason}. Connection not saved." + hint
    if is_api:
        job = asyncio.create_task(_import_map(cid))
        _map_imports.add(job)
        job.add_done_callback(_map_imports.discard)
    try:
        mcp_hub.codex_profile("full")
    except Exception:
        pass
    checked = f"GET HTTP {status}" if status else f"{result.get('tools', 0)} tools"
    return f"Apps > Connected: {label} ({card_id}, {cid}), on, {perm}. Check: {checked}." + (_KEY_NOTE if slots else "")


async def _them(args, ctx) -> str:
    args, slots, why = _from_saved_keys(dict(args or {}))
    if why:
        return why
    out = await _add(args, ctx, slots)
    # What a service answers can quote the key it was sent.
    if not slots:
        return out
    box = key_box.current()
    return box.masker(box.values({s["name"] for s in slots})[0]).text(out)


async def _add(args, ctx, slots) -> str:
    ten = _chuoi(args.get("name"))
    url = _chuoi(args.get("url"))
    command = _chuoi(args.get("command"))
    tham_so = _tham_so(args.get("args"))

    # Lệnh gõ nguyên cụm ("npx -y abc") là kiểu model hay viết nhất - tách ra chứ đừng bắt
    # người dùng gõ lại cho vừa ý máy.
    if command and not tham_so and (" " in command):
        phan = _tham_so(command)
        command, tham_so = phan[0], phan[1:]

    if not _TEN_HOP_LE.match(ten):
        return ("ERROR: thiếu name - đặt tên hiển thị cho nguồn này (vd 'Context7', 'POS shop 2'). "
                "Tên này là thứ người dùng thấy ở trang Ứng dụng.")

    if any(args.get(k) for k in _KEY_FIELDS):
        return "ERROR: Supply a connector_id and put the key in fields."
    if args.get("connector_id") or args.get("fields") or args.get("test_path"):
        return await _add_card(args, ten, slots)

    if url:
        try:
            parts = urlsplit(url)
            names = {re.sub("[-_]", "", k.lower()) for k, _ in parse_qsl(parts.query)}
            if parts.username is not None or names & {"apikey", "mcpkey", "accesstoken"}:
                return "ERROR: Keep credentials out of the public URL. Use a card's fields or MCP headers."
        except ValueError:
            return "ERROR: Invalid MCP URL."
    if not url and not command:
        kho = _tu_kho(ten)
        if kho:
            if any(_accepts_key(mcp_catalog.get(c["id"])) for c in kho):
                return "No account added. Use op=add with the matching card:\n" + "\n".join(
                    _mo_ta_card(c) for c in kho[:_FIND_MAX])
            return ("Chưa đấu gì cả. Dịch vụ này ĐÃ CÓ SẴN trong Kho kết nối, đấu bằng card của nó "
                    "chứ không tự khai:\n" + "\n".join(_mo_ta_card(c) for c in kho[:_FIND_MAX])
                    + "\nNói người dùng mở trang Ứng dụng, tìm card đó rồi bấm Kết nối. "
                    "Javis không tự đăng nhập hộ được.")
        return ("ERROR: thiếu url (MCP chạy qua mạng) hoặc command (MCP chạy bằng lệnh trên máy). "
                "Hỏi người dùng địa chỉ MCP, hoặc gọi op=find để tra xem Kho kết nối có sẵn dịch vụ này chưa.")

    cu = _trung(url, command, tham_so)
    if cu:
        return (f"Đã có sẵn rồi, KHÔNG thêm trùng: '{cu.get('label')}' "
                f"({'đang bật' if cu.get('enabled') else 'ĐANG TẮT, bật lại ở trang Ứng dụng'}), "
                f"mức quyền {cu.get('perm')}. " + _xem_o_dau(cu.get("id")))

    transport = _chuoi(args.get("transport")).lower()
    if transport not in ("http", "sse", "stdio"):
        transport = "stdio" if command else "http"
    if transport == "stdio" and not command:
        return "ERROR: transport=stdio thì phải có command (lệnh chạy MCP server)."
    if transport in ("http", "sse") and not url:
        return f"ERROR: transport={transport} thì phải có url."

    perm = _chuoi(args.get("perm")).lower()
    if perm not in mcp_catalog.PERM_RANK:
        perm = "readonly"

    cid, loi = mcp_store.add_connection("custom", {
        "label": ten,
        "transport": transport,
        "url": url,
        "command": command,
        "args": tham_so,
        "headers": _cap_key_value(args.get("headers"), ":"),
        "env": _cap_key_value(args.get("env"), "="),
        "perm": perm,
    }, enabled=not slots)
    if loi:
        return f"ERROR: không thêm được - {loi}"
    if slots:                        # before it is switched on, so no chatbot ever sees it
        key_box.current().link(cid, slots)
        if transport != "stdio":
            mcp_store.update_connection(cid, {"enabled": True})

    import mcp_hub   # nạp muộn: mcp_hub nạp plugins_host, import ở đầu file là vòng tròn

    # stdio = chạy lệnh trên máy chủ. Để TẮT và KHÔNG dial thử (dial là chạy lệnh đó rồi).
    if transport == "stdio":
        mcp_store.update_connection(cid, {"enabled": False})
        mcp_hub.invalidate_cache()
        lenh = " ".join([command] + tham_so)
        return (f"Đã thêm '{ten}' vào trang Ứng dụng nhưng ĐỂ TẮT, vì nguồn này chạy bằng lệnh trên "
                f"máy chủ Javis: `{lenh}`. Người dùng tự đọc lệnh, thấy ổn thì bật ở trang Ứng dụng "
                f"(Javis không tự bật loại này). Mức quyền đang đặt: {perm}. " + _xem_o_dau(cid))

    try:
        val = await mcp_hub.validate_connection(cid)
    except Exception:
        val = {"ok": False, "error": "MCP connection check failed"}
    if not val.get("ok"):
        mcp_store.update_connection(cid, {"enabled": False})
        mcp_hub.invalidate_cache()
        if args.get("headers"):
            # A remote server can quote the authorization header in its error.
            status = re.search(r"\bHTTP\s+([1-5]\d\d)\b", str(val.get("error") or ""), re.I)
            reason = f"HTTP {status[1]}" if status else "MCP connection check failed"
            return f"Apps > Connected: {ten} ({cid}), off, {perm}. {reason}. Check the server and headers."
        sign_in = await _sign_in_link(cid, ten, url, perm, val.get("error"), ctx)
        if sign_in:
            try:
                # Light the card red with the reason now, so its Sign in button shows without waiting for a sweep.
                import connect_health
                await connect_health.check_by_id(cid)
            except Exception:
                pass
            return sign_in
        # KHÔNG xoá như `/connect/add` làm. Người dùng nhờ qua chat thì thứ họ cần là NHÌN THẤY
        # nó nằm đó và biết vì sao chưa chạy, chứ không phải một câu lỗi rồi trang Ứng dụng trống trơn.
        return (f"Đã thêm '{ten}' vào trang Ứng dụng nhưng ĐỂ TẮT vì thử kết nối không được: "
                f"{val.get('error') or 'không rõ lý do'}\n"
                "Nói đúng lỗi này cho người dùng, gợi ý kiểm tra lại URL hoặc key rồi sửa và bật lại. "
                + _xem_o_dau(cid))

    if val.get("label") and not ten:
        mcp_store.update_connection(cid, {"label": val["label"]})
    mcp_hub.invalidate_cache()
    try:
        mcp_hub.codex_profile("full")   # để engine ChatGPT/Codex thấy nguồn mới ở lượt sau
    except Exception:
        pass
    return (f"Đã đấu xong '{ten}' và nó đang chạy: thấy {val.get('tools', 0)} tool, mức quyền "
            f"{perm} (mặc định an toàn, muốn cho ghi thì người dùng tự nâng ở trang Ứng dụng). "
            "Mọi bộ não đều dùng được nguồn này qua hub. " + _xem_o_dau(cid) + (_KEY_NOTE if slots else ""))


async def _chay(args, ctx) -> str:
    op = _chuoi((args or {}).get("op")).lower()
    if op == "add":
        return await _them(args, ctx)
    if op == "find":
        return _tim(args, ctx)
    return "ERROR: op phải là 'add' (đấu nguồn mới) hoặc 'find' (tra Kho kết nối xem đã có sẵn chưa)."


def register(ctx):
    ctx.register_tool(
        "javis_add_mcp",
        "Add a connection to Apps for all brains when the owner asks, or for a key just saved with javis_key. First "
        "use op=find with a service name. For supported cards use op=add with name, connector_id and fields. For a REST "
        "API use connector_id=http-api, fields={base_url,api_key,auth_style}, test_path for a known "
        "read-only GET. For custom MCP use url plus headers, or command (saved off). Write a saved key as "
        "{{key:NAME}} in fields, headers or env. Never put keys in URLs or labels. Default readonly, raise only on explicit request. Report state and access.",
        _chay,
        schema={
            "type": "object",
            "properties": {
                "op": {"type": "string", "enum": ["add", "find"]},
                "name": {"type": "string", "description": "Account label for add or service name for find."},
                "connector_id": {"type": "string", "description": "Key-based card ID returned by find."},
                "fields": {"type": "object", "additionalProperties": {"type": "string"},
                           "description": "Card fields. For http-api use base_url, api_key and auth_style "
                                          "(default Bearer, or e.g. X-API-Key: {key})."},
                "test_path": {"type": "string", "description": "Relative read-only GET path for http-api."},
                "url": {"type": "string", "description": "Địa chỉ MCP, vd https://mcp.abc.com/mcp"},
                "command": {"type": "string", "description": "Lệnh chạy MCP trên máy, vd npx"},
                "args": {"type": "string", "description": "Tham số của lệnh, vd '-y @abc/mcp-server'"},
                "transport": {"type": "string", "enum": ["http", "sse", "stdio"]},
                "headers": {"type": "string", "description": "Header xác thực, mỗi dòng 'Khoá: giá trị'"},
                "env": {"type": "string", "description": "Biến môi trường cho lệnh, mỗi dòng 'KHOA=giá trị'"},
                "perm": {"type": "string", "enum": ["readonly", "safe", "full"],
                         "description": "Mặc định readonly. Chỉ nâng khi người dùng yêu cầu rõ."},
            },
            "required": ["op"],
        },
        min_mode="safe",
        op_modes={"add": "full", "find": "safe"},
        emoji="🔌",
    )
