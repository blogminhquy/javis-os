---
bump: minor
title: "Check installed packs and plugins before updating the core"
---
## vi
### Thêm mới
- Trước khi cập nhật, Javis kiểm mọi gói và plugin đang cài với bản sắp lên. Gói khai không hợp bản mới, hay plugin viết cho số plugin API mà bản mới đã bỏ, thì Javis báo tên từng cái và hỏi: vẫn cập nhật hay chờ gói có bản mới. Không có gì vướng thì cập nhật như cũ.
- Plugin API giờ có dải số được hỗ trợ (`OLDEST` đến `VERSION`), để bản lõi sau bỏ được một số cũ mà plugin cũ biết trước.

## en
### Added
- Before updating, Javis checks every installed pack and plugin against the version it is about to install. A pack whose stated range leaves the new version out, or a plugin built for a plugin API number the new core dropped, is named, and the owner chooses: update anyway, or wait for a new version of it. With nothing in the way the update runs as before.
- The plugin API now has a supported range (`OLDEST` to `VERSION`), so a later core can drop an old number and old plugins are flagged ahead of time.
