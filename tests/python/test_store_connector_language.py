"""Store translations cover sign-in forms and never change connector behavior or cached data."""
from _paths import ROOT  # noqa: F401
from unittest.mock import patch
import copy

import localefmt
import mcp_catalog

entry = {
    "id": "sample", "name": "Mẫu", "_pack": "sample", "_pack_name": "Gói mẫu",
    "_pack_names": {"vi": "Gói mẫu", "en": "Sample pack"},
    "auth": {"fields": [{"key": "id", "label": "Tên", "placeholder": "Nhập tên"}],
             "steps": [{"text": "Nhập", "link": "https://example.org", "copy": "redirect"}],
             "setup": {"links": [{"label": "Mở", "url": "https://example.org"}]}},
    "i18n": {"en": {"name": "Sample", "group_line": "Account",
                    "fields": {"id": {"label": "Name", "placeholder": "Enter a name", "key": "other"}},
                    "steps": [{"text": "Enter", "copy": "domain", "link": "other"}],
                    "setup": {"links": [{"label": "Open", "url": "other"}]}}}
}


def catalog(language):
    with patch.object(mcp_catalog, "load", return_value={"sample": entry}), \
            patch.object(localefmt, "ngon_ngu_giao_dien", return_value=language):
        return mcp_catalog.public_catalog()[0]


before = copy.deepcopy(entry)
en = catalog("en")
assert en["fields"][0]["label"] == "Name" and en["fields"][0]["placeholder"] == "Enter a name"
assert en["fields"][0]["key"] == "id"
assert en["group_line"] == "Account" and en["pack_name"] == "Sample pack"
assert en["steps"][0] == {"text": "Enter", "link_label": "", "copy": "redirect", "link": "https://example.org"}
assert en["setup"]["links"] == [{"label": "Open", "url": "https://example.org"}]
vi = catalog("vi")
assert vi["name"] == "Mẫu" and vi["pack_name"] == "Gói mẫu"
assert vi["fields"][0]["label"] == "Tên" and vi["steps"][0]["text"] == "Nhập"
assert entry == before
entry["i18n"]["en"].update(fields={"id": 1}, steps=[], setup="wrong")
assert catalog("en")["fields"][0]["label"] == "Tên"
assert catalog("en")["steps"][0]["text"] == "Nhập"

# Built-in connectors also appear on Store cards, even after removal.
from routes import packs as routes
import core_off

with patch.object(core_off, "da_go", return_value={"app"}), \
        patch.object(mcp_catalog, "tat_ca", return_value={"app": {"name": "Ứng dụng", "description": "Mô tả"}}), \
        patch("catalog_i18n.lop_phu", return_value={"app": {"name": "App", "description": "Details"}}):
    card = routes._connector_cua_app()[0]
    assert card["name"] == {"vi": "Ứng dụng", "en": "App"}
    assert card["description"] == {"vi": "Mô tả", "en": "Details"}
    assert not card["installed"]
