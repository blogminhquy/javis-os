# Quy ước dev (phiên Claude Code làm việc trên repo này)

File này tách khỏi `CLAUDE.md` ngày 2026-09-22. Lý do: `CLAUDE.md` là system prompt đi vào
MỌI lượt chat của Javis, có trần ngân sách (`tests/python/test_prompt_budget.py`), mà quy ước
dev thì người dùng Javis không bao giờ cần. Để ở đây thì viết bao nhiêu cũng được, không đánh
thuế lên lượt chat nào cả.

## Việc đầu tiên của phiên: gắn số phiên bản vào tên phiên (từ 2026-11-27)

Chủ repo 27/11/2026: mở danh sách phiên là phải biết phiên nào bắt đầu từ bản nào. Ngay khi đọc
tới đây (lượt đầu, hoặc trước khi tạo nhánh), gọi `get_session` (không truyền `session_id`) lấy tên phiên, rồi
`set_session_title` đổi thành `v<bản> · <tên hiện tại>`, với `<bản>` là nội dung file `VERSION`
lúc mở phiên (ví dụ `v0.649.0 · Sửa lỗi gửi ảnh Zalo`). Tên đã mở đầu bằng `v` kèm số phiên bản
thì để nguyên. Không có tool `set_session_title` (phiên chạy trên máy, không phải cloud) thì bỏ qua.

Không làm bằng hook SessionStart: hook phải nằm trong `.claude/settings.json`, mà
`tests/python/test_ignore_files.py` cấm track mọi file tên `settings.json` (chặn lộ bí mật), và
Javis trên máy người dùng cũng chạy `claude` với cwd là repo này.

## Không trích lời chủ repo (từ 2026-11-30)

Chủ repo chốt 2026-11-30: không chép lời chủ trong khung chat vào bất cứ thứ gì lên GitHub. Repo công khai, nên câu
trích nguyên văn để lộ cách chủ làm việc và xây sản phẩm.

- **Phạm vi:** mã, chú thích, tài liệu, `CLAUDE.md`, `REVIEW.md`, commit message, tiêu đề và mô tả PR, mảnh
  `changelog.d/`, bình luận trên issue và PR.
- **Không ghi:** câu trích nguyên văn; câu chép gần như nguyên văn đoạn hội thoại; điều chủ kể về kế hoạch hay cách
  mình làm; thứ chủ đưa vào khung chat (ảnh chụp màn hình, bài đăng của người khác, tên người thứ ba).
- **Cách ghi:** viết luật hay quyết định bằng lời kỹ thuật trung tính của mình, nêu vấn đề và cách sửa. Ghi ngày thì
  được, ví dụ `chủ repo chốt 2026-11-30: <nội dung luật>`; phần sau dấu hai chấm là nội dung luật, không phải lời chủ.
- **Lời trích có sẵn:** file này và `docs/dev/design-style.md` đã viết lại ngày 2026-11-30; `CLAUDE.md` của kho
  javis-store viết lại trong PR đang chờ duyệt bên kho đó. File khác thì PR đụng tới đoạn nào viết lại đoạn đó; không mở PR chỉ để dọn lời trích hàng
  loạt.

## Nhánh, PR và merge

- Vẫn phát triển trên nhánh riêng và mở PR như thường lệ.
- CI xanh rồi thì **merge thẳng vào `main`** (rebase/squash, giữ lịch sử thẳng, repo này không
  dùng merge commit). Chủ repo cho phép từ 2026-07-30 để thay đổi lên VPS thử được ngay, không
  cần hỏi lại mỗi lần. Khác biệt duy nhất so với thường lệ là merge không chờ ai duyệt tay.
- **CI đỏ thì KHÔNG merge.** Sửa cho xanh đã.
- **Từ 2026-11-28 còn phải qua check `Claude review`** (mục "Claude duyệt trước khi merge" ngay dưới).
- Chủ repo nhắc lại ngày 2026-09-26: **mỗi lần merge vào `main` phải phát hành số phiên bản
  mới** để các máy khác nhận biết có bản cập nhật. Từ 2026-11-04 việc tăng số do máy làm, xem mục
  dưới. Sau khi merge, xác nhận workflow **Release** chạy xanh và `VERSION` trên `main` đã tăng,
  rồi build image trên máy cloud (mục "Kiểm tra trước khi phát hành trên máy cloud").
  Không coi việc merge code là đã phát hành xong nếu bản mới chưa được xuất bản.

## CI chạy khi nào (từ 2026-12-27)

Mỗi commit được kiểm đúng một lần. Trước đó mỗi lần đẩy nhánh `claude/**` chạy trọn bộ test hai lượt (`push` và `pull_request`),
18 job một lần đẩy trong khi tài khoản chỉ chạy được 20 job cùng lúc, nên các PR xếp hàng chờ nhau.

- **Mở PR nháp ngay sau lần đẩy đầu.** CI chỉ chạy qua `pull_request`; nhánh chưa có PR thì chưa có CI. Cần kiểm một nhánh
  không có PR thì bấm **Run workflow** ở workflow CI. PR đang xung đột với `main` thì GitHub không chạy CI nào cho nó và check
  `test` không hiện ra: gỡ xung đột trước, đó không phải là CI kẹt.
- **Gom sửa rồi mới đẩy.** Mỗi lần đẩy huỷ lượt đang chạy và chạy lại từ đầu. Trên máy cloud chỉ chạy test sát phần đang sửa
  (`python tests/run.py <từ khoá>`), cả bộ để CI chạy trên 8 máy.
- **PR và commit của release-bot** chỉ đổi `VERSION`, nhật ký và `changelog.d/` nên bỏ qua các job nặng. Job `test` tự kiểm danh
  sách file; nhánh tên `release-bot/...` mà mang mã là đỏ. Không đặt tên nhánh như vậy cho việc khác. Vì vậy commit đầu của
  `main` thường không có lượt CI nào: muốn biết `main` xanh hay đỏ thì xem commit đổi mã ngay trước nó.
- **Đo kích thước ảnh Docker** nằm ở workflow riêng `image-size.yml`, chỉ chạy khi PR đổi Dockerfile, `docker/` hay
  `requirements.txt`.
- **File test dài quá khoảng 3 phút trên CI thì tách ra**, vì một file không chia được cho nhiều máy. Thời gian từng file để chia
  nhóm nằm ở `tests/test_timings.json`.

## Claude duyệt trước khi merge (từ 2026-11-28)

Chủ repo chốt 28/11/2026, theo playbook AI-native SDLC của Anthropic: trước đó CI xanh là merge mà không ai đọc diff,
nên nay AI duyệt trước khi tự merge. Mỗi PR có một lượt Claude đọc diff theo `REVIEW.md` ở gốc repo.

- **Chạy ở đâu:** workflow `.github/workflows/review.yml`, check tên `Claude review`, chạy khi PR mở, có commit mới,
  hoặc mô tả PR được sửa. Script `tools/review_pr.py` gọi `claude -p` ở chế độ hạn chế, chỉ có Read, Grep, Glob, nên
  diff (chữ không tin được) không khiến nó chạy lệnh hay ra mạng được.
- **Luật lấy từ `main`, không lấy từ PR:** workflow chạy bằng `pull_request_target`, nên `REVIEW.md`, script và chính
  workflow đều là bản trên `main`. PR sửa luật duyệt chỉ có hiệu lực sau khi merge, không tự chấm điểm mình được.
  Đừng thêm bước nào chạy mã của PR trong workflow này (nó cầm secret).
- **Hai mức:** `important` (lỗi thật, lỗ bảo mật, phạm luật cứng) làm check đỏ; `nit` chỉ góp ý, tối đa 5 cái.
  Kết quả nằm trong MỘT bình luận trên PR, sửa đè mỗi lượt.
- **Merge khi:** CI xanh VÀ `Claude review` xanh. Check đỏ vì `important` thì sửa rồi đẩy commit mới. Nếu chắc đó là
  báo nhầm, ghi dưới tiêu đề `## Review dismissals` trong mô tả PR, mỗi dòng một lỗi kèm lý do. Sửa mô tả là check
  chạy lại, Claude bỏ lỗi đó nếu lý do đúng. Không bịa lý do để qua check.
- **Check đỏ vì reviewer hỏng** (hết lượt, mạng): bấm chạy lại job, không merge khi chưa có lượt duyệt xanh.
- **Check xanh kèm cảnh báo "not reviewed"** (thiếu secret, hoặc PR từ fork: cố ý bỏ qua để người lạ không tiêu lượt
  của chủ repo hay điều khiển model đang cầm token): người merge tự chạy một lượt duyệt bằng
  subagent mới, đọc `REVIEW.md` và diff, rồi dán kết quả vào PR trước khi merge.
- **PR phát hành của bot** được merge bằng `--admin` ngay lập tức, nên lúc check chạy PR đã đóng và check tự bỏ qua.
  Check không bao giờ né duyệt theo tên nhánh, vì ai có quyền đẩy cũng đặt được tên nhánh.
- **Sửa luật duyệt:** sửa `REVIEW.md`, cùng PR với lý do. Một lỗi bị bỏ sót lần thứ hai thì thêm thành một dòng
  trong `REVIEW.md` (đúng tinh thần "sai hai lần thì ghi vào luật" của playbook).

**Cài một lần (chủ repo):**

1. Trên máy có Claude Code, chạy `claude setup-token`, chép token. Lưu thành secret `CLAUDE_CODE_OAUTH_TOKEN` của
   repo (Settings, Secrets and variables, Actions). Dùng API key thì lưu thành `ANTHROPIC_API_KEY`.
2. Settings, Rules (hoặc Branches), luật của `main`: thêm `Claude review` vào danh sách check bắt buộc. Có bước này
   thì GitHub chặn hẳn việc merge khi check đỏ, không chỉ dựa vào phiên Claude nhớ luật.
3. Muốn chọn model riêng cho lượt duyệt: thêm biến repo `REVIEW_MODEL` (ví dụ `opus`). Để trống là model mặc định.

Token gói Claude dùng cho CI là dùng nền, ngoài cách dùng cá nhân thông thường mà Anthropic tính cho gói. Một lượt
duyệt mỗi lần đẩy commit là mức vừa phải, nhưng muốn yên tâm thì dùng API key.

## Xử lý issue và PR của người khác: xác minh, rồi làm tốt hơn (từ 2026-11-26)

Chủ repo chốt 26/11/2026: issue hay PR của người khác phải được xác minh là lỗi thật trước. Lỗi thật
thì làm bản tốt hơn PR được gửi, không merge nguyên si, và trải nghiệm phải hợp với số đông, không may
đo cho một cá nhân.

- **Xác minh trước.** Đối chiếu từng issue/PR với code `main` hiện tại (trích `file:dòng`): lỗi thật,
  đã sửa rồi, trùng, hay không thuộc repo này (gói Store, plugin riêng của người dùng).
- **Lỗi thật thì làm bản tốt hơn, không merge nguyên si.** Tìm gốc rễ và sửa cho mọi kênh, mọi
  đường tương tự, không chỉ đúng chỗ người báo gặp. PR ngoài có ý hay mà còn hẹp (đoán theo tên
  tool, chỉ một kênh, chỉ một ca) thì viết lại theo hướng chung và ghi công tác giả trong commit.
- **Chỉ đưa vào lõi thứ số đông dùng được.** Yêu cầu riêng của một ngành, một khách (mã số thuế,
  quy trình của một công ty...) thì tách phần dùng chung ra làm tính năng chung; phần riêng để gói
  Store, skill hay plugin của người đó. Không nới cơ chế phân quyền để phục vụ một ca riêng.
- PR ngoài đã đúng, gọn, CI xanh thì merge như thường. PR bị thay bằng bản tốt hơn thì đóng kèm lời
  cảm ơn và đường dẫn tới bản thay thế.

## Lỗi quyền của một bộ não: siết quyền ngay trên bộ não đó, không đổi model (từ 2026-12-14)

Chủ repo chốt 14/12/2026, sau bản sửa đầu của issue #2314 (bot khách chạy Antigravity CLI chạm được hub của chủ, bản
sửa đó chặn Antigravity cho bot rồi cho lượt nhảy sang model kế tiếp): khi một bộ não có lỗ về quyền hay cách ly,
cách sửa là giới hạn quyền của CHÍNH bộ não đó trên đúng đường đó, để nó vẫn chạy được với quyền đúng mức.

- **Không làm:** từ chối bộ não người dùng đã chọn ("CLI này chưa dùng được cho ..."), hay tự chuyển lượt sang model
  khác để né lỗi. Người dùng chọn model là chọn có chủ ý; đổi model sau lưng họ, hay bắt họ đổi, là lấy đi lựa chọn đó.
- **Làm:** tìm lớp chặn có thật của chính bộ não đó và dựng rào ở đó. Thứ tự nên thử:
  1. Cấu hình riêng cho từng lượt mà engine nhận (cờ, file cấu hình riêng, tham số phiên như `mcpServers` của
     `agy acp`), thay vì file dùng chung của máy.
  2. Cổng duyệt từng lần gọi công cụ do Javis trả lời (`can_use_tool` của Claude, `session/request_permission` của
     ACP), từ chối mọi thứ ngoài mức quyền.
  3. Thư mục làm việc trống riêng, HOME riêng, môi trường không mang bí mật.
  4. Lưới cuối (tripwire): thấy công cụ ngoài phạm vi trong luồng sự kiện thì cắt lượt ngay, bỏ chữ đã sinh, báo
     chủ; vẫn trên cùng model.
- **Chỗ nào chưa đo được trên CLI thật** thì ghi rõ là chưa đo trong chú thích và mô tả PR, kèm cách chủ kiểm trên
  máy thật, chứ không lấy đó làm lý do chặn bộ não.
- **Không thuộc luật này:** đường dự phòng khi hết hạn mức hay nhà cung cấp quá tải mà CHỦ đã bật (ví dụ
  `quota_fallback` của bot). Đó là lựa chọn của chủ cho chuyện hết lượt, không phải cách né một lỗ quyền.
- `REVIEW.md` coi việc chặn bộ não hay đổi model để né lỗi quyền là lỗi `important`.

## Số phiên bản: PR KHÔNG tự chọn số (từ 2026-11-04)

Trước đây mỗi PR tự đặt số, tự sửa `VERSION` và đầu `CHANGELOG.md`. Vài phiên chạy song song là
vài PR cùng sửa đúng mấy dòng đó, nên số liên tục bị giành (0.63.3, 0.63.8, 0.63.10, rồi các số
bỏ trống như 0.442, 0.451, 0.456-0.458), dù đã có quy trình xí chỗ số trước khi code. Chủ repo
chốt 2026-11-04: bỏ hẳn việc PR chọn số.

**Mỗi PR làm đúng một việc:** thêm một file `changelog.d/<slug>.md`, tên không trùng ai. Mẫu ở
`changelog.d/README.md`: dòng `bump: patch` (chỉ sửa lỗi) hoặc `bump: minor` (có gì mới), một
`title` tiếng Anh, khối `## vi` và khối `## en` cùng số nhóm `###`. Kiểm trên máy bằng
`python tools/release.py check`.

- **KHÔNG sửa `VERSION`, `CHANGELOG.md`, `CHANGELOG.en.md`** trong PR.
- **Tiêu đề PR không mang số phiên bản.** Viết thẳng nội dung, ví dụ
  `Fix large Zalo images`. Số nằm trong tiêu đề PR bây giờ có nghĩa là "đang giữ chỗ kiểu cũ", bot
  sẽ né số đó.
- Không cần `git fetch` để dò số, không cần mở PR nháp sớm để xí chỗ.
- Job **Changelog fragment** trong CI đỏ khi PR đổi code mà thiếu file, hoặc file sai mẫu. Thay
  đổi chỉ có tài liệu (`docs/`, file `.md` ở gốc) thì không cần file và không ra bản mới.

**Sau khi merge,** workflow **Release** (`.github/workflows/release.yml`) chạy trên `main`:

1. Đọc `main` mới nhất, mỗi file trong `changelog.d/` thành một số phiên bản riêng, theo thứ tự
   merge. Chép nội dung vào hai file nhật ký, xoá file mảnh, mỗi bản một commit `x.y.z: title (#PR)`.
2. Đưa các commit đó lên `main` qua một PR phát hành `release-bot/...`, merge ngay bằng token của
   chủ repo (`RELEASE_TOKEN`), vì luật bảo vệ `main` không cho đẩy thẳng.
3. Lần merge đó kích hoạt lại workflow, lần này không còn mảnh nào nên nó dừng. Từ 2026-12-01 GitHub
   không build image Docker hay file cài đặt nữa (build trên GitHub Actions cho mỗi bản là phần chạy
   nặng nhất): phiên trên máy cloud build image từ commit phát hành, xem mục cuối tài liệu này.

Workflow chạy lần lượt từng lượt một, nên hai PR merge cách nhau vài giây vẫn ra hai số khác nhau.
Code đè lên nhau (hai PR sửa cùng chỗ) thì vẫn phải rebase như thường, nhưng `VERSION` và nhật ký
không bao giờ là chỗ xung đột nữa.

**Cài một lần (chủ repo):** tạo fine-grained token trên GitHub cho repo `javis-os`, quyền
**Contents** và **Pull requests** là Read and write, lưu thành secret `RELEASE_TOKEN` của repo
(Settings, Secrets and variables, Actions). Thiếu secret thì lượt Release đỏ kèm đúng câu hướng dẫn
này, và các mảnh nằm chờ trên `main`: thêm secret xong bấm **Run workflow** ở workflow Release là
chúng được phát hành hết.

**Chuyển tiếp:** PR mở từ trước, tự sửa `VERSION` theo kiểu cũ, vẫn merge được (CI chỉ cảnh báo).
Nếu bot đã lấy mất số của nó thì phiên đó đánh số lại như trước, lần cuối cùng.

**PR từ người ngoài:** thiếu mảnh thì CI chỉ cảnh báo. Người merge thêm file `changelog.d/` vào
nhánh trước khi merge, hoặc merge xong mở một PR nhỏ chỉ chứa mảnh đó.

## Thiết kế giao diện: đọc `docs/dev/design-style.md` trước (từ 2026-11-15)

Chủ repo chốt 15/11/2026: gom các luật thiết kế đã chốt vào một file để phiên sau làm theo. `docs/dev/design-style.md`
gom các luật đó (chữ, điện thoại, màu, bố cục, nút, câu chữ, trang của gói Store, cách làm việc), có danh sách kiểm
trước khi gửi và bảng những lần đổi ý.

- Việc nào có giao diện (dashboard, trang HTML của gói trong `javis-store`, trang HTML làm cho chủ) thì đọc file đó
  trước khi vẽ, và chạy mục 0 "Kiểm trước khi gửi" trước khi báo xong.
- Màn mới hoặc thiết kế lại: làm bản HTML cho chủ duyệt trước khi code, trừ khi chủ bảo làm thẳng.
- Chủ chốt thêm một luật thiết kế mới thì ghi vào file đó (đúng mục, kèm ngày, viết bằng lời của mình), cùng PR với thay đổi.

## Chữ hiện lên màn hình (từ 0.67.0)

Giao diện chạy bằng tiếng Anh với người dùng trình duyệt tiếng Anh, nên chữ MỚI viết cho màn hình
không được là tiếng Việt trần:

- **Dashboard (JS, HTML):** thêm khoá vào CẢ `dashboard/i18n/vi.json` lẫn `en.json`, gọi `t("...")`
  (hoặc hàm rào `tw()` của file). `tests/js/test_i18n.mjs` đỏ khi một file JS có chữ Việt trong mã
  chạy mà không nằm trong danh sách ngoại lệ dữ liệu.
- **Server:** chữ trả về cho màn hình (lỗi, thông báo, nhãn) viết `localefmt.chu("tiếng Việt",
  "English")`. Không có request (Telegram, việc nền) thì nó theo `ui_lang` của máy.
- **Prompt gửi cho model viết tiếng Anh, MỘT bản cho mọi ngôn ngữ** (chủ repo chốt 15/11/2026, lõi Javis
  chuyển hẳn sang tiếng Anh). Không đi qua i18n, không dịch ra từng thứ tiếng: model trả lời theo ngôn
  ngữ người dùng nhờ khối `# === NGÔN NGỮ ===`. Luật mới, mô tả tool mới viết tiếng Anh; phần cũ còn
  tiếng Việt thì dịch khi PR đụng tới. Giữ nguyên tiêu đề `# === ... ===` (mốc đo token) và tên mà
  chương trình tự viết hay tự đọc (`[Phiên chat: ...]`, `[NGỮ CẢNH GIAO DIỆN: ...]`...).
  `tests/python/test_core_prompt_english.py` canh các khối lõi.
- **KHÔNG dịch:** regex nhận câu người dùng gõ hay nói, log, nội dung ghi vào brain của người dùng.
  Lý do ở `docs/dev/them-mot-ngon-ngu.md`.

## Tên trong mã viết bằng tiếng Anh (từ 2026-11-06)

Chủ repo chốt 06/11/2026: không đặt tên trong mã bằng tiếng Việt, vì đây là dự án quốc tế. Javis có người dùng và người đóng góp
ngoài Việt Nam, họ phải đọc được mã mà không cần biết tiếng Việt.

- **Mọi tên MỚI viết bằng tiếng Anh:** biến, hàm, lớp, hằng số, tham số, tên file và module, tên test. Ví dụ
  `vocabulary`, `fix_vocabulary`, `transcript_fix.py`, không phải `tu_vung`, `tu_vung_sua`, `chinh_nghe.py`.
- **Tên tiếng Việt có sẵn:** không mở PR chỉ để đổi tên hàng loạt. Khi PR sửa một cụm mã, đổi tên cụm đó sang tiếng
  Anh luôn, kèm mọi chỗ gọi và mọi test, trong cùng PR (06/11/2026: cụm `tu_vung` của `nghe_sua.py` thành
  `vocabulary`, `split_vocabulary`, `BASE_VOCABULARY`, `MAX_VOCABULARY`).
- **Không đổi tên những thứ đã thành hợp đồng** khi chưa có đường chuyển đổi: khoá trong file settings, khoá JSON
  mà dashboard hay máy khác đọc (ví dụ `hotwords_goc` của `/voice/options`), tên route, tên tool gửi cho model.
- **Luật cứng từ 2026-11-22** (chủ repo chốt: mọi hàm, mọi biến bằng tiếng Anh, có test
  chặn): `tests/python/test_english_identifiers.py` đỏ khi có tên tiếng Việt MỚI (hàm, lớp, biến,
  tham số, tên file) trong `server/`, `tools/`, `cli/`, `dashboard/`. Tên cũ nằm trong
  `tests/python/english_identifiers_baseline.json`, được ở yên tới khi PR đụng cụm đó. **Không bao giờ thêm tên mới vào
  file mốc để cho xanh**, viết bằng tiếng Anh. Đổi tên xong không cần sửa file mốc.
- **Không phải là tên nên không theo mục này:** chữ hiện lên màn hình (đi qua i18n, xem mục trên), prompt gửi cho
  model (tiếng Anh, xem mục trên), regex nhận câu tiếng Việt người dùng nói, nội dung ghi vào brain.

## Chữ giải thích gập vào nút (i) (từ 0.214.0)

Chủ repo chốt 18/10/2026: lời giải thích gập vào nút (i), không xổ hết ra ngoài trang. Luật cứng cho MỌI màn hình của dashboard:

- **Ngoài mặt chỉ để thứ cần nhìn và cần bấm:** tiêu đề, nhãn, trạng thái, số liệu, ô nhập, nút. Một dòng phụ ngắn
  (tới khoảng 100 ký tự, một câu) được đứng ngoài nếu thiếu nó người ta không biết bấm gì.
- **Câu giải thích dài hơn thế** (vì sao, lưu ý, cách làm từng bước, rủi ro, khác nhau giữa hai lựa chọn) **nằm trong
  nút (i)**: `JavisInfo.btn(t("info.more"))` cạnh tiêu đề hoặc nhãn, `JavisInfo.body(...)` ngay sau, hoặc
  `JavisInfo.pair(html, nhãn)` khi không có tiêu đề để đứng cạnh (`dashboard/info-tip.js`). HTML tĩnh dùng cùng hai lớp
  `info-i` / `info-body`, mẫu ở đầu file đó. Bấm mới mở, trong một popup cạnh nút (điện thoại: bảng từ dưới lên), không xổ ra trong trang (chủ repo 29/10/2026). Khối `info-body` chỉ là nguồn chữ cho popup và luôn ẩn.
- **Không gập:** lỗi và câu xác nhận hiện ra sau khi người dùng bấm (họ đang chờ đúng câu đó), placeholder, nội dung
  người dùng mở ra để đọc (nhật ký cập nhật, nội dung chat, ghi chú). Cảnh báo về tiền hay mất dữ liệu: để ngoài một câu
  ngắn nói rủi ro, phần giải thích vẫn vào (i).
- **Mô tả do server gửi** (plugin, kênh): thẻ hiện tối đa hai dòng, đầy đủ trong (i).
- `tests/python/test_info_tip_rule.py` đỏ khi một chuỗi trên 100 ký tự được vẽ ra mà không nằm trong khối (i). Chuỗi
  dài hợp lệ (lỗi, xác nhận...) ghi vào `tests/python/info_tip_allow.json` kèm lý do; đừng ghi một lời giải thích
  vào đó để cho qua test.

## Không lặp lại tiêu đề trang (từ 0.432.0)

Chủ repo chốt 01/11/2026: không lặp lại tiêu đề trang, vì tốn chỗ mà không thêm thông tin. Từ 14/12/2026 chủ repo bỏ luôn
thanh tiêu đề chung (`.cview-head`: biểu tượng, tên trang, một dòng mô tả) ở MỌI trang: ai bấm vào trang từ menu đều đã biết
mình ở đâu, và trên điện thoại thanh đó chiếm một phần bảy màn hình. Tên trang giờ chỉ nằm ở menu, nên:

- **Thân trang không vẽ lại tên trang**, kể cả khi kèm một câu khẩu hiệu ("Webhook: sự kiện bên ngoài gọi Javis làm
  việc" ngay dưới tiêu đề "Webhook" là sai). Mở trang là vào thẳng thứ cần nhìn: số liệu, danh sách, nút bấm.
- Nút (i) từng đứng cạnh cái tiêu đề thừa thì dời sang cạnh nút hành động chính, hoặc dùng `JavisInfo.pair(html, nhãn)`
  với một nhãn nói đúng nội dung bên trong ("Cách lấy cookie").
- Tiêu đề thẻ bên trong trang phải mang thông tin mới (một con số, một trạng thái), không nhắc lại tên trang hay tên tab.
- Đừng thêm lại `.cview-head`, cũng đừng vẽ một dòng tiêu đề thay thế ở đầu thân trang (`tests/js/test_no_page_heading.js`).
  Trang đã có tiêu đề riêng trong bố cục của nó (Nhiệm vụ, Hội thoại, Nhóm, Plugins) thì giữ như cũ.
- Dòng mô tả `page.<id>.sub` vẫn ở trong từ điển vì menu của linh vật dùng nó.
- Tiết kiệm chỗ nói chung: phần tổng quan đầu trang giữ một hàng thấp, cái gì bấm mới cần thì mở trong popup thay vì
  xổ xuống đẩy cả trang.

## Khung chat: sửa một chỗ là rà và đồng bộ mọi màn (từ 2026-11-05)

Chủ repo chốt 05/11/2026: đổi giao diện khung chat thì rà và đồng bộ mọi màn khác trong cùng lần. Lý do: lần đổi mic thành kiểu máy ghi âm chỉ làm ở ô chat chính, chủ phải nhắc thêm một lượt cho trang
Nhóm và trang Hội thoại.

- Đổi cách khung chat trông hoặc chạy (ô nhập, nút mic, nút gửi, đính kèm, Enter, trích dẫn, thẻ tin nhắn...) thì
  **trong cùng PR** phải áp cho mọi màn có khung chat tương tự, không đợi chủ nhắc.
- Các màn hiện có: chat chính (`app.js`, `composer-dictate.js`), Nhóm (`teams.js`), Hội thoại/Chatbot
  (`conversations.js`). Mic đọc chữ dùng chung `dictate.js`: tìm mọi chỗ gọi bằng `grep -n "JavisDictate" dashboard/*.js`.
  Có màn chat mới thì thêm tên vào danh sách này.
- Tự nhảy số thứ tự khi xuống dòng (`chat-list.js`, từ 11/11/2026) chạy bằng MỘT bộ nghe chung, nhận ô chat qua danh
  sách `BOXES` trong file đó. Có ô chat mới thì thêm selector của nó vào `BOXES`, kèm một dòng kiểm trong
  `tests/js/test_chat_list_continue.js`.
- Màn nào cố ý để khác thì ghi lý do trong mô tả PR, và nói rõ với chủ.
- Thêm test cho từng màn đã đổi, để lần sau lệch là CI đỏ.

## Tính năng Zalo mới vào plugin `zalo-extras`, không tạo plugin mới (từ 2026-11-08)

Chủ repo chốt 08/11/2026: tính năng Zalo mới vào plugin Zalo có sẵn, không tạo plugin mới. Lý do: mỗi tính năng Zalo từng đẻ thêm một plugin (gửi ảnh, nhóm, đọc ảnh, kết bạn), trang Plugin bị phân mảnh
thành bốn mục cho một thứ chủ coi là một. Gói `javis.zalo` 2.0.0 (kho `javis-store`) đã gộp cả bốn thành MỘT plugin.

- Tool Zalo mới mà MCP của javis-zalo chưa có thì viết trong gói `javis.zalo` của `javis-store`, vào plugin
  `packs/javis.zalo/plugins/zalo-extras/`: thêm hàm vào module đúng mảng (`send_media.py`, `group.py`,
  `read_images.py`, `friend.py`), hoặc một module mới cạnh đó rồi thêm tên vào `_PARTS` trong `plugin.py`. Thêm tên
  tool vào `tools` của `plugin.yaml`, nâng số bản của plugin và của gói cùng nhau.
- **Không tạo thư mục plugin Zalo thứ hai**, trong gói đó hay trong `system/plugins/` của lõi.
  `tests/javis.zalo/test_zalo_extras.py` của kho đỏ khi gói có thêm thư mục plugin, mất một tool hay một tool bị đổi
  mức quyền.
- Mỗi tool tự khai mức quyền khi đăng ký (`min_mode`): đọc là `readonly`, ghi vào brain là `safe`, gửi hay đổi gì trên
  Zalo là `full`.
- Không thuộc luật này: phần lõi của kênh Zalo (đăng nhập QR, vòng đọc Hộp thư, bot trả lời) vẫn nằm trong
  `server/zalo_*.py` như trước. Luật chỉ nói về tool mới cho model gọi.

## Chuyển một plugin từ lõi sang Javis Store (từ 2026-12-31)

Plugin ít người dùng thì ra gói trên Store, nhưng người đang dùng không được mất nó chỉ vì bấm Cập nhật. Cách làm, theo
đúng thứ tự:

1. **Gói lên Store trước.** Plugin trong gói mang **slug khác** plugin cũ (trình cài từ chối gói có plugin trùng slug với
   plugin đi kèm app) và **giữ nguyên tên tool**, nên máy có cả hai vẫn chỉ thấy mỗi tool một lần. Plugin có dữ liệu
   riêng thì lần nạp đầu **chép** dữ liệu cũ sang (không chuyển, để lùi bản vẫn còn).
2. **Lõi sau.** `git mv system/plugins/<slug> system/plugins-moved/<slug>` rồi thêm một dòng vào `MOVED` trong
   `server/moved_plugins.py`: gói nào thay, và máy nào tính là đang dùng (có kết nối của nó, hoặc chủ từng gạt công tắc).
   Máy đang dùng vẫn nạp bản trong `plugins-moved` cho tới khi cài gói; máy khác không thấy plugin đó nữa.
3. Thêm ca của plugin mới vào `tests/python/test_moved_plugins.py`: đang dùng, không dùng, đã cài gói, đã gỡ gói, đã gỡ
   plugin.
4. Không tự tải hay tự cài gói thay người dùng. Xoá hẳn một thư mục trong `plugins-moved` là lấy plugin đó khỏi những máy
   chưa cài gói, nên chỉ làm khi chủ repo chốt.

Skill hệ thống thì đơn giản hơn: bỏ khỏi `.claude/skills` là brain mới không nhận nữa, brain đã có thì giữ bản của mình
(`system_sync` không xoá). Nội dung skill trong gói phải **giống hệt** bản lõi vừa bỏ, để cài gói vào brain đã có thì gói
nhận luôn bản đó thay vì đẻ thêm `<slug>-2`.

## Gói Store có chữ ký và bản trước (E3a, từ 2026-12-18)

Luật ở `server/pack_signing.py` (đầu file viết đủ), việc giữ và trả bản ở `pack_install.py`.

- **Chuỗi được ký:** `javis-pack:v1:<id>:<version>:<sha256 hex thường của tệp zip>`, byte UTF-8, không xuống dòng,
  Ed25519 thuần (RFC 8032). Có id và phiên bản trong chuỗi nên chữ ký của gói A 1.0 không dùng được cho gói B hay A 2.0.
- **Chỗ để trong danh mục kho:** `download.sig` (base64 của 64 byte) và `download.key_id`, cạnh `download.sha256`.
  `packs_store._lam_sach` giữ hai trường này; trường khác vẫn bị bỏ.
- **Khoá tin:** `BUILTIN_KEYS` trong `pack_signing.py` (rỗng tới khi máy chủ giấy phép CL5 công bố khoá của kho) cộng
  biến môi trường `JAVIS_PACK_KEYS="key_id=base64,..."` (khoá công khai thô 32 byte) cho test và kho tự dựng. Mục sai
  dạng bị bỏ và ghi log, không bao giờ được tin.
- **Chưa có khoá nào:** mọi thứ như cũ (chỉ đối chiếu sha256), màn hình không hiện gì mới.
- **Có khoá:** gói từ kho (trang gửi `expect_sha256`, hoặc id hay địa chỉ tải có trong danh mục) phải có chữ ký hợp lệ
  của khoá tin trên chính id, phiên bản và sha256 của tệp tải về, không thì `/packs/install-url` từ chối (cài và cập
  nhật đều qua đây), xoá bản soi, ghi `pack_signature_refused` vào nhật ký bảo mật. Từ chối thì đọc lại danh mục một
  lần trước khi chốt, để danh mục cache cũ không chặn oan.
- **Tệp tự tải lên hoặc link ngoài kho:** không bị chặn vì thiếu chữ ký, chỉ ghi "chưa xác minh" và màn hình đồng ý
  hiện thêm một khối cảnh báo. Không bao giờ cài im lặng.
- **Bản trước:** cập nhật xong, bản bị thay chuyển sang `packs-previous/<id>/pack/` (cạnh `packs/`, không bao giờ nạp)
  kèm hàng sổ cài của nó ở `ledger.json`. Mỗi gói giữ đúng một bản. Không giữ khi cài lại cùng số bản, khi gói thả tay
  (không có hàng sổ) hay khi gói đổi mã (`replaces`). Dữ liệu (`plugin-data/`, sổ năng lực trong brain) dùng chung mọi
  bản, không chép, không đụng. Gỡ gói thì xoá luôn bản trước.
- **Cập nhật hỏng:** lỗi ở bước sau khi đặt tệp (đổi mã, ghi sổ) hoặc bản mới không nạp được trong khi bản cũ nạp được
  thì bản cũ về chỗ cùng hàng sổ của nó, trả `restored: true`.
- **Quay lại:** `POST /packs/rollback {id}` (owner) đổi chỗ hai bản; bản mới hơn thành bản giữ lại nên đi tiếp lên được.
  Công tắc bật tắt giữ như hiện tại, hàng sổ trả về mang lại digest mã của chính bản đó, nên tệp bị sửa lúc nằm chờ
  thì plugin host vẫn từ chối. Không còn bản giữ thì trả 404. Nút "Quay lại bản trước" nằm trong cửa sổ Xem chi tiết của
  gói (từ 28/12/2026, trước đó nằm trên thẻ), khi `previous_version` có giá trị.

## Cửa sổ Xem chi tiết của một gói trên Store (từ 2026-12-28)

- **Thẻ chỉ có một hàng hai nút:** nút chính (Cài đặt, Cập nhật, Gỡ, Bật, Mua) và "Xem chi tiết" (`packs.js`, `theKho`).
  Thêm việc mới cho gói thì đặt trong cửa sổ, không thêm hàng nút vào thẻ: thẻ có thêm hàng sẽ cao lệch với thẻ bên cạnh.
- **Đã cài thì đọc từ máy:** `GET /packs/details?id=` (chỉ chủ) trả quyền, công cụ theo mức, kết nối, kênh và những gì gói
  đặt vào brain, lấy từ thứ Javis đã nạp (`server/pack_details.py`). Dịch vụ có sẵn trong Javis thì thêm `app=1`.
- **Chưa cài thì chỉ nói điều kho công bố** (có chạy mã không, kết nối, kênh). Không đoán quyền: màn đồng ý cài vẫn là chỗ
  liệt kê đầy đủ trước khi cài.
- Phần vẽ nằm ở `dashboard/pack-details.js`, không đụng DOM nên thử được bằng Node.

## Thêm đường API: khai ai được dùng (từ 2026-12-14)

Mỗi đường API có một loại trong `server/route_access.json`: `owner` (chỉ chủ), `admin`, `member`, `plugin` (đường
riêng của plugin dưới `/ext`) hoặc `public` (không cần đăng nhập). Đường chưa khai thì coi là `owner`.

- Thêm hoặc bỏ một đường: chạy `python tests/python/test_route_access.py --update` và commit file `.json` cùng thay
  đổi đó. Đường mới được ghi là `owner`; chỉ đổi sang loại khác khi đường đó thật sự dành cho người không phải chủ.
- `public` phải khớp với danh sách đường miễn đăng nhập của `_auth_guard` trong `server/main.py`; test đỏ khi lệch.
- Không tự kiểm quyền trong từng đường. Hỏi một chỗ: `access.allowed(identity.of(request), <loại>, ...)`. Người gọi
  không rõ là ai thì `identity.of` trả `NOBODY`, không bao giờ là chủ.

## Kết nối và tài khoản không phải chủ (từ 2026-12-14)

Kết nối (MCP) mặc định là của chủ. Tài khoản khác chỉ dùng được kết nối đã được cấp, hỏi qua
`access.connection_level(user_id, connection_id)`: trả `readonly`, `safe`, `full` hoặc rỗng (chưa cấp).

- Trung tâm kết nối áp trần này ở hai chỗ trong `server/mcp_hub.py`: lúc dựng danh sách tool
  (`_discover_all_cached`) và lúc gọi (`_guard`). Thêm một đường mới cho model chạm vào kết nối thì phải đi qua
  route đã bọc `_guard`, không gọi thẳng `mcp_client`.
- Ai đang gọi lấy từ lượt do máy chủ gắn (`_hub_account`, đọc `turn_context`), không đọc từ header.
- Tool chưa khai loại trong catalog thì với tài khoản không phải chủ coi là ghi. Connector mới nên khai `tool_meta`
  đầy đủ để mức Chỉ đọc còn dùng được.
- Plugin quản lý người dùng trả lời câu hỏi `{"need": "member", "kind": "connection", "connection", "level"}` qua
  `ctx.register_permission_provider`. Chỉ `True` mới là được.
- Kết quả tool lưu lại (`tool_result_store`, ref `tr_...` mà `javis_query` đọc) ghi tài khoản của lượt đã lưu (2026-12-17).
  Chủ đọc mọi kết quả; tài khoản khác chỉ đọc kết quả của chính nó, hoặc của kết nối nó đang được cấp
  (`access.connection_level` trên `conn_id`). Biết ref của người khác không mở được gì. Chỗ mới gọi `get` thì để
  `reader` mặc định (đọc từ lượt) hoặc truyền đúng tài khoản của lượt.
- Tài khoản không phải chủ không có công cụ plugin nào (`plugins_host._make_call` chặn lúc gọi, hub bỏ khỏi danh
  sách) và không có `OWNER_ONLY_TOOLS`, trừ các công cụ đã mở có chủ đích: `inbox_find` và `inbox_reply` của plugin kèm
  app `inbox-reply` (C6, mục "Hộp thư khách của tài khoản" bên dưới), `javis_task` và `javis_schedule` của plugin kèm
  app khi nhà cấp quyền cho việc nền (C7, mục "Việc nền của tài khoản" bên dưới). Lý do: việc plugin tạo ra phải ghi
  người tạo và lần chạy phải đóng dấu người đó, không thì lần chạy sau mang quyền của chủ. Mở thêm công cụ nào thì theo
  đúng mẫu đó: danh sách tên kèm slug và nguồn plugin, hỏi lại quyền ở mỗi lần gọi, ghép bằng "hoặc" với các danh sách
  đã có ở cả `_make_call` lẫn `mcp_hub._discover_all_cached`.
- Trần này chưa đủ khi lượt của tài khoản đó có shell hoặc engine của nó cầm khoá chung của máy (`hub_token`): khoá
  chung không kèm lượt là quyền của chủ. Đường chat bị nhốt cho tài khoản không phải chủ (D3) phải tắt shell và đưa
  cho engine cấu hình chỉ mang khoá riêng của lượt, không mang `hub_token`. Công cụ ghi file của tài khoản đó cũng
  không được ghi vào `Javis/loops/`: vòng lặp là file thường và chạy trong lượt không đóng dấu, tức quyền của chủ.

## Loại câu hỏi phải khai (C1, từ 2026-12-20)

Nền của mô hình phân quyền Javis Business bản 4 (duyệt 2026-12-20). Từ đây, loại câu hỏi MỚI chỉ hỏi nhà cấp quyền
khi nó đã khai loại đó: `ctx.register_permission_provider(fn, kinds=["inbox", "spend"])` (tham số tuỳ chọn, cuối;
`access.set_provider(fn, name, kinds)`). Loại không khai thì lõi tự trả câu dự phòng, không hỏi: nhà cấp quyền viết
trước khi có loại đó trả "không" cho thứ nó không biết, hỏi nó là bỗng dưng chặn thứ vốn chạy được. Loại CŨ (`route`,
`connection`, `brain`, `brain_write`, `channel`, `model`, `engine`...) vẫn hỏi y như trước, khai hay không.

- `inbox`: `access.inbox_level(who, channel_account_id)` hỏi thêm `channel_account` và `level` (`reply` rồi `view`),
  trả `"reply"`, `"view"` hay `""`. Không khai: `""` (như hôm nay, tài khoản chưa có hộp thư). `channel_account` là
  id của bảng `channel_accounts` trong `conversations.py`, dạng `"<kênh>:<external_account_id>"` (ví dụ
  `"telegram:123456"`), chuyển nguyên văn. Id rỗng là `""` với mọi người, kể cả chủ.
- `background`: `access.background_level(who)` hỏi thêm `level` (`loop` rồi `reminder`), trả `"loop"`, `"reminder"`
  hay `""`. Không khai: `""` (tài khoản chưa có công cụ tạo nhắc lịch hay vòng lặp).
- `share`: `access.share_allowed(who, what)` hỏi thêm `what` (`link` hoặc `export`), trả có/không. Không khai: không
  (các route chia sẻ, xuất file đang chỉ của chủ).
- `spend`: `access.spend_limit(who)` không hỏi thêm khoá nào, trả USD mỗi ngày hoặc `None` là không giới hạn. Không
  khai: `None` (gói cũ không bao giờ chặn chat).
- `brain_admin` (2026-12-30): `access.brain_admin(who, brain)` hỏi thêm `brain`, `brain_kind`, `sub_brain_of`, trả có/không.
  Không khai: không. Chỉ hỏi khi tài khoản đang mở được brain đó và ghi được vào đó; Sub Brain riêng của một người thì luôn
  không. Xem mục "Người quản trị một brain".
- `view_as` (2026-12-31): `access.view_allowed(who, person)` hỏi thêm `person`, trả có/không: `who` mở được màn hình của
  `person` không. Không khai: không. Chủ xem được mọi người trừ chính mình; không ai xem được chủ hay chính mình; hai câu đó
  lõi tự trả, không hỏi. Xem mục "Xem như một tài khoản".
- `team` (2026-12-31): `access.team_rights(who, team_id, brain, **about)` hỏi thêm `team`, `brain`, trả một dict các quyền
  `access.TEAM_ACTIONS` (chỉ `True` mới là được) và `role` (`lead`, `member`) cho nhãn. Trả `None` cho team gói không giữ:
  lõi áp luật cũ của chính nó. Không khai: không quyền nào. Xem mục "Một trang Team cho mọi người".
- Mọi câu hỏi mang đủ khoá chung (`version`, `user_id`, `via`, `need: "member"`, `kind`); thêm loại, thêm khoá nên
  `QUESTION_VERSION` giữ nguyên. Cấp bậc hỏi từ trên xuống như `connection_level`; chỉ `True` mới là được.
- `who` là mã tài khoản hoặc `identity.Principal`. Chủ luôn được tối đa (`"reply"`, `"loop"`, có, `None`). `NOBODY`,
  mã sai, tài khoản đã khoá hay đã xoá, và mọi tài khoản khi chưa cài nhà cấp quyền (D12) không được gì: `""`, `""`,
  không, hạn mức `0.0`. Câu dự phòng chỉ áp cho tài khoản đang mở khi nhà cấp quyền đã cài mà không khai loại đó.
- `share` là MỘT loại với trường `what`, để gói khai chia sẻ một lần; `what` ngoài `link`, `export` là không, kể cả
  với chủ (kiểm đầu vào trước khi xét chủ).
- `spend` trả số chứ không trả có/không: số thực hữu hạn từ 0 trở lên (int, float, Decimal, Fraction, số numpy) là
  hạn mức theo USD, nên `1` là một đô còn `True` là không giới hạn (vô cực cũng vậy); còn lại (`False`, `None`, chữ,
  số âm, NaN, số quá lớn cho float) là `0.0`, để nhà cấp quyền quên `return` thành dừng chứ không thành thả cửa. `access.spend_state(who, spent_today)` trả `ok`, `warn` (từ 80%, `SPEND_WARN_RATIO`) hay `stop` (chạm hạn mức;
  hạn mức 0 là dừng ngay); `access.spend_verdict(limit, spent)` là phần tính thuần. Việc đếm tiền đã tiêu làm ở C3.
- Nhà cấp quyền ném lỗi: `""`, `""`, không, và `0.0` cho `spend` (chỉ xảy ra khi đã khai, vì loại không khai không bao
  giờ được hỏi). Lỗi trong lõi khi tính hạn mức: `0.0` nếu đã khai `spend`, ngược lại `None`, để gói cũ không chặn chat.
- `background`: áp ở `server/account_background.py` (C7, mục "Việc nền của tài khoản" bên dưới). Việc Kanban đã xếp
  của tài khoản chỉ nằm chờ theo loại này khi nhà cấp quyền đã khai `background` mà trả `""`; không khai thì việc
  Kanban y như trước (ghi tài khoản qua `identity.creator`, chạy dưới tên tài khoản, `tasks._account_hold_reason`).
- Tập đã khai: `access.provider_kinds()` (rỗng khi không có nhà cấp quyền hay không khai gì). Cài lại thay cả tập,
  gỡ plugin là quên. `kinds` là danh sách tên; một chuỗi đơn là một loại. Tên lõi không biết vẫn giữ (cho lõi mới hơn)
  kèm một dòng cảnh báo trên stderr, vì thường là gõ nhầm. Ô nhà cấp quyền là một bộ `(fn, tên, loại đã khai)` gán một
  lần dưới khoá, nên lúc nạp lại không bao giờ ghép `fn` cũ với tập loại rỗng.
- Liệt kê loại bằng tên, đừng truyền chính `access.DECLARED_KINDS`: lõi sau thêm loại mới thì gói đó bỗng "khai" cả
  loại nó không biết trả lời, mất câu dự phòng.
- Gói phải chạy cả trên lõi cũ (chưa có `kinds`) thì dò tính năng:
  `try: ctx.register_permission_provider(fn, kinds=[...])` rồi `except TypeError: ctx.register_permission_provider(fn)`.
  Lõi cũ không hỏi loại mới nào, nên đường lùi không mất gì.
- Chỗ áp quyền đến cùng tính năng ở các việc C3 đến C8; hợp đồng plugin (`plugin_api.contract()`) đã ghi các loại,
  khoá và cấp bậc mới. `inbox` đã áp ở C6 (mục "Hộp thư khách của tài khoản"), `background` ở C7 (mục "Việc nền của
  tài khoản"); hai loại còn lại chưa chỗ nào gọi ngoài test (`tests/python/test_access_kinds.py`).

## Người quản trị một brain (từ 2026-12-30)

Nhà cấp quyền có thể nói một tài khoản quản trị một brain (loại `brain_admin`). Tài khoản đó cài đặt những gì thuộc
ĐÚNG brain ấy; mọi route của chủ vẫn chỉ của chủ. Không có nhà cấp quyền, nhà cấp quyền không khai loại này, hay nó ném
lỗi: mọi route dưới đây từ chối mọi tài khoản, và phía chủ không đổi gì.

- **Một danh sách, đóng sẵn**: `brain_admin.ROUTES` (`server/brain_admin.py`) là toàn bộ những gì mở ra, đều dưới
  `/me/brain`. `server/routes/brain_admin.py` đăng ký một route không có trong danh sách là server không khởi động;
  `tests/python/test_brain_admin.py` so danh sách với `route_access.json` và bảng route.
- **Hỏi theo thứ được chạm vào, không theo tên trang gửi lên**: lấy bản ghi (bot, tài khoản bot, kết nối) trước, rồi hỏi brain
  của CHÍNH bản ghi đó (`Places.of_bot`, `of_account`, `of_connection`), ở mỗi request. Brain tra bằng `main._member_brain`
  (brain lạ là từ chối), không bao giờ bằng `_brain_root` (brain lạ thành brain mặc định). Không có và không được phép là
  cùng một câu trả lời 404.
- **Chatbot**: chỉ hai mức chỉ đọc (`brain_admin.LEVELS`), chỉ các trường trong `BOT_FIELDS`; trường lạ là từ chối cả yêu cầu.
  Bot, cộng sự và mọi tài khoản bot của nó phải cùng thuộc brain đó. Bot chủ đã nâng lên mức làm được việc, có ngoại lệ
  nâng mức, hay trực một tài khoản ngoài brain thì là của chủ (`bot_kept`): người quản trị thấy tên, không sửa được, vì
  mở rộng ai được nói chuyện với một bot Toàn quyền là trao cả máy.
- **Tài khoản bot**: chỉ kênh dán token là xong (`CHANNELS`: Telegram, Zalo Bot, Slack). Token không bao giờ trả lại. Brain của
  tài khoản không đổi được. Token đã dùng ở chỗ khác thì từ chối mà không nói ở đâu. Tài khoản mà một bot chủ giữ (`bot_kept`)
  hay bot của brain khác đang trực thì chỉ chủ đổi được khoá (`account_held`), không thì bot Toàn quyền đó sang tay người
  giữ token mới. Bot chỉ đọc và tài khoản bot chủ đã tạo trong brain đó thì người quản trị sửa, thay khoá, xoá được như chủ:
  giao brain là giao cả chúng.
- **Kết nối**: chỉ thẻ trong kho có địa chỉ https cố định và nhận khoá dán vào (`connector_open`). Không lệnh chạy trên máy,
  không địa chỉ tự gõ, không đăng nhập OAuth của chủ. Bản ghi mang `brains: ["<tên brain>"]`, ghi một lần lúc tạo.
  `mcp_store.for_brain` lọc ở hub (danh sách tool đã cache theo từng brain). Không có khoá `brains`: dùng chung như trước nay,
  và `for_brain` trả lại đúng danh sách cũ mà không hỏi gì. Có khoá mà rỗng hay hỏng: không brain nào, không phải mọi brain.
  Chỗ mới nào đọc `mcp_store.resolved()` hay `list_connections()` để DÙNG kết nối thì phải lọc qua `for_brain`, và trong
  hub thì qua `mcp_hub._used_in` (thêm luật `made_by` ngay dưới).
- **Ai tạo** (`server/made_by.py`): bot, tài khoản bot và kết nối do tài khoản đó tạo mang `made_by: {"id", "created"}`.
  Không có khoá này là của chủ, và không luật nào dưới đây chạm tới. Người quản trị dán khoá của mình vào, đổi mức hay đổi
  tên một kết nối chủ đã nhận thì nó lại là của người đó.
- **Thức hay nghỉ**: bản ghi đó chỉ chạy khi người tạo còn quản trị brain (`access.brain_admin`, đúng tài khoản, đúng
  `created`), hỏi lúc bật bot, đầu mỗi lượt (`chatbot_runtime._asleep`), một lần nữa sau khi soạn xong và sau quãng chờ trước khi gửi, mỗi 30 giây
  (`check_makers`), và ở hub lúc liệt kê lẫn lúc gọi. Hết quyền thì nghỉ: bot không đọc không trả lời, kết nối không
  dùng, không xoá gì. Có lại quyền là chạy tiếp. Bot của chủ đang trực một tài khoản bot như vậy thì chỉ nghỉ trên tài khoản đó.
- **Chủ nhận**: chủ bật hoặc lưu một bot, tài khoản bot là khoá `made_by` mất và nó là của chủ (`take_over`). Kết nối thì
  cần nút **Nhận dùng** ở trang Ứng dụng (`POST /connect/update` với `take_over: true`), hoặc bật, lưu lúc nó đang nghỉ.
  Trước đó lượt, việc nền và bot của chủ không dùng kết nối này (`mcp_hub._not_ours`): nội dung nó trả về là của người
  khác. Quản trị viên kế tiếp của brain bật hay lưu một thứ đang nghỉ thì nó thành của người ấy (`made_by.wake`).
- **Xoá brain**: cả hai đường (`main.delete_brain`, `git_brain._apply_tombstones`) gọi MỘT hàm `made_by.brain_deleted`:
  tắt và đánh dấu `gone` những gì tài khoản tạo cho brain đó, dừng bot, báo plugin (`ctx.on_brain_deleted`). Bot và tài khoản
  bot của chính chủ ở brain đó chạy y như trước, chỉ thêm khoá ngầm `old_brain`; kết nối chủ đã nhận thì tắt và thành kết
  nối thường của chủ. Người quản trị một brain làm lại trùng tên không thấy gì của brain cũ, kể cả nhật ký và hộp thư
  (`made_by.past`), cho tới khi chủ lưu hay bật lại thứ đó ở brain mới. Bot như vậy không bao giờ trả lời bằng brain mặc định;
  chủ thấy nó ở brain mặc định, bấm Sửa rồi lưu là dùng lại được.
- **Nhật ký và hộp thư đi theo tài khoản kênh**: dòng nhật ký bot và dòng chờ duyệt mang `acc` (`<kênh>:<id>`). Người quản
  trị chỉ thấy dòng của tài khoản kênh mà nó được xem hộp thư (`brain_admin.Inboxes`), không theo bot. Dòng không có `acc`
  (cũ, hoặc không rõ) chỉ chủ thấy. Chỗ mới ghi nhật ký bot thì ghi qua `chatbot_runtime._log_turn`.
- **Tên brain**: `brain_label.free_for_account` so tên mới với nhãn và tên thư mục của mọi brain khác, bỏ hoa thường, dấu,
  chữ rộng, và không nhận tên trộn hai hệ chữ trông giống nhau. Từ chối bằng một câu chung, không lộ tên brain khác.
- **Trần và nhật ký bảo mật**: trần số bot, tài khoản, kết nối đếm trong khoá của kho. Mỗi thay đổi thật là một dòng
  `brain_changed_by_account`, tối đa `MAX_NOTES` dòng mỗi giờ mỗi tài khoản.
- **Lỗi kỹ thuật không ra trang này**: chữ lỗi của engine có thể nêu khoá và gói của chủ. Trang chỉ biết "lượt này lỗi". Chữ
  lỗi của dịch vụ về khoá vừa dán thì cắt ngắn và bỏ khoá ra.
- Trang: `dashboard/member-brain.js` (nhóm nạp chậm `memberbrain`), là trang Cài đặt của tài khoản đó; menu hiện khi
  `GET /me/brain/managed` có brain. Test: `tests/python/test_brain_admin.py`, `tests/js/test_member_brain.js`,
  `tests/python/test_ket_noi_dung_chung_moi_brain.py`.

## Hộp thư khách của tài khoản (C6, từ 2026-12-20)

Tài khoản không phải chủ đọc và trả lời hội thoại khách của các tài khoản kênh (bot Telegram, nick Zalo, Page...) mà
nhà cấp quyền cho, theo từng tài khoản kênh: `access.inbox_level` trả `view` (chỉ đọc) hay `reply` (đọc và trả lời).
Một chỗ hỏi: `server/account_inbox.py` (`levels`, `accounts`, `conversation_level`). Nhà cấp quyền không khai loại
`inbox` thì tài khoản không có gì, kể cả khi nó trả có cho mọi câu khác.

- Route member hẹp, không mở các route `/conversations/*` của chủ: `GET /me/customer-inbox` (danh sách mới nhất trước,
  trang theo `offset`, `account` lọc một tài khoản kênh, kèm các tài khoản kênh và mức của tài khoản trên từng cái),
  `GET /me/customer-inbox/{conv_id}/messages` (trang ngược theo `before`), `POST /me/customer-inbox/{conv_id}/reply`
  (chỉ mức `reply`, chỉ chữ). Hội thoại không được xem trả 404 như không tồn tại; chủ gọi nhận 400. Không route nào đánh
  dấu đã đọc (số chưa đọc là của chủ). File `server/routes/account_inbox.py`.
- Trả lời đi đúng đường của chủ (`routes.conversations.owner_reply`), với `take_over=False` (không giành cuộc chat khỏi
  bot), `via="member"` (thống kê đếm là trả lời tay), tên hiển thị của tài khoản và `metadata.by_user`. Chặn, rời nhóm,
  xoá trên nền tảng, tiếp quản, đổi chế độ AI, nhãn, ghi chú, file vẫn chỉ của chủ.
- Công cụ trong lượt chat của tài khoản: hub cho đúng hai công cụ `inbox_find` và `inbox_reply` của plugin kèm app
  (`source_id` là `bundled:inbox-reply`) khi tài khoản giữ hộp thư của ít nhất một tài khoản kênh; mọi công cụ plugin
  khác vẫn không có. `OWNER_ONLY_TOOLS` vẫn bỏ hết khỏi bot khách; với tài khoản thì bỏ
  `mcp_hub.hidden_tools(tài khoản)` (`OWNER_ONLY_TOOLS` trừ `ACCOUNT_OPEN_TOOLS`), cả ở danh sách cấm của Claude Code.
  `plugins_host._make_call` cho chạy đúng hai tên đó của đúng plugin đó (tên trùng từ plugin khác vẫn bị chặn). Plugin
  hỏi lại mỗi lần gọi: `inbox_find` chỉ thấy tài khoản kênh được cho (không áp thêm bộ lọc brain, vì quyền đã nêu đích
  danh tài khoản kênh), `inbox_reply` cần `reply`, chỉ gửi chữ và ghi `by_user`.
- Ai đã gửi: tin của tài khoản mang `metadata.by_user` và tên hiển thị của nó. `conversations.inbox_message` không đổi tin
  gửi bằng công cụ của tài khoản thành "Javis" (`sent_by_account`); hộp thư của chủ hiện tên người đó
  (`conversations.js` `senderName`). Trang của tài khoản ghi "Bạn" cho tin của chính nó, tên cho tài khoản khác, "Chủ
  máy" cho tin người không có dấu tài khoản.
- Chi phí: danh sách hỏi một lượt qua `access.inbox_levels` (kiểm tài khoản một lần) và chỉ về tài khoản kênh có hội
  thoại (`conversations.account_ids_with_chats`); một hội thoại cụ thể (tin, trả lời, `inbox_find` theo id) chỉ hỏi một
  tài khoản kênh (`account_inbox.conversation_level`). Vẫn hỏi lại mỗi lần gọi.
- Tìm của tài khoản chỉ khớp tên và nội dung tin, không số điện thoại hay id cuộc chat (`danh_sach(q_text_only=True)`).
  Hội thoại đã ẩn nằm ngoài tầm cả ở tin, trả lời và `inbox_find` theo id, như danh sách.
- Luồng sống (`inbox_live`) vẫn chỉ của chủ; trang của tài khoản hỏi lại mỗi 15 giây khi đang mở
  (`dashboard/member-inbox.js`).
- Dashboard: `console.js` hỏi `GET /me/customer-inbox?limit=1` lúc mở trang cho tài khoản; có tài khoản kênh thì
  `JavisRailLayout.setMemberExtra(["conversations"])` mở trang Chatbot (chỉ các trang trong `MEMBER_OPTIONAL` mở được
  kiểu này). Trang đó của tài khoản là `member-inbox.js` (nhóm nạp chậm `memberinbox`), vẽ bằng lớp CSS của hộp thư
  chủ, chỉ một tab Hòm thư bot; mức `view` hiện ổ khoá và dòng "Chỉ xem" thay ô trả lời. Test:
  `tests/python/test_account_inbox.py`, `tests/js/test_member_inbox.js`.

## Link mời và mật khẩu tạm (Javis Business v4, từ 2026-12-20)

Người không phải chủ vào máy bằng một trong hai đường, lõi giữ phần nhạy cảm, gói Javis Business quyết ai được xin:

- **Link mời** (`server/invites.py`): `ctx.create_invite(id, reset=False)` trả `{url_path, expires, reset}`, dạng
  `/invite#<token>`. Token nằm sau dấu `#` nên trình duyệt không bao giờ gửi nó lên máy chủ (không vào nhật ký truy cập,
  proxy hay Referer); trang gửi nó trong thân `POST /invite/redeem`. Từ 2026-12-27 token ở lại thanh địa chỉ tới khi
  link được dùng: trước đó trang xoá ngay lúc mở, nên tải lại trang hay "mở bằng trình duyệt" từ app chat là mất link.
  Mở link khác trong cùng tab chỉ đổi phần sau dấu `#`, trang nghe `hashchange` để đọc lại. Đặt xong mật khẩu thì trang
  xoá token khỏi địa chỉ và hiện tên đăng nhập một lần (`redeem` trả `user`). Nhật ký truy cập
  vẫn che mọi `/invite/<gì đó>` thành `/invite/-` (`voice_privacy.masked_target`). Kho `.invites.json` chỉ giữ SHA-256,
  dùng một lần, hết hạn 7 ngày, gắn với id và `created` của bản ghi tài khoản (id bị xoá rồi tạo lại không dùng được
  link cũ), chỉ đặt mật khẩu cho tài khoản chưa có mật khẩu lúc đổi. `reset=True` xoá mật khẩu và mọi phiên ngay khi
  tạo link. Khoá hay xoá tài khoản là thu hồi link của nó (`accounts.on_closed`). Mọi lỗi đổi link trả cùng một câu; lý
  do chỉ ghi vào nhật ký bảo mật. `GET /invite` và `POST /invite/redeem` là hai đường công khai đúng nguyên văn trong
  `_AUTH_PUBLIC_EXACT`. Giới hạn lần sai theo địa chỉ (bộ đếm đăng nhập) và theo mạng (/24, /64); lỗi từ mọi mạng gộp
  lại chỉ báo động một lần mỗi 15 phút, không chặn ai (token 256 bit không đoán được, chặn chung chỉ là cửa cho người lạ
  khoá link của mọi người).
- **Mật khẩu tạm:** `ctx.set_temporary_password(id, pw)` bật `must_change_password`. Khi cờ còn bật, `_auth_guard` chỉ
  cho tài khoản đó (phiên hay token API đều vậy) gọi `POST /me/password`; đường công khai vẫn mở, `GET /` trả trang
  `dashboard/set-password.html`, socket bị từ chối, mọi đường khác trả 403 `password_change_required`.
  `POST /me/password` (lớp `member`, chỉ phiên trình duyệt) đòi mật khẩu hiện tại, xoá cờ và hạ mọi phiên khác;
  phiên mới của máy đang đổi giữ đúng lựa chọn "Ghi nhớ đăng nhập" của phiên cũ. Trang Tài khoản của thành viên dùng
  cùng đường này ở mục Bảo mật (gập sẵn).
- Thêm đường mới mà tài khoản đang bị giữ cần gọi được thì thêm vào `_PASSWORD_CHANGE_ROUTES`, đừng nới chỗ khác.

### Gửi link vào chat đã gắn, thông báo vào chuông một người (C11, từ 2026-12-20)

Ai bấm đặt lại mật khẩu cho người khác thì thấy link và có thể mở trước. Lõi gửi link thẳng cho người đó thay vì
trả về (`server/invite_delivery.py`):

- `ctx.create_invite(id, reset=False, deliver="linked_chat")`: lõi chọn chat riêng của chính tài khoản đó với bot
  Telegram hay Zalo của chủ (`channel_links`), chỉ chat còn nói thay tài khoản: không nằm trong danh sách của chủ (danh
  sách chủ thắng), kênh còn được cho (`access.channel_allowed`), bot đang bật. Telegram trước rồi Zalo, chat gắn gần
  nhất trước, gửi cho chat đầu tiên nhận, không gửi nhiều nơi. Gửi được: `{"delivered": "telegram"|"zalo", "expires",
  "reset"}`, không có `url_path`. Không gửi được: `{"delivered": "", "reason": "no_linked_chat" | "no_public_address" |
  "send_failed"}`, không bao giờ trả link thay vào.
- Link đầy đủ lấy địa chỉ công khai của lõi (`routes.domain.public_base_url`). Ở đây không có request để đọc host,
  nên chưa có địa chỉ công khai thì không tạo gì (`no_public_address`).
- `invites.create_sent`: chỉ lưu token, và với `reset` chỉ xoá mật khẩu cùng các phiên, SAU KHI đã gửi được. Không gửi
  được thì không còn token nào, mật khẩu cũ còn nguyên, link cũ vẫn dùng được. Tài khoản đổi trong lúc gửi (bị khoá)
  thì không lưu gì và ném `InviteError` như `create`. Bản ghi tài khoản được ghim từ trước khi gửi
  (`accounts.since`): id bị xoá rồi tạo lại trong lúc gửi thì bị từ chối (`unknown`), không lưu gì.
- Tin đi thẳng qua Bot API, chữ thường, tắt xem trước link (dịch vụ bot không tải địa chỉ). Không ghi vào phiên chat
  dashboard của chat đã gắn, chuông của chủ, hộp thư khách hay nhật ký nào; nhật ký bảo mật chỉ ghi kênh
  (`invite_delivered`, `invite_not_delivered`), không ghi link hay mã chat. Tin theo ngôn ngữ của chính tài khoản.
- Gọi có `deliver` là CHẶN chờ mạng (tối đa 15 giây mỗi chat thử). Route HTTP đồng bộ của plugin chạy trong luồng
  phụ nên gọi thẳng được; từ mã async, và từ handler công cụ (handler đồng bộ chạy ngay trên vòng sự kiện), phải gọi
  qua `await asyncio.to_thread(ctx.create_invite, id, reset, "linked_chat")`. Lõi không tự đẩy handler công cụ đồng bộ
  ra luồng phụ: đổi vậy là đổi cách chạy của mọi plugin đang có.
- `ctx.linked_chats(id)` trả `[{"channel", "label"}]`, mỗi kênh một dòng, đúng những chat ở trên, không mã chat hay tên.
- `ctx.notify_account(id, title, text, level="info")`: một mẩu trong chuông của đúng tài khoản đó (`inbox.add` với
  `user_id`), `level` là `info`, `important` hay `urgent`, chữ do gói dịch sẵn. Chủ, tài khoản không tồn tại, mức khác
  hay chữ rỗng: `ValueError`.
- Cả ba chỉ cho plugin kèm app hoặc plugin của gói đã cài. Test: `tests/python/test_deliver_invite.py`.
- Báo cáo việc nền của tài khoản tới chat đã gắn dùng chung bộ gửi này (`invite_delivery.send_text`), xem mục "Việc nền
  của tài khoản".

## Bản sao trong trình duyệt: của ai người nấy xem (từ 2026-12-31)

Một trình duyệt có thể chuyển từ tài khoản này sang tài khoản khác mà không ai bấm Đăng xuất: mở link mời ngay trong trình
duyệt của chủ, phiên hết hạn rồi người khác đăng nhập. Dashboard giữ bản sao đoạn chat trong trình duyệt để mở lại cho
nhanh, nên bản sao phải biết nó của ai.

- **Máy chủ nói trang này của ai**: `account` trong khối `javis-fresh`, trong `/auth/status` và trong câu trả lời của
  `/invite/redeem` (`main._copies_of`, `_copies_code`): `"owner"`, một mã cho người khác, `""` khi chưa ai đăng nhập. Mã
  làm từ id và lúc tạo tài khoản, nên id bị xoá rồi cấp lại là người khác, và thứ nằm lại trong máy dùng chung không lộ tên.
- **`dashboard/chat-cache.js` so mã đó trước khi file nào khác đọc bản lưu.** Khác tài khoản thì gỡ mọi khoá `javis*` và
  `jv_*` (localStorage, sessionStorage) cùng kho IndexedDB, và báo các tab còn mở của tài khoản trước tải lại. Cùng tài
  khoản thì giữ nguyên. Chưa ai đăng nhập thì không vẽ, không ghi, không xoá gì.
- **Thêm một khoá mới thì mặc định nó đi theo tài khoản.** Chỉ thêm vào `KEEP` khi nó là cài đặt của MÁY (cỡ chữ, micro, độ
  rộng cột) và không nói gì về người dùng. Khoá có chữ của người dùng thì ghi kèm `who: JavisChatCache.who()` và lúc đọc
  hỏi `JavisChatCache.mine(rec)`; trước khi ghi hỏi `JavisChatCache.left()`.
- **Đăng nhập đè lên phiên của tài khoản khác thì phiên cũ kết thúc luôn** (`main._end_other_account`): cookie cũ đã bị thay
  nên không ai dùng lại được phiên đó, mà để sống thì thông báo có nội dung chat của người trước vẫn kêu trên máy này.
  Phía trình duyệt cũng huỷ đăng ký thông báo và dọn thông báo còn treo, cho ca cookie đã mất mà phiên còn sống.
- **Socket chat nói nó của ai ngay ở `hello`** (`account`). Tab cũ nối lại bằng cookie của người mới thì tải lại, không gửi
  tin nào nó còn giữ (`JavisChatCache.strange`). Câu trả lời của `/auth/login` cũng mang `account`, để các tab cũ buông ra
  ngay cả khi người mới còn đang đặt mật khẩu của mình.
- **Mất khi người khác đăng nhập, như khi bấm Đăng xuất**: tin gõ chưa kịp gửi, mục tiêu đang đặt, nhóm Cộng sự còn trống,
  dấu ẩn trên các thông báo đã gỡ khỏi chuông.
  Bản lưu từ trước quy ước này không ghi của ai: trang của chủ nhận, trang của người khác xoá.
- `sw.js` đưa ra bản "/" đã giữ (lúc máy chủ không trả lời) thì đánh dấu `data-kept-page` trên thẻ html: tài khoản ghi trong
  bản đó có thể không phải người đang đăng nhập, nên trang chỉ vẽ khi khớp và không xoá của ai.
- Test: `tests/js/test_copies_per_account.js` (đủ các đường vào, chạy code thật trong mô hình trình duyệt nhiều tab) và
  `tests/python/test_copies_per_account.py`. Thêm một đường đăng nhập mới thì thêm vào cả hai.

## Thư mục làm brain (từ 2026-12-14)

Brain là thư mục nằm thẳng trong `BRAINS_DIR`, kể cả một liên kết (symlink, junction) đặt ở đó. Brain liên kết được
nhận ở cả hai dạng: tên liên kết và thư mục nó trỏ tới (Javis chuyển brain đi ở dạng đã phân giải: header hub tự ghi,
brain của phiên, của việc Kanban). `server/brain_scope.py` giữ luật này ở hai cửa: `main._brain_root` (lượt chat, bộ
nhớ `_brain_memory_dir` và mọi route nhận tên brain) và `mcp_hub.resolve_vault` (header `X-Javis-Vault`).

- Chủ máy vẫn dùng được mọi thư mục, chỉ bị ghi vào `brain_outside.jsonl`. Máy một chủ không đổi gì.
- Lượt của tài khoản khác (`identity.turn_account(turn)` khác rỗng) chỉ dùng brain trong danh sách. Hỏi thư mục ngoài
  thì `_brain_root` trả brain mặc định, hub trả không brain nào (nguồn `REFUSED`, không lặng lẽ đổi sang brain khác).
- Chỉ lượt quyết định. Yêu cầu HTTP không có lượt thì do lớp của route lo: route công khai (file chia sẻ) phục vụ thứ
  chủ đã làm, nên không được đọc theo người đang đăng nhập.
- Thêm một cửa mới nhận đường dẫn làm brain thì đi qua `_brain_root`, hoặc hỏi
  `brain_scope.usable(folder, BRAINS_DIR, identity.turn_account(turn_context.current()))`.
- Việc còn lại: route mở cho tài khoản khác phải tự kiểm brain bằng `usable` và `access.brain_allowed`; nhắc lịch và
  vòng lặp do tài khoản tạo ghi tài khoản và chạy đóng dấu nó (C7), còn nhắc lịch và vòng lặp không ghi tài khoản vẫn
  là của chủ; `image_gen._resolve_vault` lấy brain mặc định khi hub không trao brain.

## Các bộ não kín với nhau (từ 2026-12-23)

Chủ repo chốt 2026-12-23: mặc định việc của một brain không đọc được brain khác; muốn dùng chung thì chủ tự bật trên
brain cần mở, và chỉ được đọc. Luật và cách chặn nằm ở `server/brain_wall.py`.

- **Ai bị giữ** (`brain_wall.walled`): lượt mang `assistant`, `coworker` hoặc `bot_id`, và các kênh việc nền
  (`background`, `reminder`, `kanban`, `loop`, `team`, `pulse`, `scout`). Lượt của chủ với Javis Core thì không. Tài khoản
  không phải chủ có luật riêng, chặt hơn. Thêm một đường chạy cộng sự mới mà lượt mang kênh của chủ thì đặt khoá
  `coworker` vào lượt trước khi `turn_context.bind`; không có lượt nào thì bọc bằng `brain_wall.coworker(root)`.
- **Thêm chỗ mở tiến trình engine hay chạy lệnh máy:** argv phải đi qua `brain_wall.command(...)`, gọi ở chỗ còn biết
  lượt (không gọi trong luồng đọc), và phải vào vân tay của tiến trình giữ sẵn. `test_brain_wall.py` đếm từng chỗ.
- **Hai lớp.** Lớp 1 đọc đường dẫn và chữ của lệnh, chạy trên mọi máy, chỉ là dây báo. Lớp 2 là Landlock của kernel
  (`brain_wall_exec.py`), mới là tường thật, và chỉ bật khi không thư mục nào engine cần tạo file nằm trên đường tới
  brain bị đóng. Đừng coi lớp 1 là đủ, cũng đừng từ chối cả engine khi thiếu lớp 2.
- **Kho gom nội dung mọi brain** cũng đóng: mọi file `.db`, `.sqlite3` nằm thẳng trong thư mục trạng thái, cộng các tên trong
  `_STORES` (bản git, thùng rác brain...). Thêm kho kiểu khác thì khai vào `_STORES`. Thứ engine phải đọc hay ghi thì để
  trong một thư mục con có sẵn trước khi tiến trình mở.
- **Script của brain đọc hội thoại khách** (`server/brain_inbox.py`, 2026-12-24): kho `customer_conversations.sqlite3` vẫn đóng,
  mỗi brain có một bản chỉ gồm hội thoại của mình ở `brain-inbox/<mã>/`. `server/brain_lib/` nằm đầu `PYTHONPATH` của tiến
  trình sau tường, đổi `sqlite3.connect(<kho>)` sang bản đó sau khi hỏi `POST /hub/inbox-copy` cho mới. Thêm bảng mà script
  cần đọc thì khai vào `_TABLES`, và bảng đó phải có trigger ghi vào `inbox_changes`. Chatbot dưới mức Toàn quyền không có bản nào.
  Kênh nào của brain nào là do ba file trong `owner_files()` nói, nên tiến trình sau tường chỉ được đọc ba file đó. Thêm nguồn
  khác vào `channel_accounts.brain_owners` thì khai thêm ở đây.
- **Điều chủ quyết nằm ngoài brain**, ở `brain-wall/brains.json` trong thư mục trạng thái: ô cho đọc chung (route của chủ,
  `POST /brains/share`) và brain chính của từng brain như Javis thấy lần đầu. Đừng dời vào `Javis/brain.json`: việc của brain
  ghi được file đó qua lệnh máy, nên khoá `parent` sửa tay ở đó không mở thêm gì (`parent_ok`). Mã của Javis đổi `parent`
  thì gọi `accept_parent`; xoá brain thì gọi `forget`.
- **File Javis lưu lại trong lúc cộng sự đang chạy** (`server/steady_file.py`, 2026-12-25). Tường mở từng file nằm thẳng trong
  thư mục trạng thái theo chính file đó (inode), nên thay file bằng `os.replace` là lượt đang chạy mất quyền đọc tới hết lượt.
  File nào script của cộng sự cần đọc thì khai vào `brain_wall._STEADY` và lưu qua `steady_file.publish` (`config` và
  `json_store.save` đã gọi sẵn), trả False thì mới tự thay file. Tiến trình sau tường chỉ được đọc các file này. Đừng khai file
  gom nội dung của nhiều brain: file đó phải đóng.
- Kết nối (MCP, tài khoản) vẫn dùng chung cho mọi brain, không thuộc luật này. Ngoại lệ duy nhất (2026-12-30): kết nối do
  người quản trị một brain tạo mang khoá `brains` và chỉ dùng trong brain đó, xem mục "Người quản trị một brain".

## Chat của tài khoản không phải chủ (từ 2026-12-15)

Tài khoản đã đăng nhập mà không phải chủ chat trong một làn bị nhốt. `main._chat_socket` chuyển nó sang
`_member_chat_socket` trước mọi thứ của làn chủ; luật thuần nằm ở `server/member_chat.py`.

- Không nhập `_CHAT_RUNTIME`: tài khoản chỉ thấy lượt của chính nó, chủ không thấy lượt của nó trên trang chat.
- Socket chỉ nhận tin gõ, `stop`, `ping`. Việc trang tự gửi (`typing`, `reset`, `ui_result`) bị bỏ qua im lặng, còn
  lại báo lỗi. Không có làn giọng nói, hàng đợi học, đính kèm, steer, chạy tiếp.
- Bộ não: mọi bộ não chủ chọn đều chạy, mỗi cái bị siết trên chính đường của nó (`main._member_stream`, theo luật
  "Lỗi quyền của một bộ não"): 7 nguồn API gọi tool hub trong tiến trình; ChatGPT qua Responses API (không qua Codex
  CLI nên không shell); Claude Code chặn hết tool gốc, chỉ cho `mcp__javis`; Antigravity chạy phiên ACP cách ly của
  bot kèm lưới chặn và thư mục tạm riêng trong thư mục trống của lượt (`antigravity_cli.bot_temp_env`; đo D9
  16/12/2026 trên agy 1.5.32: ngoài thư mục làm việc và thư mục tạm, agy đều xin quyền trước, kể cả shell);
  Grok Build chạy KHÔNG công cụ, thư mục trống riêng, danh sách cấm ghi và lệnh máy, và lưới chặn
  cắt lượt ở lần gọi công cụ đầu tiên. Lượt đó chỉ nhận `bypassPermissions` khi bản CLI có `--deny`; bản thiếu
  `--deny` không nhận cờ duyệt nào (`grok_cli.permission_no_tools`), nên CLI hỏi trước mỗi công cụ gốc và không
  có gì chạy. Chưa đo trên CLI Grok thật: Grok có báo bước Read gốc trước khi chạy không.
  Cách kiểm trên máy thật: đăng nhập bằng tài khoản khác, nhờ Grok đọc một file của máy chủ, lượt phải kết thúc
  không có câu trả lời.
- Claude Code và Antigravity của lượt đó cầm khoá riêng của lượt (`turn_context.issue_key`), không bao giờ cầm
  `hub_token`. Claude Code nhận nó trong file cấu hình riêng của lượt (`claude_config_path(bearer=...)`), xoá khi
  lượt xong; Antigravity nhận trong entry hub của phiên ACP (`_agy_bot_hub_entry(bearer=...)`).
- Hub: lượt có `identity.turn_account` khác rỗng luôn nhận danh sách kiểu chatbot (`for_bot`), bất kể nơi gọi truyền
  gì: không terminal, không `run_command`, không ghi vào `plugins/`, `Javis/`, `.git`, `.claude`. Lượt đó cũng
  không ghi vào `memory/`, `skills/`, `agents/`, `workflows/`, và mọi file chỉ dẫn ở bất kỳ tầng nào (`CLAUDE.md`,
  `CLAUDE.local.md`, `AGENTS.md`, `AGENTS.override.md`, `GEMINI.md`, `GROK.md`) (`mcp_hub._account_write_refusal`):
  lượt của chủ nạp các file đó như sự thật và chỉ dẫn, có cả shell, nên chữ của người khác không được lọt vào.
- Thư mục riêng của chủ trong một brain (2026-12-17, `mcp_hub.account_private_rel`): `memory/conversations/` (bản ghi chat
  của chủ, `main.log_conversation`), `inbox/` (file Telegram và file khách gửi), `Javis/loop-log/`, `Javis/learn-log/`,
  `Javis/learn-staging/`, `memory/agents/<slug>/runs/`, `.javis-agy/`, và `Javis/learned/**/*.private.json`. Đó là
  đúng những chỗ bản sao lưu git của brain bỏ ra (`git_brain.py`). Lượt của tài khoản không đọc, không liệt kê, không
  tìm thấy chúng, kể cả khi được mở brain đó, brain chính của Sub Brain, hay đọc brain chính qua Sub Brain riêng; so
  khớp không phân biệt hoa thường, bỏ dấu chấm và khoảng trắng cuối tên, như luật cấm ghi. Tìm kiếm của tài khoản đi đường Python với bộ lọc (`coding_files.tim`
  nhận `skip`), không dùng ripgrep. Tri thức đã chưng (`memory/MEMORY.md`, `memory/facts/`, wiki, notes, skills) vẫn đọc
  được: brain được chia sẻ là để dùng phần đó. Thêm một thư mục chủ ghi nhật ký riêng vào brain thì thêm vào
  `_ACCOUNT_PRIVATE_DIRS`. Hiện không có route HTTP nào của tài khoản đọc file brain; route mới như vậy phải hỏi cùng luật.
- Mỗi lần đọc của hub (`javis_read_file`, `javis_list_dir`, `javis_search_files`, `javis_use_skill`) trong lượt của tài
  khoản hỏi lại tài khoản còn mở và brain của lượt còn được cấp (`mcp_hub._account_read_closed`): lượt engine API dựng
  bộ tool một lần rồi chạy tới 500 vòng, nên thiếu bước này thì khoá hay rút brain không chạm tới lượt đang chạy. Khoá
  hay xoá tài khoản còn dừng ngay lượt đang chạy của nó (`accounts.on_closed` gọi `main._member_account_closed`): lượt
  dashboard bị huỷ, lượt kênh ngoài chỉ dừng tiến trình engine (huỷ task thì giết cả bộ xử lý kênh) và hub từ chối lần
  đọc kế.
- Model và Effort trong khung chat (2026-12-31): đúng bộ chọn của chủ (`dashboard/model-picker.js`, `model-list.js`,
  `effort-slider.js`), chỉ đổi đường: `GET /me/chat/models` (thay `/settings`), `GET /me/chat/route`,
  `GET /me/sessions/{id}/meta`, `POST /me/sessions/{id}/model`, `POST /me/sessions/{id}/reasoning`, và
  `GET /me/models?provider=` cho tên model. Mỗi đường trả đúng hình dạng đường của chủ mà nó thay, nên sửa bộ chọn là cả
  hai bên cùng có; thêm một lần đọc của chủ vào bộ chọn thì thêm đường `/me/...` cùng hình dạng. Không tên, mã, khoá,
  gói, hạn mức của tài khoản AI nào đi ra: thẻ dự phòng chỉ nói "hết lượt" kèm giờ, hoặc "chưa chạy được".
  - Chọn gì thì chỉ cuộc chat đó đổi (cột ghim của phiên, như chủ). Chat mới mở bằng model người đó hay chọn nhất trong
    brain đó; chat mới với một cộng sự (`member-agent:<slug>`, qua `POST /me/sessions/new`) mở bằng lựa chọn gần nhất
    với cộng sự đó. Còn lại theo trang Models riêng của họ, rồi tới model của máy.
  - Ghim không cấp quyền gì. `main._member_chat_pick` hỏi lại ở mỗi lượt (đã nối, `access.model_allowed`, còn tài khoản
    AI cho người đó) rồi `member_models.for_chat` đặt nó lên trước lựa chọn riêng của họ; không qua thì lượt chạy như
    các chat khác, ghim vẫn nằm đó và có lại khi được cấp lại. Đường chạy lượt mới của tài khoản phải truyền hàng của
    phiên vào `_member_engine(..., chat=row)`.
  - Người chưa được cấp thẻ nào thấy hai chip kèm ổ khoá và một câu nói chủ máy đang chọn giúp.
- Tự học của chủ bỏ qua cuộc trò chuyện của tài khoản khác (`learn.other_account_conversation`): không xếp hàng,
  không chọn khi bấm học tay, lọc cả hàng chờ cũ. Không thì chữ của người khác đi vòng vào `memory/`.
- Nhắc lại chat cũ (`chat_recall.owners_chat`) và bộ công cụ chat cho AI bên ngoài (`chat_bridge._other_account`)
  cũng bỏ qua cuộc trò chuyện của tài khoản khác: không thì chữ của họ vào lượt của chủ với nhãn "chat cũ của chính
  người dùng này". Tên file có dấu `:` cũng bị từ chối với tài khoản (luồng NTFS `CLAUDE.local.md::$DATA`).
- Khung chat của chủ chỉ có chat của chủ (2026-12-31). Chat của tài khoản khác nằm chung kênh, thường chung brain, nên mọi
  danh sách, số đếm và ô tìm của `SessionStore` lọc bằng một luật: chat có dòng trong `session_users` thì không phải của
  chủ (`OWNERS_CHAT_SQL`, đọc qua `_owners_only()`; không tài khoản nào có chat thì câu truy vấn y như cũ). Hàm mới liệt kê
  hay đếm chat cho chủ thì thêm luật đó; chat của một tài khoản đọc qua `user_sessions_page`.
  - Id cũ vẫn tới được từ tab đang mở, bản lưu trong trình duyệt hay một link, nên `server/chat_owner.py` chặn ở bốn lối vào:
    mọi route dưới `/sessions/{id}` (một chỗ trong `_auth_guard`, route thêm sau cũng được chặn), socket chat của chủ, cuộc
    gọi Live và link chia sẻ chat. Trả 404 với `code: "other_account"` kèm tên tài khoản; trang rời cuộc đó, trả chữ vừa gõ
    về ô nhập và chỉ sang trang xem `/view-as`, nơi việc đọc được ghi lại và người đó được báo.
  - Chat của tài khoản đã xoá (`removed-...`) cũng không nằm trong danh sách của chủ.
  - Chat của chatbot với khách, chat nhóm và chat Javis Core không bao giờ mang tên tài khoản đang thao tác lúc nó được tạo
    (`sessions._not_an_accounts`); dòng ghi nhầm từ trước được gỡ lúc khởi động. Test:
    `tests/python/test_owner_chats_only.py`.
- Brain: phải nằm trong danh sách (`brain_scope.usable`) và được nhà cấp quyền cho phép
  (`access.brain_allowed`, câu hỏi `{"need": "member", "kind": "brain", "brain": <tên mục>, "brain_kind": ...,
  "sub_brain_of": ...}`), kể cả brain mặc
  định. Tên hỏi là tên mục trong danh sách (`brain_scope.name`): brain liên kết luôn được hỏi bằng tên liên kết, dù
  gọi bằng đường dẫn liên kết hay thư mục đích; hai liên kết cùng trỏ một thư mục thì không có tên nào (bị từ chối).
  Brain mặc định nằm ngoài danh sách được hỏi bằng tên thư mục của nó, trừ khi trong danh sách có brain cùng tên
  (khi đó bị từ chối, để quyền của brain kia không mở luôn thư mục ngoài).
  Bị từ chối thì lượt không chạy, không lùi về brain khác.
- Mở brain chỉ là được ĐỌC (D11, 2026-12-15). Ghi là câu hỏi riêng (`access.brain_writable`, câu hỏi
  `{"need": "member", "kind": "brain_write", "brain": <tên mục>}`), hỏi ở mỗi lần ghi trong
  `mcp_hub._account_write_refusal` theo tên brain mà lượt mang (`turn["brain_name"]`, `main._member_brain_name`).
  Lượt không mang tên thì không ghi gì. Ghi chỉ rơi vào đúng brain của lượt (`turn["brain"]`): lời gọi hub chỉ sang
  kho khác (header X-Javis-Vault) bị từ chối. Mất quyền mở brain là mất luôn quyền ghi. Một kết nối được cấp ở mức ghi
  vẫn ghi ra ngoài theo kết nối đó, không cần `brain_write`. Nhà cấp quyền trả lời có cho người được ghi (Admin của
  brain chung); Sub Brain riêng của tài khoản thì lõi tự quyết (mục dưới). Brain chỉ đọc thì prompt có khối
  `member_chat.READ_ONLY_NOTE`. Dù được ghi, tài khoản vẫn không ghi được các vùng ở mục trên (memory, skills, plugins,
  file chỉ dẫn...), nên Sub Brain của người khác không bao giờ có plugin do họ đặt vào.
- Sub Brain riêng của tài khoản (D11 lõi, 2026-12-18, `server/own_sub_brain.py`). Mỗi tài khoản không phải chủ có thể
  có Sub Brain riêng của một brain chính, không cần nhà cấp quyền tick (vẫn cần có nhà cấp quyền đang cài để tài
  khoản đăng nhập và mở được nó, D12). Là tính năng lõi miễn phí: gỡ plugin quản lý
  người dùng thì thư mục vẫn nằm đó, chủ mở như brain thường.
  - Lưu chủ sở hữu: khoá `account` trong `Javis/brain.json` của chính Sub Brain, cạnh `parent` (F1) và tên hiển thị:
    `{"id": <mã tài khoản>, "since": <created của tài khoản trong accounts.py>}`. `Javis/` tài khoản không ghi được,
    nên chỉ chủ và lõi đổi khoá. Khoá đi theo bản sao lưu git; `since` buộc nó vào đúng một bản ghi tài khoản, nên
    tài khoản tạo sau cùng mã (sau khi xoá, hay trên máy khác được đồng bộ) không bao giờ là chủ, kể cả khi khoá chưa
    được gỡ. Chỉ Sub Brain của danh sách brain (`sub_brain.parent_root` khác None) mới có chủ: khoá trên brain chính,
    hay trên Sub Brain mất brain chính, không cho ai gì.
  - API lõi (plugin dùng qua `ctx.own_sub_brains()`, chỉ plugin kèm app hay của gói đã cài): `create(user_id, parent,
    name="")` tạo dưới brain chính `parent` (tên thư mục, bắt buộc), đặt theo tên tài khoản, tên thư mục không trùng
    thư mục hay tên hiển thị brain khác, gọi lại thì trả cái đã có dưới brain chính đó; `find(user_id, parent=None)`;
    `release(root)` (chủ trao lại: bỏ khoá và bản ghi); `release_account(user_id)` (đóng, mục dưới); `owner_of(root)`. Route của chủ (lớp `owner`, đặt cuối `main.py`,
    ngay trước `/batch`, để thứ tự route cũ giữ nguyên): `POST /accounts/{user_id}/sub-brain` (form `parent`,
    `name`), `GET /accounts/{user_id}/sub-brains`, `POST /accounts/{user_id}/sub-brain/release` (form `brain`).
  - Quyền: `access.brain_allowed` và `access.brain_writable` trả có cho Sub Brain riêng mà không cần quyền cấp, nhưng
    chỉ khi tài khoản đang mở (`access.account_open`: còn hoạt động VÀ có nhà cấp quyền đang cài, D12). Mọi câu trả
    lời cho tài khoản trong hai hàm đó và trong `sub_brain.readable_parent` đều hỏi `account_open` trước, nên gỡ nhà
    cấp quyền giữa lượt thì lần ghi, lần đọc kế bị từ chối, kể cả trong Sub Brain riêng.
  - Riêng tư (chủ repo chốt 2026-12-20, thay luật 2026-12-18 cho tài khoản khác đọc khi được cấp như brain thường):
    Sub Brain riêng chỉ của tài khoản đó và chủ máy. Tài khoản khác không mở, không đọc, không ghi, không chạy việc
    trong hàng đợi ở đó, dù nhà cấp quyền trả có cho mọi câu hỏi: `access.brain_allowed` và `access.brain_writable` từ
    chối trước khi hỏi nhà cấp quyền, và mọi lối đọc của tài khoản (chat, kênh gắn, bộ chọn brain, nhóm, tool đọc, tìm,
    wiki của hub, đọc brain chính qua Sub Brain) đều đi qua hai hàm đó. Việc trong hàng đợi của tài khoản
    (`tasks._account_hold_reason`) cũng hỏi đúng như chat (`member_chat.brain_refusal`, kể cả brain mặc định), nên
    brain bị lấy lại thì việc nằm chờ như chat; thẻ việc trên bảng mang `held` nói vì sao, và mã `rev` của bảng đổi
    theo nên trang đang mở thấy ngay.
  - Từ chối theo `own_sub_brain.claimed`, nghi thì giữ riêng: khoá như đã ghi, còn hiệu lực hay không, đã đóng hay
    chưa; `brain.json` có mà không đọc được thành object JSON, hay khoá `account` sai dạng, thì là `"?"` (ghi log một
    lần); khoá mất (đồng bộ, sửa tay) mà bản ghi thứ hai ngoài brain (`STATE_DIR/.own_sub_brains.json`, không đồng bộ,
    ghi lúc `create`, gắn với inode của đúng thư mục đó, bỏ khi chủ trao lại hay khi xoá brain, kể cả xoá theo giấy báo
    tử) còn thì vẫn giữ riêng. Quyền sở hữu chỉ đến từ khoá, nên lúc khoá mất thì chính tài khoản đó cũng không mở
    được, cho tới khi chủ đặt lại khoá bằng tay hoặc trao thư mục đi. Không tự dựng lại khoá từ bản ghi: bản ghi chỉ
    của một máy, trên máy khác chủ có thể đã trao thư mục đi rồi. Tên mục được lấy nguyên văn, không cắt
    khoảng trắng, nên liên kết chủ đặt tên lạ vẫn bị kiểm; tên không phải một đoạn đường dẫn thì bị từ chối.
  - Câu hỏi `brain` và `brain_write` mang thêm `brain_kind` (`"main"` hay `"sub"`), để luật của gói kiểu "brain tạo
    sau được đọc" phân biệt được Sub Brain với brain chính, và `sub_brain_of`, để dành, hiện luôn rỗng vì brain có
    người nhận không bao giờ tới nhà cấp quyền. Thêm khoá nên `QUESTION_VERSION` giữ nguyên.
  - Brain chính còn mang khoá của người khác (Sub Brain riêng cũ mất brain chính) thì không làm brain chính cho Sub
    Brain riêng mới (`create` báo `private`), và không được đọc qua Sub Brain riêng (`sub_brain.readable_parent`).
  - Nhập brain từ file zip (`brain_export.import_zip`) luôn bỏ khoá `account` và `parent` trong `Javis/brain.json`:
    tài khoản đọc được `brain.json` của chính nó (biết `since`), nên zip do nó đưa không được làm nó thành chủ hay gắn
    brain vào brain chính nào. Brain nhập vào là brain chính, của chủ; muốn làm Sub Brain thì chủ tạo lại.
  - `Javis/brain.json` có một khoá ghi chung theo đường dẫn file (`brain_label.file_lock`), dùng ở `brain_label.write`,
    `sub_brain.write_parent` và `own_sub_brain._write_key`, để ghi tên, brain chính và chủ cùng lúc không mất khoá nào.
  - Đọc brain chính: Sub Brain riêng đọc brain chính của nó ở chế độ chỉ đọc qua lối F1 (`sub_brain.readable_parent`):
    note, bộ nhớ đã chưng, wiki, agent, skill, workflow dùng chung. Thư mục riêng của chủ (`account_private_rel`) vẫn
    đóng. Mở thẳng brain chính trong chat vẫn cần quyền cấp. Lý do: chủ chọn brain chính khi tạo Sub Brain cho người
    đó, nên chọn brain chính là đồng ý chia tri thức của nó; đặt Sub Brain của người làm dưới brain công ty, đừng dưới
    brain cá nhân của chủ.
  - Mặc định: cuộc chat mới (web, kênh gắn) mở ở Sub Brain riêng khi tài khoản chưa chọn Brain mặc định còn mở được
    (`main._member_default_brain`). `GET /me/brains` xếp nó đầu, mang `own: true`; bộ chọn brain hiện nhãn "Của bạn"
    và chọn sẵn nó khi trình duyệt chưa lưu lựa chọn nào.
  - Xoá tài khoản (2026-12-20): `accounts._forget_everywhere` đóng Sub Brain riêng (`release_account`): khoá thành dấu
    đã đóng `{id, since, released}`, bản ghi ngoài brain cũng được đánh dấu, thư mục ở lại, không ai sở hữu, và vẫn
    chỉ chủ máy mở được. Tạo lại tài khoản cùng mã cũng đóng khoá cũ còn sót (`accounts.create` gọi
    `_forget_everywhere` sau khi ghi bản ghi, ngoài khoá của accounts); tài khoản mới không thừa hưởng gì (`since`
    khác, dấu đã đóng không cho ai gì). Chỉ chủ trao lại bằng `release` qua `POST /accounts/{user_id}/sub-brain/release`
    (nhận cả thư mục đã đóng, `own_sub_brain.closed`; `GET /accounts/{user_id}/sub-brains` liệt kê chúng ở `closed`);
    trao rồi mới là Sub Brain thường mà nhà cấp quyền cấp được. `find` giữ kết quả vài giây theo mtime của thư mục brain và từng `brain.json`. Khoá tài khoản: không mở được, dữ liệu giữ nguyên.
- File gửi vào khung chat tách theo người (A2, 2026-12-15, `staging_area.py`). Chủ giữ nguyên thư mục
  `.staging`; tài khoản khác tải vào `.staging/accounts/<mã>/`. `/upload` và `/upload/raw` là route member, chỉ
  tìm tên trong ngăn của người gọi. File của tài khoản có trần (`staging_area.ACCOUNT_FILE_MAX`, `ACCOUNT_TOTAL_MAX`),
  chặn ở `_auth_guard` theo Content-Length trước khi đọc thân (có Transfer-Encoding là từ chối), giữ chỗ cho file
  đang tải dở (`staging_area.try_reserve`) để gửi song song không vượt trần, và chặn lần nữa lúc ghi. File của chủ
  không có trần.
  Tool file của hub (`mcp_hub._own_upload`) cho lượt của tài khoản đọc ngăn của nó, lượt của chủ đọc `.staging` trừ
  `accounts/`. Đó chỉ là ranh giới của hub: engine của chủ có shell (Claude Code, Codex, Grok, javis_terminal) vẫn
  mở được, vì chủ quản cả máy. Xoá chat, tài liệu nhóm và file dự án cũng chỉ lấy ngăn của chủ cuộc đó.
  Viết chỗ mới đụng `.staging` thì đi qua `staging_area.area` hoặc `staging_area.holds`, đừng tự so `parents`.
- Công cụ riêng của Grok Build và Antigravity cho tài khoản (D8, 2026-12-17, `engine_grants.py`). Không được cấp thì
  hai bộ não này vẫn trả lời tài khoản như trước: Grok không công cụ, Antigravity dừng ở bước riêng đầu tiên. Được cấp
  (`access.engine_allowed`, câu hỏi `{"need": "member", "kind": "engine", "engine": <grok-cli|antigravity-cli>}`):
  Grok chạy ở nấc chỉ đọc (`--deny` Write, Edit, Bash, cộng công cụ web riêng `GROK_WEB_DENY`), trong thư mục trống riêng có `.grok/config.toml` chỉ gồm
  server `javis_member` (`GROK_HUB_SERVER`, tên riêng để không trùng "javis" của chủ) mang khoá của lượt và một
  server rỗng đè lên mỗi tên trong cấu hình Grok của chủ, kể cả "javis"
  (`grok_cli.write_member_config`); bước nào không phải công cụ đọc của Grok hay công cụ hub của tài khoản là dừng
  lượt (`engine_grants.grok_step_ok`; tên công cụ hub trần, không tiền tố "javis", bị từ chối khi cấu hình Grok của
  chủ có server riêng, kể cả tên `javis_`). Bản `grok` không có `--deny` thì quay về đường không công cụ. Antigravity chạy
  bước riêng trong thư mục trống của lượt, không còn bẫy dừng, nhưng mọi lời xin phép vẫn bị từ chối
  (`agy_acp.BOT_POLICY`; `native_step` vẫn chạy để nhớ id bước "javis"), đúng số đo D9. Quyền hỏi lại mỗi lần engine
  báo một sự kiện, cách nhau ít nhất `RECHECK_SECONDS`: bị rút là dừng, bỏ chữ. Bước cấm được xét trước lần hỏi lại.
  Đổi câu trả lời thì ghi nhật ký bảo mật (`engine_granted`, `engine_revoked`). Câu cảnh báo và nhãn trên dòng thành
  viên nằm ở `engine_grants.WARNINGS` để Javis Team dùng lại. Grok chưa đo trên CLI thật: tên công cụ lấy từ dòng
  `available_commands`, tên lạ thì dừng lượt và in ra nhật ký máy chủ. Bộ test cách ly D10 không tính hai đường này.
  Công cụ đọc của Grok chạm được cả khoá của Javis (2026-12-17): `STATE_DIR/.hub_token` mở `POST /hub/mcp` với toàn
  quyền của chủ. Nên lượt được cấp còn xét THAM SỐ từng bước (`engine_grants.grok_args_refusal`, sự kiện mang `input`
  nhờ `_cli_sub_doc(with_input=True)`, rồi bỏ trước khi chuyển đi): bước đọc chỉ vào thư mục trạng thái hay thư mục
  phía trên nó, file bí mật (`secret_guard`), file khoá (`.env`, khoá SSH, `.pem`...), thư mục khoá trong HOME
  (`.grok`, `.codex`, `.claude`, `.ssh`...), GROK_HOME, `/proc`, hay `.grok` của chính lượt thì dừng lượt và ghi nhật ký
  bảo mật; ngoại lệ duy nhất là thư mục nháp của lượt. Bước đọc không thấy tham số nào cũng dừng (đóng khi không chắc:
  chưa đo Grok có báo tham số không, nếu không thì công cụ đọc của Grok không dùng được, chứ không mở). Bước nào mang hub
  token hay khoá của lượt cũng dừng. Chữ giữ lại được gỡ hub token, khoá của lượt và các mẫu bí mật của
  `secret_redact` trước khi trả (`main._engine_grant_scrub`, cả đường Antigravity). Hub từ chối lời gọi bằng khoá lượt
  của tài khoản mà thân mang hub token (`mcp_hub.account_body_refusal`, cả dạng `\u` và `%`). Không chặn hub token
  theo header `X-Javis-Bot` hay brain của tài khoản: bot khách gửi đúng hub token kèm `X-Javis-Bot`, còn người cầm token
  tự chọn header, nên chặn kiểu đó không giữ được gì. Tất cả là lưới chặn, không phải tường: bước đọc có thể đã chạy khi
  sự kiện tới, và token cắt nhỏ hay mã hoá kiểu khác vẫn lọt; vì vậy câu cảnh báo nói thẳng người được cấp có thể đọc
  khoá và dùng quyền của chủ.
- Kênh ngoài (D6, 2026-12-16, `channel_links.py`). Tài khoản dùng bot Telegram, Zalo của chủ chỉ khi được bật kênh
  đó (`access.channel_allowed`, câu hỏi `{"need": "member", "kind": "channel", "channel": <telegram|zalo>}`). Công
  tắc chỉ nói có hay không: tin chạy qua `main._member_channel_answer`, cùng lõi `_member_answer` với socket, nên
  brain, quyền ghi, kết nối và bộ não y như chat trên web, hỏi lại ở mỗi tin. Gắn bằng mã 6 số (`POST
  /me/channel-link`), mã sống 10 phút, chỉ gắn chat riêng của đúng kênh đã xin, sai 5 lần thì chat đó chờ. Chat
  trong danh sách cho phép của chủ luôn là của chủ, dù đã gắn. Làn chủ đóng khi không chắc: `_tg_owner_answer` và
  `_tg_owner_command` chỉ chạy cho chat trong danh sách (`_tg_owner_chat`), vì tin xếp hàng chờ được trả lời sau mà
  không qua cổng của lớp vận chuyển (chat vừa bỏ gắn, hay kho gắn đọc không được, rơi về đây). Chat đã gắn chỉ nhận
  chữ (không tải file vào brain của chủ), không nhận lệnh của chủ, có `/stop` và `/unlink`; mỗi chat ghi vào một
  cuộc chat của tài khoản. Chatbot ở mức `full` (cả ngoại lệ từng chat) chỉ chủ đặt được (`main._full_needs_owner`).
  Màn lấy mã (2026-12-17) nằm ở trang Tài khoản của chính tài khoản đó (`dashboard/member-account.js`, nhóm nạp chậm
  `account`; `console.js` `renderAccount` chuyển sang khi `JavisAccount` nói là tài khoản khác). `GET /me/channel-links`
  trả thêm `channels` (mỗi kênh: `allowed`, `bot_on`, `bot`), `POST /me/channel-link` trả `bot` (`name`, `username`,
  `main._owner_bot_identity`) để nút "Mở Telegram" mở đúng `t.me/<username>`; Zalo chỉ có tên. Kênh chưa được bật là
  thẻ xám, nút tắt. Bỏ gắn một chat là bỏ ngay, "Bỏ gắn mọi chat" hỏi một lần tại chỗ. Mã hiện khi còn sống thì trang
  hỏi lại danh sách mỗi 4 giây để chat mới tự hiện. `GET /me/prefs` trả thêm `name` cho đầu trang.
  Còn để sau: Javis Team phải trả lời câu hỏi `kind: "channel"`.
- Tuỳ chọn riêng của tài khoản (D7, 2026-12-15, `user_prefs.py`): thứ tự menu, giọng nói, Brain mặc định, bộ não
  chính, lưu ở `STATE_DIR/.user-prefs.json` (không phải `STATE_DIR/accounts/`, chỗ đó của tài khoản nhà cung cấp).
  Chủ không có mục ở đây: lựa chọn của chủ vẫn nằm ở settings và con trỏ Brain mặc định. Route `GET/POST /me/prefs`
  là member. Brain và bộ não lưu ở đây chỉ là mong muốn: mỗi lượt kiểm lại (`_member_default_brain`,
  `_member_model_cfg`), bị rút quyền hay mất khoá thì rơi về lựa chọn của máy, không mở thêm gì. Bộ não phải đã kết
  nối trên máy (`_routing_connected_ids`) và được nhà cấp quyền cho (`access.model_allowed`, câu hỏi
  `{"need": "member", "kind": "model", "provider": <id>, "model": <id hoặc "">}`), vì lượt chạy tốn khoá hay gói
  của chủ. Tệp hỏng thì không ghi đè (`_read_all(strict=True)`). Brain mặc định chỉ
  áp cho cuộc chat MỚI mở ở "brain"; cuộc cũ giữ brain của nó. Giọng của tài khoản dùng cho tin thoại trong lượt của
  nó (`voice_note._account_voice`). Xoá tài khoản thì xoá luôn mục này. Màn Sắp xếp menu (2026-12-17): dòng "Sắp xếp menu" ở
  trang Tài khoản của tài khoản đó mở hộp Sắp xếp dùng chung (`reorder-dialog.js`, chế độ `groups`: chỉ đổi chỗ trong
  nhóm, nhóm giữ thứ tự, Trò chuyện khoá ở đầu, kéo thả và mũi tên 48px, link "Về thứ tự mặc định"). `console.js`
  đọc `menu_order` lúc mở trang chỉ khi là tài khoản khác (`loadMenuOrder`) và xếp menu theo nó
  (`JavisRailLayout.applyOrder`); mục không có trong danh sách (trang mới, plugin cài sau) đứng cuối nhóm của nó. Lưu
  đúng thứ tự mặc định thì gửi `null`, để tài khoản theo thứ tự của app về sau. Chủ máy không có màn này.
- Xoá tài khoản (2026-12-17, `accounts._forget_everywhere`): mã tài khoản là tên đăng nhập và lấy lại được, nên mọi thứ
  gắn mã đó phải đi theo, không thì "lan" mới thừa hưởng của "lan" cũ. Dòng `team_people` thành `removed` (bỏ tắt
  tiếng, con trỏ đọc); chat (`session_users`), việc Kanban và link chia sẻ chuyển sang mã `removed-<ngẫu nhiên>`
  (`accounts.REMOVED_PREFIX`, `create` không bao giờ nhận tiền tố này), giữ lịch sử mà không của ai và không bao giờ
  thành của chủ (dòng không có mã là của chủ, nên không được xoá dòng); thư trong chuông, ngăn tải lên
  `.staging/accounts/<mã>/` và bản ghi quyền engine (`.engine_grants_seen.json`) bị xoá; tuỳ chọn và kênh gắn đã xoá từ
  trước. Thêm một kho mới gắn mã tài khoản thì thêm một bước ở đó. Tin cũ của người trong chat nhóm vẫn mang mã cũ.
- Cuộc trò chuyện tạo ra ghi người tạo là tài khoản đó; tài khoản chỉ ghi vào và dừng cuộc của mình. Mỗi tin hỏi lại
  `access.account_open` và lớp của `WS /ws`, nên khoá tài khoản có hiệu lực ngay ở tin kế.
- Prompt: khối `member_chat.HEAD` rồi `build_system_prompt(personal=False)` (bỏ hồ sơ cá nhân và mức dùng của chủ).
- Lỗi của engine chỉ vào nhật ký máy chủ, trang chỉ nhận câu chung (lỗi có thể nêu khoá, gói của chủ).
- Lịch sử chat của tài khoản: route riêng `/me/sessions` (mục dashboard của tài khoản bên dưới). Route `/sessions` vẫn
  là "owner".
- Dashboard của tài khoản (2026-12-17): tài khoản chỉ thấy thứ nó dùng được và trang không gửi route của chủ nào.
  - Máy chủ đánh dấu trang phục vụ cho tài khoản (`member` trong khối javis-fresh, `main._page_member`), nên
    `JavisAccount.member()` đúng ngay từ đầu. `account-mode.js` nạp ngay sau `fetch-gop.js`, trước mọi file gọi máy chủ.
  - Menu: `rail-layout.js` `MEMBER_PAGES` (Trò chuyện, Tài khoản) cộng mục plugin máy chủ đã cho, cộng trang trong
    `MEMBER_OPTIONAL` (Chatbot, Cộng sự, Nhiệm vụ) khi máy chủ trả lời là có (`loadMemberPages`). `console.js`
    `pageOpen` kiểm ở một chỗ: menu, nhóm mở sẵn, `navigateTo` (link `#p=`, giọng nói, trang cũ đã lưu) và
    `renderPage`. Trang không mở được thì hiện dòng "Trang này chỉ chủ máy dùng được." với nút về Trò chuyện. Tài
    khoản vào thẳng Trò chuyện. Chỉ thêm trang vào `MEMBER_PAGES` khi mọi route nó gọi đều là member. Teams chưa có:
    route `/me/teams` (G1) chưa có màn.
  - Lưới an toàn: `account-mode.js` `MEMBER_ROUTES` liệt kê route member và route công khai trang dùng
    (`tests/python/test_member_dashboard.py` giữ nó khớp `server/route_access.json`: thêm route member mới thì thêm
    vào đó). Với tài khoản, `fetch` tới route khác trả 403 đúng dạng của máy chủ mà không gửi đi, nên module chưa biết
    về tài khoản chạy y như khi bị từ chối, không có dòng lỗi nào. `fetch` của chủ không bao giờ bị bọc.
  - Các chỗ hỏi định kỳ tự bỏ phần của chủ: `console.js` boot (đèn báo bộ não, `/version`, `/settings`, cây vault),
    `rail-unread.js`, `status-line.js`. `fetch-gop.js` không gửi `POST /batch` và không ghi danh sách nào trên trang tài
    khoản (đọc cờ `member` của javis-fresh, vì nó nạp trước `account-mode.js` và gửi bằng `fetch` thật; danh sách
    `javis.batch.*` trong localStorage là của chủ khi hai người dùng chung trình duyệt). CSS `html.is-member` ẩn đèn
    báo, dòng trạng thái, nút cockpit, thanh và chip model, mức suy nghĩ, giới hạn gói, nút +, mic gọi và đọc chữ
    (socket tài khoản chỉ nhận chữ), linh vật, nút sao, nút lọc và hàng thông báo đẩy của chuông.
  - Trang đã lưu (`javis_last_page`) mà tài khoản không mở được thì về Trò chuyện; link `#task=` và `#ht=` dừng ngay ở
    dòng "chỉ chủ máy" (`openTaskLink`, `openConvLink` hỏi `pageOpen`), không chờ module không bao giờ nạp.
  - Thứ dùng hằng ngày (2026-12-17). Mọi route kiểm chủ sở hữu ở máy chủ trước; cuộc của chủ (không có dòng
    `session_users`), của tài khoản khác và của tài khoản đã xoá (`removed-...`) trả 404 như không tồn tại. Chủ gọi các
    route này nhận 400 (danh sách: rỗng).
    - Lịch sử: `GET /me/sessions` (của chính nó, mới nhất trước, trang theo con trỏ `next`, lọc theo `brain` nó mở
      được; `SessionStore.user_sessions_page`), `GET /me/sessions/{id}` và `/messages` (chỉ chữ của người và của Javis,
      không tool, reaction, ghim, dữ liệu giọng), `POST /me/sessions/new` (cuộc mới trên brain nó mở được; cuộc trống
      sẵn có thì trả lại), `POST /me/sessions/{id}/rename`, `POST /me/sessions/{id}/delete` (không xoá khi đang trả lời;
      dùng chung `main._delete_chat` với chủ). Cột lịch sử là `sessions-ui.js` ở chế độ gọn (`member()`, `sessUrl`):
      Cuộc mới, danh sách, menu ... chỉ Đổi tên và Xoá; không project, ghim, lưu trữ, tìm, chia sẻ, xuất, chấm chưa đọc,
      tab Thư mục, icon GitHub, ngăn kéo file. `app.js` (`_urlPhien`, khúc tin cũ, lượt so tin cuối) thêm tiền tố `/me` khi
      `JavisAccount` nói là tài khoản, hỏi ngay tại chỗ để hàm bị tách riêng trong test vẫn chạy. Danh sách đi theo con
      trỏ `next` của máy chủ từng trang tối đa 100, nên "tải thêm" tới được mọi cuộc. Nút
      Cuộc mới vẽ trong khung cột trước khi hỏi danh sách, nên danh sách lỗi vẫn còn nút; Cuộc mới vẫn chỉ xoá khung và
      tạo id khi gửi, như của chủ. `GET /me/sessions/{id}` chỉ trả `brain` (khoá đã lưu) khi tài khoản còn mở được brain
      đó, như `brain_ui` và `brain_name`. Xoá hỏi lại `_MEMBER_RUNNING` ngay trước `store.delete`, không có await xen
      giữa (`_delete_chat(..., unless_running=True)`); lượt của tài khoản, khi đã giữ chỗ trong `_MEMBER_RUNNING`, hỏi
      lại cuộc còn tồn tại, nên lượt không bao giờ ghi vào cuộc vừa xoá.
    - Chuông: `GET /me/inbox`, `POST /me/inbox/read` (`id`, `ids`, `session_id`, `all`; chỉ thư của chính nó). Mỗi thư
      chỉ mang chữ, giờ, loại, `group`, `level`; `session_id` chỉ khi là cuộc của chính nó. `notifications.js` và
      `bell-panel.js` (`member()`): không tin tức, không thông báo đẩy, menu ... chỉ "Đánh dấu đã đọc". Gói WS "inbox"
      tới socket của tài khoản (`_member_send`) làm mới chuông qua `JavisInbox.refresh`.
    - Phiên bản: `GET /app-version` và `GET /sw.js` là route member. Đã đọc thứ chúng trả: số phiên bản và vân tay file
      tĩnh đã nằm sẵn trong khối javis-fresh của mọi trang máy chủ phục vụ, `sw.js` là file tĩnh của repo. Không cần
      đăng nhập thì vẫn 401 (không đổi sang `public`, để khỏi lệch danh sách của `_auth_guard`). `freshness.js` chạy cho
      tài khoản như cho chủ.
    - Bản lưu "/" của service worker: "/" khác nhau theo tài khoản, mà bản lưu dùng chung cho mọi người trên trình duyệt
      đó. Trang của tài khoản mang header `X-Javis-Member: 1` (`main.root`) và `sw.js` không bao giờ giữ nó (`keepable`,
      kho đổi tên `javis-khung-v2` để bỏ kho cũ). Chiều ngược lại (bản của chủ tới tay tài khoản lúc máy chủ khởi động
      lại): `account-mode.js` hỏi lại `/auth/status` khi lần đầu không đọc được (chờ tăng dần), và khi biết thật mà khác
      cờ của trang thì tải lại một lần (`needsReload`; dấu trong sessionStorage chặn vòng lặp).
    - Ngôn ngữ: khoá `ui_lang` trong `user_prefs` (hình dạng mã kiểm ở `user_prefs.clean`, có trong danh sách app có
      kiểm ở `POST /me/prefs` qua `main._ui_lang_choices`). `GET /me/prefs` trả `ui_langs`. `console.js` `memberLang`
      áp lựa chọn của tài khoản lúc mở trang và ô ngôn ngữ cuối menu lưu vào tài khoản, không vào settings của chủ. Áp
      bằng `JavisI18n.init`, không bằng `setLang`: `setLang` ghi khoá ngôn ngữ chung của trình duyệt, trên máy dùng chung
      là lựa chọn của chủ.
  - Bảng kiểm kê (đo 17/12/2026 bằng Playwright, khổ 390px, tài khoản có nhà cấp quyền cho mọi route member): trước
    thay đổi trang tài khoản gửi 38 đến 40 yêu cầu bị từ chối lúc mở, sau thay đổi 0. Nguồn: app.js (`/agents`,
    `/skills`, `/workflows`, `/config`, `/settings`, `/voice/ear`, `/voice/call`, `/vault/check`, `/graph`, WS
    `/ws/graph`), freshness.js (`/app-version` mỗi chu kỳ), console.js (`/connect/health` mỗi 90 giây, `/version`,
    `/settings`, `/files/list`), notifications.js (`/notifications`, `/notifications/read`, `/inbox`), sessions-ui.js
    (`/sessions`, `/projects`; nay đọc `/me/sessions`), model-picker.js (`/chat/route`, `/provider/models`), plan-limit.js (`/plan-limits`),
    chat-suggest.js, chat-steps.js (`/chat/plan`), background-strip.js (`/background`), rail-unread.js
    (`/rail/summary` mỗi phút), status-line.js (`/my-tasks/next`), resonance-agent.js, vault-pins.js
    (`/files/tree-prefs`), reorder-dialog.js (`/ui/order`), pet-menu.js (`/pet/menu`), branding.js
    (`/domain/status`), remote-access.js, star-nudge.js (`/star-nudge/check`). Đều là route owner. Route trang tài
    khoản còn gửi: `/auth/status`, `/me/brains`, `/me/prefs`, `/ui/plugin-menu`, WS `/ws`, và trang Tài khoản
    (`/me/channel-links`). Đo lại 17/12/2026 sau phần lịch sử, chuông, phiên bản: 0 yêu cầu bị từ chối; trang gửi thêm
    `/me/sessions`, `/me/inbox`, `/app-version`, `/sw.js`. Lưới `fetch` vẫn giữ lại (không gửi) khoảng 33 lời gọi route
    của chủ từ các module chưa biết về tài khoản (app.js, model-picker.js, plan-limit.js...).
- Chỗ cắm giao diện cho plugin (E2, 2026-12-17, `plugin_menu.py`). Plugin có trang riêng khai `menu` (một mục, một
  trong năm nhóm của `RAIL_GROUPS`, không nhóm mới, bỏ trống là Hệ thống) và `strings` (vi, en) trong `plugin.yaml`.
  `GET /ui/plugin-menu` (member) trả các mục đã kiểm; tài khoản không phải chủ chỉ nhận mục mà nó mở được đúng trang
  (`http_cong_khai`, hoặc `access.allowed(..., access.PLUGIN, path=...)`, cùng câu hỏi của `_auth_guard`).
  `dashboard/rail-layout.js` kiểm lại và xếp mục sau các trang của app trong nhóm; `console.js` mở trang trong iframe
  (`renderPluginPage`), chữ vào bộ dịch dưới `plugin.<slug>.` (`JavisI18n.addStrings`). Không plugin nào thì menu y như
  cũ. Cùng lúc: `dashboard/account-mode.js` cho biết trình duyệt đang là chủ hay tài khoản khác (`JavisAccount`), và
  bộ chọn brain của tài khoản đọc `GET /me/brains` (member): chỉ brain được mở, mỗi cái kèm `writable`, không có nút
  tạo, tải lên, thư mục ngoài, xuất, đổi tên, đánh sao, xoá, sắp xếp, kể cả Sub Brain của chính họ (mang `own`,
  xếp đầu, mục Sub Brain riêng ở trên).
- Mức dùng theo người (E4a, 2026-12-15): mỗi dòng `usage-events.jsonl` ghi từ `usage_store.record` có khoá `who`
  lấy từ lượt đang chạy (`usage_store.who`): `user` (`identity.turn_user`), `brain` (tên trong danh sách brain, như
  khi cấp quyền, qua `usage_store.BRAIN_LABEL` do main.py gắn), `conversation`, `channel`. Lượt mới hay việc nền mới
  phải ghi `brain` vào turn (`identity.stamp_turn` hoặc `turn["brain"]`), không thì dòng mức dùng thiếu Brain. Lối
  chat mới phải gọi `usage_store.record` khi engine báo usage: Grok và Antigravity từng thiếu bước này.

## Việc nền của tài khoản (C7, Javis Business v4, từ 2026-12-20)

Tài khoản không phải chủ tạo việc nền theo `access.background_level(who)`: `reminder` là nhắc hẹn và việc Kanban một
lần, `loop` thêm việc lặp, chỉ trong Sub Brain riêng của nó. Nhà cấp quyền không khai `background` thì `""`: tài khoản
không tạo gì (như trước). Luật nằm ở `server/account_background.py`.

- **Công cụ:** `javis_task` và `javis_schedule` của plugin kèm app (`account_background.TOOLS`, kiểm slug và nguồn
  `bundled`). Hub chỉ đưa vào danh sách khi tài khoản có mức (`mcp_hub._discover_all_cached`), `plugins_host._make_call`
  hỏi lại mức ở mỗi lần gọi, plugin hỏi `account_background.create_refusal` trước khi ghi: việc Kanban cần brain ghi
  được, nhắc hẹn cần brain mở được, việc lặp cần Sub Brain riêng. Không chạy quy trình (`wf:`), không việc script,
  không trợ lý, không giọng đọc hay cuộc gọi, không `notify_agent`, không sửa (huỷ rồi tạo lại). `javis_workflow` không
  mở (đọc lịch sử chạy của mọi người theo id). Lớp thứ hai (2026-12-21): chính plugin `javis-workflow` hỏi
  `account_background.brain_open` cho brain của từng lần chạy khi lượt là của tài khoản; brain không mở được thì
  `op=show` báo như id không có, `op=runs` không liệt kê gì. Chủ giữ nguyên. Tool chỉ đọc, không op nào sửa lần chạy.
- **Ghi người tạo:** việc Kanban có cột `user_id` như mọi việc; nhắc hẹn có `user_id` và `user_since`
  (`accounts.since`, để id bị xoá rồi cấp lại không thừa hưởng gì); file việc lặp có khoá
  `account: {id, since}`. Tài khoản không ghi được `Javis/` nên không tự đặt khoá đó. Chủ sửa việc lặp ở trang Nhiệm vụ
  thì khoá vẫn giữ (`self_improve.save_loop`), việc không bao giờ thành của chủ. Người nhận kết quả là khung chat của
  lượt (`account_background.origin_chat`: `web:<phiên>` hay chat Telegram/Zalo đã gắn), không phải thứ model truyền.
- **Lần chạy:** mọi lần chạy máy của việc đó (bộ phân tích, người làm, người kiểm của Kanban; việc của nhắc hẹn; vòng
  lặp và bước kiểm) đi qua `account_background.AccountEngine`, thay cho engine nền của chủ ở `tasks._base_cli`,
  `reminders._run_task`, `self_improve._make_cli`. Nó gọi `main._account_background_stream`: đúng đường chat bị nhốt
  của tài khoản (`_member_stream`, model của nó, chỉ công cụ hub, lượt đóng dấu tài khoản, `brain_name` để hub hỏi
  quyền ghi), ở mức của việc (`suggest`, `auto`, `full` là mức danh sách hub). Trần mức kết nối của tài khoản vẫn áp ở
  hub theo từng lời gọi, nên việc lặp `full` của tài khoản không làm được gì quá mức kết nối được cấp. Lượt đó mang
  `hub_mode`; `mcp_hub.handle_http` không bao giờ phục vụ khoá của lượt đó cao hơn mức này, dù cấu hình engine gửi
  header gì (Grok được cấp quyền gốc cũng mang đúng mức của việc, `_grok_member_granted_stream(mode=)`). Không shell,
  không prompt cá nhân của chủ. Trần thời gian `JAVIS_BG_MAX_WALL_S` áp cho mỗi lần chạy (`AccountEngine.max_wall_s`):
  một tác vụ bơm đọc runner từ đầu tới cuối trong MỘT ngữ cảnh và đổ vào hàng đợi, bên đọc chờ hàng đợi với thời gian còn
  lại, hết giờ thì huỷ tác vụ bơm. Đừng bọc từng `__anext__` bằng `asyncio.wait_for`: trên Python 3.10, 3.11 mỗi bước
  chạy trong task mới với ngữ cảnh chép, lượt mà runner gắn bị mất và `turn_context.reset` ném lỗi.
- **Model và gói của ai (chốt 2026-12-20):** `main._member_background_cfg`: model chính tài khoản tự chọn (còn chạy
  được và còn được cấp), không thì model việc nền chủ đặt ở trang Models (`aux_engine.read_spec`, có phanh ngân sách),
  không thì model chính của máy. Cả ba đều tiêu khoá API hoặc gói đăng ký của CHỦ. Gói đăng ký (Claude, ChatGPT, Grok,
  Antigravity) chạy việc của nhiều người là kiểu dùng chung tài khoản mà điều khoản gói có thể không cho; khuyên chủ đặt
  model việc nền là khoá API. Changelog và docstring nói rõ điều này.
- **Trần mỗi tài khoản (chốt 2026-12-20):** tối đa 20 nhắc hẹn còn sống, 5 việc lặp, 20 việc Kanban đang chờ
  (`account_background.MAX_*`, kiểm trong `create_refusal`, công cụ giữ `create_lock(tài khoản)` quanh lần kiểm và lần
  ghi nên hai lệnh tạo cùng lúc không vượt trần); lặp thưa nhất 15 phút (`MIN_REPEAT_MIN`: cron, repeat của
  nhắc hẹn, chu kỳ việc lặp, cả file viết tay qua `self_improve._norm_loop`); một việc Kanban chạy một lúc
  (`tasks.ACCOUNT_RUNNING_MAX`, ở `_scan_candidates` và lúc nhận việc).
- **Giữ lại:** trước mỗi lần chạy hỏi `account_background.hold_reason` (tài khoản mở, đúng bản ghi tài khoản, còn
  mức, còn brain). Không qua thì nhắc hẹn chuyển `paused` kèm `paused_reason` (`reminders._hold_account`, ở `_fire`
  nên chạy ngay, thử lại hay sự cố đều qua), việc lặp nhận `auto_paused_reason` (`self_improve.run_cycle`), việc Kanban
  nằm chờ. Khoá, xoá, gỡ nhà cấp quyền (D12) đều tạm dừng, không chuyển sang chủ. Việc của tài khoản không báo sang bàn
  sự cố của chủ.
- **Kết quả (chốt 2026-12-20):** nhắc hẹn truyền `user_id` cho `_bao_nhac_hen`, việc lặp truyền cho `_notify_owner`.
  Kết quả việc của tài khoản chỉ đi tới khung chat của CHÍNH nó (`main._account_report_route`): `web:<phiên của nó>`,
  hoặc chat Telegram/Zalo nó đã gắn với bot của chủ (`channel_links`, không nằm trong danh sách của chủ, tài khoản còn
  được bật kênh đó). Nơi nhận khác (chủ sửa `chat_id`, chat của người khác, id lạ) thì chỉ vào chuông của tài khoản,
  kèm một dòng ghi chú lý do ở cuối thư; không gửi đi đâu, không vào chuông hay Javis Core của chủ.
  Gửi tới chat đã gắn đi bằng `main._account_chat_send` (C11), không bằng `_gui_qua_kenh` hay `_zalo_send_to`: hai
  đường đó chỉ tới chat trong danh sách của chủ, mà chat đã gắn không bao giờ nằm trong đó. Lúc gửi hỏi lại chat còn
  gắn với đúng tài khoản (`_channel_member`), kênh còn được bật, bot còn bật; gửi chữ thường (bản `ngan`), cắt vừa một
  tin, không nút, chạy ngoài vòng sự kiện. Gửi hỏng thì bản trong chuông vẫn còn; không bao giờ gửi sang Telegram của
  chủ, không ghi mã chat hay nội dung vào nhật ký. Test: `tests/python/test_account_report_linked.py`.
- **Việc Kanban trong Sub Brain riêng (chốt 2026-12-20):** việc của tài khoản trên bảng của chính Sub Brain riêng của
  nó chạy mà không cần công tắc "AI tự vận hành" của bảng đó, khi nhà cấp quyền cho mức `reminder` trở lên: cấp mức là
  chủ đã đồng ý (`tasks._own_board_account`, trong `_scan_candidates`; chỉ việc của đúng tài khoản đó). Chủ dừng bằng
  cách rút mức hay khoá tài khoản. Bảng khác vẫn theo công tắc như cũ.
- **Trang của tài khoản:** mục Nhiệm vụ trong menu của chính tài khoản đó (id `tasks`, từ 2026-12-27; trước đó là một
  thẻ ở trang Tài khoản nên khó thấy). `dashboard/member-background.js` vẽ danh sách "Nhiệm vụ của tôi", trang Nhiệm vụ
  của chủ (`tasks.js`) không mở cho ai khác. Menu hiện mục này khi tài khoản được cấp mức việc nền hoặc còn việc cũ
  (`GET /me/background?menu=1`, `console.js loadMemberPages`). Route member `GET /me/background`, `POST /me/background/cancel`, `POST /me/background/switch`
  (`server/routes/account_background.py`). Chỉ việc của chính nó; việc của người khác trả 404; chủ nhận 400. Brain gửi
  cho trang là tên trong danh sách brain, không bao giờ là đường dẫn thư mục; hai brain trùng tên thì máy chủ chọn đúng
  brain đang giữ việc đó của tài khoản (`_find_root` theo tên, loại và mã việc). Việc lặp mới tạo đang tắt, tài khoản bật ở
  trang này (bật lại hỏi `hold_reason` trước); công tắc theo đúng trạng thái bật của việc lặp, lý do tạm dừng hiện dưới
  tên.
- Test: `tests/python/test_account_background.py`, `tests/js/test_member_background.js`.

## Cộng sự, quy trình và kênh giao cho một người (từ 2026-12-22)

Phần lõi mà Javis Business 0.10.0 chờ. Lõi không giữ quyền nào: nó hỏi nhà cấp quyền và mở vài lời gọi. Không có
plugin, hay plugin không khai loại câu hỏi mới, thì mọi thứ như trước.

- Hai loại câu hỏi phải khai mới trong `access.DECLARED_KINDS`: `agent` và `channel_account` (giá trị dự phòng đều là
  `False`). Lời hỏi `agent`: `{"kind": "agent", "what": "agent" | "workflow", "action": "use" | "edit" | "delete" |
  "share", "brain": <tên brain trong danh sách>, "brain_kind": "main" | "sub", "item": <slug hoặc "">}`, qua
  `access.agent_allowed`. Brain riêng của chính tài khoản: `use`, `edit`, `delete` có ngay, `share` vẫn hỏi; brain
  riêng của người khác: không, không hỏi. Brain khác thì phải mở được (`brain_allowed`) rồi mới hỏi. Lời hỏi
  `channel_account`: `{"kind": "channel_account", "channel_account": "<kênh>:<id>", "action": "manage"}`, qua
  `access.channel_account_allowed`. Chủ luôn có; nhà cấp quyền lỗi thì không.
- Một chỗ cho cộng sự: `server/account_agents.py`. Hub cho tài khoản ghi đúng `agents/<slug>.md` và
  `workflows/<slug>.md` (phẳng, của brain đang chat) khi được `edit`, không cần `brain_write`; tên file chỉ dẫn
  (`AGENTS.md`...), file Javis Core (mọi cách viết hoa, rộng, Unicode) và mọi thư mục khác giữ luật chỉ đọc cũ.
- Tài khoản chỉ sửa, xoá mục **do chính nó tạo**. Người tạo ghi ngoài brain (`STATE_DIR/.agent_authors.json`, dạng
  `{"version": 2, "items": [{brain, what, slug, id, since, ts}]}`, khoá là trường, không ghép chuỗi), ghi **sau** khi ghi
  file thành công (`account_agents.wrote`). Sổ hỏng thì từ chối ghi, không đoán. Slug không có `|`, ký tự định dạng
  (zero-width, bidi), ký tự điều khiển.
- Thứ tài khoản viết là **bản nháp ngoài brain** (`STATE_DIR/account-drafts/`): hub đổi đường ghi sang bản nháp
  (`draft_for_write`), đọc lại cũng ra bản nháp. Không đường nào của chủ đọc bản nháp (danh sách cộng sự, Kanban,
  nhắc, loop, quy trình, team, pulse, bot khách). Chủ bấm Duyệt ở trang Cộng sự (`GET /account-items`,
  `POST /account-items/approve` kèm hash bản đã xem; bản nháp đổi giữa chừng thì 409): bản nháp vào brain, đúng thư mục
  app đang đọc (`Javis/agents` cũ khi chưa có `agents/`), lần duyệt ghi ở `STATE_DIR/.agent_approvals.json` kèm hash.
  Tài khoản sửa tiếp thì thành bản nháp mới, bản đã duyệt vẫn chạy tới khi chủ duyệt lại. Chat và việc của chính tài
  khoản dùng bản nháp của nó; bot khách chỉ chọn được mục trong brain.
- Sub Brain: mục đọc từ brain chính chỉ thấy qua `sub_brain.readable_parent`, và hỏi `use` trên brain chính (cả Sub
  Brain riêng của tài khoản); tạo mục trùng tên mục của brain chính thì bị từ chối.
- Lượt chat của tài khoản **không mở file** cộng sự hay quy trình nó không tạo (2026-12-31, `account_agents.read_gate`, hub
  `_account_item_gate`): đọc, liệt kê và tìm đều bỏ qua, cả thư mục cũ `Javis/agents`, brain chính của Sub Brain, và thứ chủ
  dạy riêng cho cộng sự (`memory/agents/`, `Javis/learned/agents/`). "use" là chat với cộng sự, không phải đọc chỉ dẫn của
  nó; `javis_workflow` cũng không in việc của từng bước cho tài khoản.
- Mục là của ai thì hỏi `account_agents.maker_of(root, brain, what, slug)`, không hỏi thẳng sổ (`author_of`). File trong
  brain chỉ là của tài khoản khi chính lần duyệt đặt nó vào (`live` trong sổ); file chủ tự tạo, chép hay tạo lại sau khi xoá
  là của chủ dù trùng tên: sổ bỏ dòng đó, bản nháp đang chờ vào thùng rác (`owner_took`). Đường tạo, xoá của chủ gọi luôn
  `_owners_item` (main) cho chắc; xoá, đổi tên ở trang File gọi `settle`; xoá brain gọi `forget_brain`. Mọi thay đổi file của
  mục đi trong `items_lock`, lấy trước `_authors_lock`.
- Chủ chỉ duyệt được bản nháp đọc hết (tối đa `DRAFT_CHARS`, đầu file đọc được bằng `read_header`); ký tự không nhìn thấy
  hiện thành `[U+200B]` (`seen_text`). Đầu file do tài khoản viết thì đọc bằng `read_header`, đừng gọi yaml thẳng.
- Xoá (`POST /me/agents/delete`, cần `delete` và là mục của nó): bản nháp và bản đã duyệt vào thùng rác
  `STATE_DIR/account-trash/` 30 ngày, chủ bấm Khôi phục (`POST /account-items/restore`).
- Hỏi nhà cấp quyền: mỗi câu một lần trong một request (`account_agents.Asker`, `channel_holder.may_edit(memo)`);
  `edit`, `delete` chỉ hỏi cho mục của chính nó.
- `javis_workflow` vào lượt của tài khoản chỉ khi được `use` quy trình của brain đang chat
  (`account_agents.workflow_tool_open`, hỏi ở hub và ở `plugins_host._make_call`); plugin hỏi lại `use` trên brain của
  từng lần chạy. Chạy quy trình (`wf:`) vẫn chỉ của chủ: các bước chạy bằng engine của chủ.
- Việc Kanban của tài khoản giao cho cộng sự chạy với tên, vai và nội dung cộng sự (không trí nhớ, không bài học) khi
  được `use` (`tasks._account_persona`). Chat với cộng sự: `POST /me/sessions/new {"agent"}` tạo phiên kênh
  `member-agent:<slug>` (`workflow_chat.MEMBER_AGENT_PREFIX`), không bao giờ `agent:<slug>` của chủ: kết quả việc,
  pulse, báo và lịch sử cộng sự của chủ chọn phiên theo kênh đó. Danh sách chat của chủ bỏ họ kênh này. Mỗi lượt hỏi
  lại `use`, bị lấy lại thì lượt không chạy.
- Route member: `GET /me/agents`, `POST /me/agents/delete` (cần `delete`), `GET /me/channel-bots`,
  `POST /me/channel-bots/{bot_id}`. Bot sửa được khi mọi tài khoản kênh của bot được `manage`; chỉ các trường
  `channel_holder.MEMBER_FIELDS`, gửi trường khác là bị từ chối cả gói; đổi cộng sự trả lời còn phải được `use` cộng
  sự đó. Trang Cộng sự (id `workspace`) có trong menu của người đó khi `GET /me/agents?brain=*&first=1` có mục hoặc
  `can` (được tạo cộng sự ở một brain), `console.js loadMemberPages`; thẻ Kênh bạn phụ trách ở trang Tài khoản
  (`dashboard/member-agents.js`). Mỗi mục của `brain=*` mang `brain_path` (thư mục brain), gửi nguyên lại cho route;
  `brain_ui` (giá trị ô chọn brain, `path:<thư mục>` hoặc `brain`) chỉ để đổi ô chọn brain, đừng gửi cho route của
  member: route hiểu sai hoặc từ chối.
- **Một trang Cộng sự cho cả chủ và tài khoản** (2026-12-31): `dashboard/workspace.js`. Trước đó tài khoản có một danh sách
  riêng. Đừng dựng lại trang thứ hai: thứ mới thêm ở trang của chủ tới luôn tài khoản. Chỗ nào hai bên khác nhau thì hỏi
  `M()` (là `dashboard/workspace-member.js` khi tài khoản đang đăng nhập, còn lại `null`); phần khác nằm hết trong file đó.
  Thứ chỉ chủ có (Auto, công việc, tắt báo, sửa tag, nhập, Store, tài liệu, dự án, ảnh tự tải, duyệt bản nháp) ẩn ở
  khối `.is-member` của `console.css` và không có route nào cho tài khoản. Thêm nút mới gọi route của chủ thì thêm nó vào
  khối đó, hoặc viết route `/me/` hỏi quyền.
  - Máy chủ: `server/member_agents.py`, `server/routes/member_agents.py`. `GET /me/agents?brain=` trả danh sách kèm ảnh, tag,
    ghim riêng (`user_prefs.partner_pins`), giờ nhắn, chưa đọc, đang trả lời và `can`; `GET /me/agents/get` (cộng sự chỉ
    được dùng thì không có chỉ dẫn, model, danh sách skill của brain); `POST /me/agents/save` (đúng các trường name, role,
    prompt, skills, avatar; ghi bản nháp qua cùng cửa với lượt chat); `POST /me/agents/pin`; `GET /me/agents/avatar/{name}`;
    `GET /me/chat-search`; `POST /me/sessions/{id}/read`.
  - Chat: `GET /me/sessions?channel=member-agent:<slug>` là chat với một cộng sự, `channel=web` là phần còn lại (cộng sự
    không còn được dùng thì chat cũ hiện lại ở trang Trò chuyện). Chưa đọc tính từ lần đầu mở chat
    (`SessionStore.user_unread`).
  - Lượt chat của tài khoản với cộng sự có tên skill và tài liệu đã gắn (`account_agents._resources_note`), chỉ tên: mở
    bằng công cụ của lượt, hub vẫn xét quyền đọc. Không có link, trí nhớ, bài học, model riêng.
  - Test: `tests/python/test_member_agents_page.py`, `tests/js/test_workspace_member.js`.
- Plugin gọi được: `ctx.register_channel_holder(fn)` (`fn(id) -> id tài khoản | ""`, chỉ tính khi plugin là nhà cấp
  quyền và đã khai `channel_account`; người giữ phải còn mở và còn thấy hội thoại kênh đó), `ctx.channel_accounts()`
  (`[{id, name, channel}]`), `ctx.register_page_slot(slot, script)` (script `.js` dưới `/ext/<slug>/` của chính plugin;
  slot đầu tiên là `chatbot.channel_account` ở thẻ Kênh của trang Chatbot, `dashboard/page-slots.js`). Báo của bot cho
  chủ (khách cần người, ngoài giờ, chuyển người) cũng vào chuông người giữ kênh, bằng lời riêng không nhắc trang người
  đó không mở được, tối đa một lần mỗi phút mỗi cặp (kênh, cuộc chat); bấm vào thì mở đúng cuộc chat trong hộp thư của
  người đó (kênh chuông `me-inbox:<id>`).
- Logo và icon của gói (2026-12-31, `server/brand_look.py`): `ctx.register_brand(folder, active, star)`. `folder` là thư mục
  của chính plugin, trong đó ảnh mang đúng tên file mặc định nó thay (`logo.svg`, `tab-icon.png`, `icon-192.png`,
  `icon-512.png`, `icon-maskable-192.png`, `icon-maskable-512.png`), thiếu ảnh nào giữ ảnh gốc đó. `active()` được hỏi mỗi
  lần mở trang nên phải nhanh, lỗi thì coi là không. Chỉ thay hình MẶC ĐỊNH: logo chủ máy tải lên, ảnh riêng hay linh vật
  đã đổi luôn thắng. Không có gói thì mọi địa chỉ trả đúng như cũ. Test: `test_brand_look.py`,
  `test_brand_look_routes.py`, `tests/js/test_brand_star.js`.
- Logo riêng của công ty (2026-12-31): cùng lời gọi, thêm `own={"vi": "trang Nhân viên", "en": "the Staff page"}` (chỗ chủ
  máy đổi logo) và `folder` nằm trong `ctx.data_dir`, đủ sáu ảnh, logo là `logo.png` ngang hay vuông đều được. Logo này đứng
  trên cả ảnh tải ở trang Cài đặt: ảnh đó giữ nguyên, hiện lại khi gói bỏ logo hoặc `active()` nói không, và trong lúc đó
  `/branding/logo` trả 409 kèm chỗ để đổi. Các chỗ vẽ logo nằm trong `LOGO_CSS` của `brand_look.py`: thêm một chỗ mới vẽ
  `/brand-logo` hay `/static/logo.svg` thì thêm nó vào đó và vào `SPOTS` của `test_brand_look.py`. Đổi ảnh xong gọi lại
  `register_brand`; gọi không có `own` là về hình mặc định của gói.
- Chưa làm: chủ của cộng sự theo team ("Của team", "Chia sẻ cho team") và chỗ dùng `share` (chưa có route nào cho tài
  khoản đưa cộng sự vào team); câu hỏi đã sẵn. Test: `tests/python/test_account_agents.py`,
  `tests/python/test_account_agents_review.py`, `tests/python/test_business_pack_agents.py` (chạy với gói thật khi
  repo gói nằm cạnh), `tests/js/test_member_agents.js`.

## Bàn giao khi một người bị khoá hay nghỉ (từ 2026-12-22)

Lõi chỉ liệt kê và chuyển; ai nghỉ, ai nhận là việc của plugin. Hai lời gọi, chỉ cho plugin kèm app hay của gói đã
cài, mỗi lần chuyển một dòng `handover` trong nhật ký bảo mật và một báo trong chuông người nhận (`server/handover.py`):

- `ctx.owned_items(id)`: `{agents, workflows, loops, reminders, tasks, unsupported, errors}`. Cộng sự và quy trình
  theo kho người tạo (chỉ bản ghi cùng `since` với tài khoản), việc lặp theo khoá `account`, nhắc hẹn theo `user_id`
  và `user_since`, mọi việc chưa xong trên bảng (không giới hạn số). Việc đang chạy có `pending`: nó chuyển khi dừng.
  Kho hỏng hay chưa gắn trong tiến trình này nằm ở `errors[kind]`, không giả là rỗng. Hội thoại khách chưa có người
  nhận riêng trong lõi nên chỉ nêu ở `unsupported: ["inbox_chats"]`.
- `ctx.hand_over(id, to="", kinds=None)`: `to` rỗng là chủ máy, còn lại phải là tài khoản đang mở. Việc lặp bị tắt,
  nhắc hẹn bị tạm dừng, mọi kênh báo kết quả (`owner_chat`, `origin_chat`, `chat_id`) bị xoá. Việc trên bảng: việc chờ
  duyệt giữ nguyên; mọi việc khác thành `blocked` loại `handover` (trạng thái cũ giữ trong `metadata.handover`), dù
  người nhận là chủ hay tài khoản, để chữ người nghỉ viết không chạy bằng quyền người nhận khi chưa ai đọc. Việc đang
  chạy được đánh dấu (`handover_to`) và chuyển khi nó dừng (xong, chờ duyệt, hỏi, chạy lại sau lỗi hay sau khởi động).
  `handover` nằm trong `OWNER_BLOCK_KINDS`: bảng Việc xếp nó vào phần "đang hỏi bạn", nút xoá phần còn lại không xoá
  được nó. Chủ bấm Chạy, tài khoản gạt công tắc trên thẻ Việc nền (`POST /me/background/switch` kind `task`): việc về
  lại trạng thái cũ (`task_store.release_handover`).
- Người nhận là tài khoản: món nằm trong brain nó không mở được, hay vượt mức tối đa (`MAX_LOOPS`, `MAX_REMINDERS`,
  `MAX_QUEUED_JOBS`), ở lại và được nêu trong `skipped` và `errors`. Chuyển Sub Brain riêng trước thì việc lặp trong đó
  theo sang được.
- Kho nhắc hẹn chỉ sửa khi giữ khoá của nó: từ luồng khác thì qua vòng sự kiện, quá giờ thì huỷ hẳn, không áp sau.
- Sub Brain riêng: `ctx.own_sub_brains().transfer(folder, to, expected_from=None)`. Sub Brain riêng cho chủ nó đọc
  brain chính, nên người nhận phải được mở brain chính (`access.brain_allowed`) trước. Từ chối khi người nhận đã có
  một cái dưới cùng brain chính, khi không đọc được ai giữ, khi người giữ đã khác `expected_from`. Một dòng
  `sub_brain_transfer` ghi người cũ, người nhận và plugin gọi.
- Chưa làm: xoá tài khoản bị khoá sau 30 ngày. Test: `tests/python/test_handover.py`.

## Nhật ký thao tác, mức dùng theo người và chủ xem như một người (C10, T9, từ 2026-12-20)

Chat và Sub Brain là của riêng từng người: quản lý và Admin thấy mức dùng và nhật ký thao tác, không thấy nội dung.
Chỉ chủ máy đọc được chat của một người, mỗi lần đọc đều ghi lại và người đó được báo.

- **Cho plugin** (`server/account_activity.py`, chỉ plugin kèm app hay của gói đã cài, như `ctx.accounts`):
  - `ctx.connection_audit(user_ids=None, since=None, limit=200)`: các lần gọi kết nối trong nhật ký hub
    (`mcp_audit.jsonl` cộng bản xoay `.jsonl.1`), mới nhất trước, mỗi mục đúng các khoá `AUDIT_KEYS`: `ts` (giây epoch),
    `user_id`, `connection`, `connector`, `label`, `tool`, `level` (mức hub của lượt), `kind` (đọc, ghi...), `ok`,
    `args_keys`. Không bao giờ giá trị tham số, câu lỗi, kết quả, hay dòng terminal của chủ (`javis-terminal`, có câu
    lệnh). Dòng không có `user_id` là của chủ (hub chỉ đóng dấu tài khoản khác), kể cả bot và việc nền của chủ; dòng
    đóng dấu `-` (`identity.NO_ACCOUNT`, lượt không mang tài khoản nào) giữ `-`, không bao giờ thành của chủ.
    `user_ids` None là mọi người; danh sách rỗng hay toàn mã sai là không ai. `limit` kẹp trong 1 đến 1000, `days` trong
    1 đến 90 (0 thành 1).
  - `ctx.usage_for(user_ids=None, days=7)`: từ `usage-events.jsonl` (khoá `who.user`, E4a), mỗi người mỗi ngày
    `USAGE_KEYS`: `turns` (lần gọi model đã ghi; engine API ghi một lần mỗi vòng tool), `tokens_in`, `tokens_out`,
    `cost_usd`, `estimated`, `plan_turns`, `unpriced_turns`; cộng `total` và `last_used` (dòng mức dùng mới nhất trong
    khung, hay cuộc chat mới nhất của người đó). Chi phí: model API là Javis tự ước theo bảng giá (`estimated`); gói đăng
    ký tính 0 (`plan_turns`), không lấy con số "tương đương" Claude Code báo; model không có trong bảng giá đếm vào
    `unpriced_turns`. Một yêu cầu ghi lại hai lần (cùng `event_id`) chỉ đếm một; dòng `cli_detail`, `execution` và dòng
    không nêu người bị bỏ. Ngày theo múi giờ đã đặt, tối đa 90 ngày.
  - Cả hai đọc file từ cuối lên và dừng ở đầu khung giờ (`_lines_backwards`, chừa `_ORDER_SLACK_S` cho dòng ghi lệch),
    nên lịch sử dài không tốn gì. Hợp đồng plugin (`plugin_api.contract()["activity"]`) ghi các khoá này.
- **Chủ xem như một người** (`server/view_as.py`, route ở `server/routes/view_as.py`, lớp `owner`, route tự kiểm chủ
  lần nữa): `GET /accounts/{id}/sessions` (danh sách chat của người đó, trang theo `next`) và
  `GET /accounts/{id}/sessions/{session_id}/messages` (chữ của người và của Javis, không dòng tool; trang cũ hơn theo
  con trỏ `before` mà trang trước trả, vì một trang có thể toàn dòng bị bỏ). Lọc tin dùng chung
  `member_chat.visible_messages` với trang của chính người đó (`/me/sessions`), để hai bên không lệch nhau. Đọc thẳng kho phiên, không mở
  màn hình của người đó (mục "Xem như một tài khoản"): người đọc vẫn là chủ. Tài khoản không có, mã của chủ, chat không phải của người đó: 404. Tài
  khoản bị khoá vẫn xem được; không cần nhà cấp quyền (D12 chỉ đóng cửa của tài khoản).
  - Đọc có tác dụng phụ mà cookie phiên là SameSite=lax, nên cả ba route từ chối yêu cầu do trang khác khởi xướng
    (`Sec-Fetch-Site` là `cross-site` hay `same-site`, `web_security.started_elsewhere`): hai route dữ liệu trả 403,
    không ghi gì, không báo ai; `/view-as` trả một trang ngắn có một nút mở lại trang xem từ chính Javis. Thiếu header
    (curl, CLI), `none` (gõ địa chỉ) và `same-origin` vẫn qua. `SIDE_EFFECT_GET` chỉ so đường dẫn cố định nên không dùng.
  - Mỗi lần đọc (danh sách hay một trang tin) ghi `viewed_as` vào nhật ký bảo mật (`user` là người bị xem, `detail` là
    `owner read list` hay `owner read chat:<id>`). Lần bị từ chối không ghi.
  - Người đó nhận thông báo trong chuông của mình (`inbox.add(..., user_id=...)`, chưa đọc, `source: "view_as"`), tối
    đa một lần mỗi giờ (`NOTICE_EVERY_S`, giữ trong bộ nhớ, cộng khoá dedup theo giờ đồng hồ để khởi động lại không gửi
    thêm trong cùng giờ). Giờ chỉ được đánh dấu sau khi thư đã vào chuông: ghi chuông lỗi thì lần đọc sau thử lại.
    Ghi nhật ký bảo mật lỗi thì chỉ in ra stderr, lần đọc vẫn chạy. Ngôn ngữ là của người đó (lựa chọn đã lưu, rồi ngôn ngữ lúc tạo tài khoản, rồi của máy), không
    bao giờ là ngôn ngữ trang của chủ. Trang đang mở của họ được làm mới chuông qua `_member_send`.
  - Chỉ đọc: không route nào gửi, sửa, đổi tên, xoá hay đánh dấu đã đọc thay người khác.
  - Trang xem: `GET /view-as?id=<mã>` (`dashboard/view-as.html`, `view-as.js`, `view-as.css`), trang riêng như trang đặt
    mật khẩu: danh sách và chat cạnh nhau trên máy tính, từng cái một (có nút quay lại) từ 860px trở xuống; tin hiện như
    chữ thường. Gói quản lý người dùng mở trang này bằng link (tab mới hay khung cùng nguồn; trang gửi
    `X-Frame-Options: SAMEORIGIN`).
  - File trong Sub Brain riêng của người đó: chủ đã mở được mọi brain (Sub Brain riêng chỉ của người đó và chủ,
    `own_sub_brain.py`), nên không cần gì mới. Việc mở brain không ghi `viewed_as`.
- Test: `tests/python/test_audit_view_as.py`, `tests/js/test_view_as.js`.

## Xem như một tài khoản (từ 2026-12-31)

Chủ, hay người nhà cấp quyền cho (loại `view_as`), mở Javis đúng như một tài khoản khác thấy rồi quay về bằng một nút,
không ai phải đăng xuất. Lõi lo cơ chế (`server/account_view.py`, `dashboard/account-view.js`); gói quản lý người dùng
đặt nút và quyết định ai xem được ai. Máy không có tài khoản nào thì không có gì khác.

- **Ở đâu.** Trong bộ nhớ của máy chủ, gắn với phiên đăng nhập của người xem. Cookie không đổi. Khởi động lại, đăng xuất,
  một giờ không dùng, tám giờ tất cả, tài khoản bị khoá hay xoá, hết quyền xem: lần xem tự hết, trình duyệt lại là của người
  xem. Mỗi yêu cầu hỏi lại từ đầu.
- **Quyền của ai.** Yêu cầu, socket và lượt chat chạy với quyền của người được xem (`identity.view`: `user_id` là người đó,
  `viewer` là người thật sự ngồi đấy), nên không bao giờ hơn. Người xem không phải chủ thì `access.py` trả phần HẸP hơn của
  hai người ở mọi câu hỏi (`_in_view`). Riêng Sub Brain của chính người được xem thì mở cùng màn hình đó, chỉ để đọc, vì đoạn chat của họ nằm ở
  đấy; ngoài lần xem nó vẫn đóng với người xem. Code mới cứ hỏi `access.*` như thường là đúng; muốn biết ai đang ngồi đó thì hỏi
  `identity.viewer_of(uid)`.
- **Làm được gì: `account_view.ROUTES`.** Danh sách đóng trên mọi route lớp `member`: xem, thử riêng (đoạn chat), chỉ tài
  khoản thử, tự gửi (đã đọc), hay không bao giờ (khách đọc, đăng nhập và khoá, đồ dùng chung). **Thêm một route `member` là
  phải thêm một dòng ở đây**, thiếu thì route đó bị giữ lại và `test_account_view.py` đỏ. Trang của plugin (`/ext/...`) chỉ
  đọc; GET của plugin mà làm thay đổi thứ gì thì plugin phải tự hỏi.
- **Đoạn chat thử.** Nằm dưới mã `viewing-...` (`account_view.lane`), không ai đăng nhập được bằng mã đó. Người được xem
  không thấy, chủ không thấy trong danh sách của mình; chỉ người xem thấy, lúc đang xem đúng người đó. Lượt chat khi xem một
  người thật chỉ đọc, không chạy bằng tài khoản AI người đó tự đăng nhập, và tính tiền cho người xem.
- **Tài khoản thử** (`accounts.create(..., test=True)`): một tài khoản không bao giờ có mật khẩu, không gắn được Telegram hay
  Zalo, không ai nhận thông báo. Xem như nó thì bấm thật được, trừ thứ khách đọc và thứ người khác dùng chung. Gói quản lý
  người dùng tự lo việc không đếm nó vào số người. Phiên hay token ghi cho một tài khoản thử không bao giờ mở được gì
  (`config.may_sign_in`). **Việc nền nó hẹn chạy sau đó bằng quyền của chính nó**, không còn hẹp theo
  người xem nữa, nên gói chỉ mở cho một người không phải chủ tài khoản thử có quyền không hơn người đó.
- **Danh sách nào giữ sẵn theo tài khoản** (cache, khoá là mã người) thì phải thêm người xem vào khoá (`identity.viewer_of`),
  không thì bản hẹp và bản đủ lẫn vào nhau. Hỏi về một người ngoài yêu cầu của họ (gói WS, việc chạy sau) thì mang theo ngữ
  cảnh của lần xem (`main._member_frame_open`), và mã nào lấy `user_id` ra rồi dựng lại `Principal` thì giữ `viewer`.
- **Chỉ của người đó, ai xem cũng không thấy**: chat Telegram, Zalo đã gắn, tài khoản AI tự đăng nhập, việc riêng tư, lời ghi
  lúc việc còn riêng tư, nhãn và sao. Chuông của quản trị viên chỉ hiện thông báo nói rõ nó thuộc về đâu mà cả hai cùng mở được
  (`main._both_may_read`): loại thông báo mới thì mặc định không hiện.
- **Trang Team.** Quản trị viên đang xem như một người chỉ thấy team cả hai cùng ở, từ lúc cả hai đã vào
  (`team_people.rights`, `team_people.person_seen`): lời trong đó còn là của người khác.
- **Hai màn, một cookie.** Trang ghi tên lần xem nó được vẽ cho (`X-Javis-View` ở mỗi yêu cầu, `?view=` ở socket). Yêu cầu có
  thay đổi mà tên không khớp thì trả 409 `view_changed`, trang tự tải lại: tab cũ không bao giờ làm thay người nó không hiện.
  Trang của plugin không ghi tên lần xem, nên lần xem vừa hết thì mọi lệnh ghi `/ext/...` của phiên đó bị từ chối cho tới khi
  trình duyệt tải lại một trang (`account_view.drawn_before`).
- **Thanh trên cùng.** `account-mode.js` thấy `view` trong `javis-fresh` thì nạp nhóm `accountview`: thanh "Đang xem như" luôn
  nằm trên mọi lớp. **Lớp phủ kín màn hình mới phải thêm vào danh sách trong `account-view.css`**, không thì thanh che mất
  đầu của nó (`test_account_view.js` đỏ và chỉ tên lớp). Bản sao của người xem trong trình duyệt được cất riêng rồi trả lại
  (`chat-cache.js`, `javis.aside`).
- **Ai được báo.** Nhật ký bảo mật ghi lúc vào, lúc ra (kèm lý do, kể cả khi tự hết) và từng đoạn chat được mở (`viewed_as`). Người được xem thấy trong
  chuông ai đã xem, một lần mỗi giờ. Tài khoản thử thì không ai để báo.
- **Từ trang của gói**: `parent.JavisAccount.viewAs(mã, {label, short, back, test})`. `label` là vài chữ cạnh tên trên máy tính (tên
  nhóm quyền), `short` là tên gọi ngắn cho ô chat và bảng "Chưa có gì thay đổi". `back` là địa chỉ để quay về, `test` là địa chỉ mở tài khoản thử (nút "Bấm thật bằng Người thử"). Một chỗ
  trong trang của plugin viết là `/#p=ext:<mã gói>&at=<phần sau dấu # đã mã hoá>`. Lõi cũ không có hàm đó: gói giữ cách cũ. Trang của gói
  tự gửi yêu cầu nên tự báo khi bị giữ lại: gặp `blocked: "view"` thì gọi `parent.JavisAccount.answered(thân, true)` nếu là
  người bấm, bảng của lõi sẽ hiện.
- Test: `tests/python/test_account_view.py`, `tests/python/test_account_view_limits.py` (những đường vòng đã thử),
  `tests/js/test_account_view.js`.

## Người trong nhóm chat team (G1, từ 2026-12-17)

Nhóm chat team trước chỉ có chủ và agent. Giờ chủ thêm được người (tài khoản không phải chủ) vào nhóm; lõi nằm ở
`server/team_people.py`, bảng `team_people` trong `team.sqlite3`, route ở cuối `server/team_api.py`.

- Chủ là thành viên ngầm của mọi nhóm, không có dòng trong `team_people`. Máy không có người nào thì không chạy gì
  thêm: gói WS, danh sách, số chưa đọc của chủ y như cũ.
- Tin của người ghi `author_kind="member"`, `author_ref=<mã tài khoản>` (`sessions.append_team_message` chỉ nhận mã hợp
  lệ khác chủ), với `role="member"` chứ không phải `"user"`: mọi chỗ đọc tin cho model, tự học, nhắc lại, mô tả PR hay
  xuất file chỉ lấy dòng `user`/`assistant`, nên chữ của người không bao giờ thành lời của chủ. Chỗ đọc mới cũng phải
  giữ luật đó. Tự học bỏ hẳn chat nhóm (`learn.team_conversation`). `client_msg_id` lưu dạng `u:<mã>:<mã của trang>`;
  gửi lại trúng tin của người khác thì bị từ chối.
- Dòng hệ thống tới tay người chỉ giữ chữ gốc khi loại nằm trong `team_people.SAFE_SYSTEM_KINDS` (đã đọc chỗ ghi từng
  loại); loại khác, kể cả loại mới, thành một câu chung: dòng hệ thống có thể mang lỗi engine, tên gói, đường dẫn. Thêm
  loại dòng hệ thống mới thì mặc định người không thấy chữ gốc. Mọi câu từ chối người đọc đi qua `localefmt.chu`,
  không bao giờ chuyển nguyên lỗi nội bộ.
- Trang Team của chủ vẽ tin của người là bong bóng có tên và dấu người (`teams.js` `personMessageHtml`, từ 2026-12-31 vẽ
  trong `team-people.js`), không phải dòng hệ thống.
- Vào nhóm hỏi `team_people.may_enter` ở MỖI lần gọi route của người và MỖI gói WS gửi cho họ: tài khoản mở
  (`access.account_open`), dòng `team_people` còn `active`, và mở được brain của nhóm (`member_chat.brain_refusal`, qua
  `main._member_brain`). Nhóm không vào được trả 404 như nhóm không có. Chủ chỉ thêm được người đã mở được brain đó.
- Route của người (lớp `member`): `GET /me/teams`, `GET/POST /me/teams/{id}/messages`, `POST /me/teams/{id}/read`,
  `POST /me/teams/{id}/mute`. Trang tin chỉ từ lúc người đó vào nhóm, đã làm sạch (`team_people.clean_message`: không
  đường dẫn file, không reaction, kết cục trả lời, tên việc, gợi ý phán xử, ghi chú). Route của chủ:
  `GET/POST /teams/{id}/people`, `DELETE /teams/{id}/people/{user_id}`.
- Đã đọc: người dùng con trỏ `team_people.read_msg_id` (`sessions.team_unread_for` bỏ tin của chính họ); `teams.read_at`
  của chủ không bao giờ bị route của người chạm tới. Sự kiện đọc chỉ gửi về socket của chính người đó.
- Thông báo: chỉ người được nêu trong `people` của tin, một lần mỗi (nhóm, tin, người), bỏ qua khi họ tắt thông báo,
  vào hộp thư riêng của họ (`_bo_vao_hom_thu(..., user_id=...)`). Thông báo nhắc tên trong nhóm cho người không phải chủ không qua luật
  thông báo, sổ "cần làm", ngân sách đẩy hay thống kê của chủ (`main._person_decision`, 2026-12-17): khẩn thì rung máy
  của người đó, còn lại vào chuông ở dạng đã đọc; làm mới chuông chỉ gửi tới socket của người đó (`_member_send`), không
  tới socket của chủ. Mức khẩn nhiều nhất một lần mỗi phút cho mỗi (nhóm,
  người gửi, người nhận), các lần sau trong phút đó là thông báo lặng. Báo cáo việc nền của tài khoản
  (`_notify_owner(user_id=...)`) vẫn đi qua luật thông báo của chủ: để đợt sau.
- Gói WS: `TeamApi.fan_out` gửi bản đã làm sạch tới từng người (`TeamApiDeps.member_publish` = `main._member_send`).
  Tin đăng ngoài bộ chạy nhóm (lượt nhịp) phải gọi thêm `main._team_people_fan_out`.
- Agent chạy bằng quyền của chủ, nên chữ của người KHÔNG được vào prompt của agent hay bộ phán xử: đọc tin cho prompt
  thì truyền `people=False` (`team_messages_after`, `team_message_count`), lọc theo `team_runner.AGENT_VISIBLE_AUTHORS`.
  `team_decisions` không bao giờ trả tin của người và route ghim từ chối ghim nó. Tin của người không mở lượt agent,
  phán xử, việc hay đính kèm (`TeamRunner.post_member` chỉ lưu, phát và trả danh sách người cần báo).
- Giao diện cho người, cộng sự trả lời người bằng quyền của chính người gọi, đính kèm file của người: có từ 2026-12-31,
  mục ngay dưới.

## Một trang Team cho mọi người (từ 2026-12-31)

Trang Team là MỘT trang, của lõi, cho chủ và cho mọi người mà gói đã cài (Javis Business) đưa vào team. Gói không có màn
hình team, chat hay kho tin riêng: nó giữ ai ở team nào và được làm gì, lõi hỏi nó (`server/team_links.py`, loại câu hỏi
`team` ở trên). Không có gói như vậy thì trang, route và gói WS của chủ y như cũ.

**Thêm một chức năng vào trang Team thì phải nói nó dành cho ai.** `server/team_access.py` là bảng quyết định: mỗi route của
Team một dòng, `OWNER` (chỉ chủ) hoặc route anh em dưới `/me/teams` kèm quyền phải có. Thêm route Team mà quên dòng này là
`tests/python/test_team_access.py` đỏ. Mặc định an toàn là `OWNER`: chưa nghĩ xong thì để vậy, trang của người khác không
gọi được nó.

- Route của người nằm ở `server/team_member_api.py`, đăng ký bằng `@twin("<METHOD /me/teams/...>")`: lớp bọc tự kiểm tài
  khoản, team, từng quyền, và mốc giờ người đó vào team TRƯỚC khi chạy thân route. Không tự viết route `/me/teams` ở chỗ khác.
- Quyền: `enter` đọc, `send` nhắn, `files` gửi tệp, `agents` gọi cộng sự AI, `people` thêm bớt người, `chat` gỡ tin của người
  khác, `manage` đổi tên, chọn cộng sự và phó nhóm, lưu trữ, xoá. Giao việc, duyệt, thư mục làm việc, GitHub, reaction, đọc
  chính tả chỉ của chủ, vì một việc của cộng sự chạy bằng quyền của chủ.
- Người khác chủ không bao giờ thấy `agent_key`, `session_id`, `brain_id`, đường dẫn, prompt, model hay hạn mức: cộng sự được gọi
  bằng slug. `TeamApi.person_message` và `team_people.clean_message` là chỗ duy nhất làm sạch một tin; thêm khoá vào `meta` mà
  muốn người khác thấy thì thêm vào `team_people._SAFE_META`.
- Tệp người gửi trong team nằm ở kho riêng (`server/team_files.py`), mở theo mã, chỉ người trong team; tin bị gỡ thì tệp mất.
- **Cộng sự AI trả lời người khác chủ** (`server/team_answers.py`): chỉ khi được gọi bằng @, chạy trên luồng nhốt của chính
  người hỏi (quyền, AI, hạn mức của họ), mức chỉ đọc (`mode="suggest"`). Người hỏi không bao giờ đánh thức cộng sự của chủ, và
  cộng sự của chủ không đọc tin của người. Câu trả lời lưu `author_kind="member"` của người hỏi, `meta.agent` là cộng sự.
- `ctx.teams()` cho gói: `listed`, `get`, `ensure(key, name, everywhere=True)` (team mặc định của công ty, tìm lại bằng khoá,
  đứng đầu ở mọi brain, không lưu trữ hay xoá được), `set_people`, `bring` (chuyển chat cũ sang, giữ giờ, tệp, mốc đã đọc).
  `ctx.register_team_people(handler)` là phía gói: mọi thay đổi người từ trang Team đi qua `handler.change`, gói từ chối
  thì trang hiện đúng lời của gói. Chỉ plugin đi kèm và gói đã cài gọi được.
- Chỗ gói vẽ thêm trong cài đặt một team: slot `team.settings` (`dashboard/page-slots.js`, dữ liệu `{team_id, name, everywhere,
  may, owner}`). Trang của người khác chủ hỏi `GET /me/page-slots`; gói muốn vẽ cả ở đó thì khai `members=True`.

Giao diện: `dashboard/teams.js` giữ trạng thái và gọi máy chủ, `dashboard/team-people.js` (hàm thuần) vẽ những gì chỉ có khi có
thêm người. `isMember()` là "không phải chủ", `may(<quyền>)` là một quyền; hàm `call()` tự đổi `/teams` thành `/me/teams`. Một nút
mới mà người khác chủ chưa dùng được thì ẩn bằng một trong hai hàm đó; máy chủ vẫn là nơi quyết định. `/me/teams` báo người đó
có team thì menu mới có mục Team (`rail-layout.js` `MEMBER_OPTIONAL`, `console.js` `loadMemberPages`).

Test: `test_team_access.py`, `test_team_page_people.py`, `test_team_people_g1.py`, `tests/js/test_team_page_people_ui.js`.

## Việc của từng người và giao việc cho nhau (từ 2026-12-31)

Tab "Của team" trên trang Nhiệm vụ, danh sách việc của tài khoản không phải chủ, và giao việc trong chat team. Lõi giữ màn
hình và kho việc, không giữ quyền: không có nhà cấp quyền khai loại `member_task` thì không có tab, không có nút, mọi
đường API trả 404, trang Nhiệm vụ của chủ như trước.

- Lời hỏi (`access.member_task_allowed`): `{"kind": "member_task", "action": "own" | "view" | "give", "person": <mã tài
  khoản>, "team": <mã nhóm hoặc "">}`. `own`: tài khoản có danh sách việc của mình. `view`: thấy việc của người đó (trừ
  việc riêng tư và thói quen). `give` không kèm `team`: giao và sửa việc của người đó; kèm `team`: giao cho người cùng nhóm
  từ chat của nhóm. Chủ luôn có. Giá trị dự phòng là `False`, nhà cấp quyền lỗi hay trả sai kiểu thì không.
- Một bộ máy việc cho cả hai: `my_tasks.MyTasks` chạy lần thứ hai trên kho theo tài khoản
  (`STATE_DIR/.member-tasks/<mã>-<ngày tạo>/`), nên lịch lặp, nhắc giờ, tag, việc con của "Của tôi" sửa một chỗ là tài
  khoản nào cũng có. `server/member_tasks.py` chỉ thêm phần giao: `given`, trạng thái, nhật ký, trả lại, đổi người.
- Việc riêng tư không bao giờ rời máy chủ, kể cả với chủ. Lý do kẹt chỉ tới người làm và người được xem việc đó; cả nhóm
  chỉ thấy tên việc, hạn và trạng thái.
- Người nhận không sửa hay xoá được việc được giao, chỉ làm, báo kẹt, hỏi lại, trả lại. Người giao thường (không có `view`)
  chỉ thấy đúng việc mình giao.
- Trong chat team mỗi lần giao để lại đúng MỘT tin hệ thống (`meta.kind` = `task`, chỉ có mã người và mã việc). Thẻ
  (`dashboard/task-cards.js`) hỏi máy chủ trạng thái mới nhất qua `GET /team-tasks/cards`, gói `team_task` báo việc nào vừa
  đổi. Đổi trạng thái không thêm tin mới vào chat.
- Nút giao trong chat mở đúng form của trang Nhiệm vụ (`JavisTasks.openGive`). Không viết form hay kho thứ hai.
- Tách hẳn khỏi việc nhóm giao cho cộng sự AI: không đường nào ở đây chạy một lượt AI, kể cả khi tên việc có `@cộng sự`.
- Test: `tests/python/test_member_tasks.py`, `tests/js/test_tasks_team.js`, `tests/js/test_task_cards.js`.

## Đếm số máy cài Javis (E5b, từ 2026-12-14)

Chủ repo chốt 2026-12-14: Javis đếm số máy đang cài, bật sẵn, chạy im lặng, có công tắc tắt ở cuối trang Cài đặt. Chi
tiết kỹ thuật và việc máy chủ đếm (CL8) phải làm: `docs/dev/install-count.md`. Mã: `server/install_ping.py`.

- **Chỉ gửi đúng ba trường** `id` (mã ngẫu nhiên), `version`, `paid` (có plugin phân quyền đang chạy). Thêm trường nào
  là đổi lời hứa với người dùng: phải sửa `PRIVACY.md` trong cùng PR, và chủ repo phải đồng ý trước.
- **Tắt là không gửi gì**, kể cả tín hiệu "đã tắt", và không ghi file nào. Không có địa chỉ máy đếm thì cũng vậy.
- **Không nối việc đếm vào việc kiểm tra cập nhật**, và không bao giờ để nó chặn lượt chat hay lúc khởi động: một luồng
  nền, hết hạn sau 5 giây, không ném lỗi.
- Địa chỉ máy đếm là `https://api.javisos.com/api/ping` (`PING_URL`, CL8 chạy từ 2026-12-18). `JAVIS_INSTALL_PING_URL`
  đặt rồi (kể cả rỗng) thì thay địa chỉ đó: máy đếm tự dựng, máy giả khi test, hay rỗng là không gửi.
- **Test không bao giờ gọi máy đếm thật:** `tests/python/_paths.py` và `tests/run.py` đặt `JAVIS_INSTALL_PING_URL=""`
  cho mọi file test. Test nào cần gửi thì trỏ biến đó vào máy giả trên 127.0.0.1, như `test_install_ping.py`.
- `tests/python/test_install_ping.py` canh các điều trên và việc `PRIVACY.md` còn nói đủ: công tắc, 12 tháng, không lưu IP.

## Hỏi máy chủ phát hành: chỉ `release_feed.py`, 6 tiếng một lần (từ 2026-12-21)

Ngày 21/12/2026 Worker sau `git.javisos.com` hết 100.000 yêu cầu một ngày: mỗi lần gọi `/version` là một lần tải
`VERSION`, `CHANGELOG.md` và `ANNOUNCEMENTS.json` thì tải lại mỗi một đến hai phút, không lưu gì ra đĩa. Chủ repo chốt
2026-12-21:

- **Chỉ `server/release_feed.py` được hỏi các file phát hành.** Nó hỏi `VERSION` 6 tiếng một lần cộng một khoảng ngẫu
  nhiên (`INTERVAL`, `JITTER`) và một lần sau khi khởi động; chỉ khi `VERSION` nêu bản mà máy chưa giữ file thì mới tải
  `CHANGELOG.md`, các bản dịch và `ANNOUNCEMENTS.json`. Mọi yêu cầu gửi `If-None-Match`, kết quả lưu ở
  `STATE_DIR/release-feed/`.
- **Route và mã khác chỉ đọc** `release_feed.latest()`, `text()`, `stamp()`: không bao giờ ra mạng. Đừng thêm
  `httpx.get` tới `git.javisos.com` trong một route hay một vòng hỏi của dashboard; cần file mới thì thêm tên vào
  `main._release_feed_names()`.
- Nút "Kiểm tra lại" ở trang Cập nhật (`/changelog?refresh=1`) hỏi NGAY (`check("manual")`). Từ 2026-12-22
  `MANUAL_GAP` chỉ còn 3 giây, để một cú bấm đúp hay hai tab cùng bấm là
  một yêu cầu: mốc 10 phút cũ làm nút hiện lại kết quả cũ, không thấy được bản vừa phát hành. Lượt hỏi tay gửi kèm
  `?t=<giây>` để bản đệm của Cloudflare (đo 2026-12-22: `cf-cache-status: HIT` trên `VERSION`) không trả lời bằng
  bản trước đó; lượt theo lịch không gửi và vẫn dùng bản đệm. Trần là `MANUAL_MAX` lượt bấm mỗi `MANUAL_WINDOW`
  (người thật không chạm tới, một vòng lặp gọi `refresh=1` thì dừng ở đó). Lượt theo lịch nhận `VERSION` CŨ HƠN bản
  đang giữ thì hỏi thêm một lần qua bản đệm rồi mới tin, để bản đệm cũ không xoá kết quả của một lượt bấm.
- Hệ quả: tin trong `ANNOUNCEMENTS.json` tới máy cùng bản phát hành kế tiếp, không phải trong vài phút.
- **Test không hỏi máy chủ thật:** `tests/python/_paths.py` và `tests/run.py` đặt `JAVIS_RELEASE_FEED_URL=""`;
  `test_release_feed.py` trỏ biến đó vào máy giả trên 127.0.0.1.
- Cùng đợt: kết nối `npx` khởi động hỏng thì lần chạy lại phải chờ (`npx_cache.START_WAITS`: 1 phút, 5 phút, 30 phút,
  6 tiếng), vì mỗi lần chạy lại có thể tải lại gói từ `git.javisos.com`. Hành động của người (nút kiểm tra, lưu kết
  nối, đăng nhập lại Zalo) gọi `npx_cache.start_reset`. Thêm vòng tự thử lại mới thì đi qua `mcp_client`, đừng tự gọi
  `npx` theo chu kỳ.

**Bản cài bằng git: tải đủ lịch sử một lần (`server/full_clone.py`, từ 2026-12-21).** Bộ cài desktop clone bằng `--filter=blob:none`, nên lệnh xem lịch sử (`git log -p`, `git blame`...) làm git tự tải lẻ từng commit từ `git.javisos.com`. Server tự chạy một lần `git fetch --refetch --no-filter` vài phút sau khi khởi động rồi gỡ bộ lọc. Đừng thêm lệnh git nào trong thư mục cài mà cần mạng theo từng commit, và đừng bật lại bộ lọc.

## Viết CHANGELOG.md

Chủ repo đọc nhật ký cập nhật trên màn hình dọc (2026-08-12), nên viết CHO NGƯỜI ĐỌC TRÊN ĐIỆN
THOẠI, không phải cho lập trình viên đọc diff:

- Nhiều nhất 3 đến 4 gạch đầu dòng mỗi phiên bản, mỗi cái 1 đến 2 câu.
- Nói NGƯỜI DÙNG THẤY GÌ KHÁC, đừng kể tên hàm và đường dẫn file. Chi tiết kỹ thuật để trong
  thân commit và phần mô tả PR.
- Dùng `**` và dấu nháy ngược vừa phải. Trang có render markdown, nhưng một dòng dày đặc ký
  hiệu thì đọc trên màn hẹp rất mệt.
- **Từ 0.68.0 viết HAI bản:** khối tiếng Việt (bản gốc) và khối tiếng Anh, cùng số nhóm `###`.
  Trang Cập nhật hiện bản tiếng Anh cho thiết bị đọc tiếng Anh. Từ 2026-11-04 cả hai viết trong
  cùng file `changelog.d/<slug>.md` (khối `## vi` và `## en`); bot chép sang `CHANGELOG.md` và
  `CHANGELOG.en.md`. `tests/python/test_nhat_ky_song_ngu.py` vẫn canh hai file nhật ký.

## Ngôn ngữ của commit, PR và code (từ 0.68.0)

Repo mở cho người đóng góp quốc tế, nên phần NGƯỜI NGOÀI ĐỌC viết bằng tiếng Anh:

- **Commit message, tiêu đề và mô tả PR:** tiếng Anh.
- **Mọi code mới viết tiếng Anh** (chủ repo chốt 15/10/2026): tên module, hàm, biến, trường dữ
  liệu, comment, docstring, tên test và câu in trong `check(...)`, kể cả khi thêm vào một file cũ
  đang viết tiếng Việt. Không dịch lại phần code cũ không đụng tới. Chữ hiện cho người dùng đi qua
  i18n (`vi.json` có dấu, `en.json`). Bảng từ điển định danh tiếng Việt cũ cho người nước ngoài ở
  `docs/dev/GLOSSARY.md`, kiến trúc ở `ARCHITECTURE.md`.
- **Giữ tiếng Việt:** `CHANGELOG.md` (bản gốc, chủ repo đọc), file quy ước này, spec trong
  `docs/dev/`. Prompt gửi cho model thì viết tiếng Anh từ 15/11/2026 (xem mục "Chữ hiện lên màn hình").
- PR từ người ngoài không cần đụng `VERSION`/CHANGELOG: người merge thêm file `changelog.d/`.

## Bản dịch README và hướng dẫn cài nhanh (từ 0.69.0)

- `README.md` và `QUICKSTART.en.md` (tiếng Anh) là bản gốc. Bản tiếng Việt ở `docs/i18n/vi/` và
  `QUICKSTART.md` vẫn sửa tay cùng lúc như trước.
- Các bản khác ở `docs/i18n/<mã>/` (Trung, Tây Ban Nha, Nhật, Hindi, Bồ Đào Nha, Hàn, Nga, Đức,
  Pháp, Indonesia) là bản MÁY DỊCH. Thanh chọn ngôn ngữ sinh từ danh sách `LANGS` trong
  `tools/check_translations.py` bằng lệnh `--bars`, đừng sửa tay từng file. Dòng đầu mỗi file ghi
  file gốc và hash của nó lúc dịch. Sửa README tiếng Anh xong KHÔNG bắt buộc dịch lại ngay:
  workflow **Translations** sẽ cảnh báo bản nào đã cũ. Khi dịch lại, chạy
  `python tools/check_translations.py --stamp <file>` để cập nhật hash.
- Hình động trong README nằm ở `docs/assets/diagrams/*.svg`: chữ trong hình là tiếng Anh, mọi
  bản dịch dùng chung. Chú thích (alt) của hình thì dịch theo từng bản.
- `tests/python/test_machine_translations.py` canh link chết, anchor lệch và dấu gạch dài trong
  các bản dịch, nên dịch lại xong phải chạy test này.
- **Giao diện chỉ có tiếng Anh và tiếng Việt** (chủ repo chốt 08/11/2026, bỏ tiếng
  Đức). File `dashboard/i18n/de.json` đã bị gỡ; đừng nhận thêm từ điển giao diện thứ tiếng khác. Cơ chế đọc từ điển
  chỉ-giao-diện (`dashboard_only_languages`) vẫn để đó, nhưng không có file nào để nó nhận. Mục dưới là lịch sử.
- Server, giọng đọc và tài liệu hướng dẫn đầy đủ chỉ giữ tiếng Anh và tiếng Việt. Chủ repo chốt
  ngày 2026-10-03: thêm thứ tiếng ĐẦY ĐỦ (lang_registry) khi có người dùng thật cần. Từ 0.99.0
  (chủ chốt 2026-10-12, nhận tiếng Đức của @sirschnake) bản dịch CHỈ DASHBOARD (`dashboard/i18n/xx.json`)
  được nhận riêng: nó hiện cho trình duyệt thứ tiếng đó và có trong ô chọn ngôn ngữ, còn server lưu
  `ui_lang` là tiếng Anh (`uiLangForServer` trong console.js) để Telegram, việc nền, giọng đọc ra
  tiếng Anh thay vì rơi về tiếng Việt.

## Kiểm tra trước khi phát hành trên máy cloud (từ 0.686.1)

GitHub Actions không còn là chốt bắt buộc: bản mới được kiểm ngay trong phiên Claude Code trên cloud rồi phát hành.

1. Môi trường cloud có kịch bản khởi động: lấy mã từ `git.javisos.com` khi chưa có, và tạo `javis-os/.venv` Python 3.12
   (giống CI) với `requirements.txt` cộng `pytest` (CI cài riêng, không phải gói của app). `tests/run.py` tự dùng `.venv`
   đó, và lệnh kiểm dừng ngay nếu thiếu `pytest`.
2. Kiểm: `python tests/run.py --jobs 4 --known tests/known_failures.json`. Dòng cuối `RELEASE CHECK: OK` là phát hành được.
3. `tests/known_failures.json` chỉ ghi test đỏ vì lý do nằm ngoài mã, mỗi dòng kèm lý do. Test đỏ mới, hoặc test trong
   danh sách đã xanh lại, đều làm lệnh đỏ, nên danh sách không che được lỗi mới và không nằm đó mãi.
4. Đang sửa thì chỉ chạy test liên quan (`python tests/run.py <từ khoá>`); cả bộ chạy một lần trước khi phát hành.
5. Phát hành: merge PR, workflow **Release** trên GitHub đánh số. Khi `VERSION` trên `main` đổi, workflow **Publish image**
   (`.github/workflows/publish-image.yml`) tự lo image: `git.javisos.com` chưa có bản đó thì nó build bằng chính
   `tools/image/build.sh` và đẩy lên đó (xác thực bằng token OIDC của GitHub, không có mã bí mật nào lưu sẵn; kho chỉ nhận
   token từ đúng file workflow này trên `main`), rồi chép đúng image đó sang `ghcr.io/blogminhquy/javis-os` (số bản và
   `latest`) cho máy Docker cài trước 0.686.0. Từ 2026-12-02: bản do phiên khác phát hành từng nằm không có image vì không
   ai nhớ build. Nhiều bản dồn dập thì chỉ bản mới nhất được build.
6. Máy cloud chỉ build khi GitHub không build được:
   `PROXY_CA=/root/.ccr/ca-bundle.crt JAVIS_PUSH_TOKEN_FILE=<file khoá> tools/image/build.sh` (bật Docker trước bằng `dockerd &`).
   Workflow thấy image đã có thì chỉ chép sang ghcr.io; nếu nó đã chạy xong trước đó thì bấm **Run workflow** để chép lại.
7. File cài đặt chỉ build lại khi `packaging/` đổi, rồi đẩy bằng `python tools/image/publish_download.py <file> desktop/<tên>`.
   GitHub không còn build hay đăng image và file cài khi merge (`release.yml` chỉ đánh số, `docker-publish.yml` và
   `desktop-installers.yml` trên `main` chỉ chạy tay).
   **Riêng `JavisOS-Setup.exe` không build trên máy cloud (từ 2026-12-06):** file này ký số qua SignPath, mà SignPath chỉ
   ký file do workflow trên GitHub build. Bộ cài Windows đổi thì bấm **Run workflow** ở *Desktop installers* trên `main`,
   chủ repo duyệt yêu cầu ký ở SignPath trong hai tiếng, rồi chép đúng file đã ký trên release `desktop` sang link tải.
   Lệnh ở mục "Publishing a signed installer" của `docs/code-signing-policy.md`. Đẩy một `.exe` build chỗ khác lên
   `dl/desktop/` là thay file đã ký bằng file chưa ký.
8. Bản dự phòng tự theo GitHub (từ 2026-12-02). `git.javisos.com` hỏi GitHub trước; GitHub không trả lời thì đọc bản sao
   trên Cloudflare R2, cuối cùng mới tới bản cũ trên GitLab. Workflow **Mirror to R2** (`.github/workflows/mirror-r2.yml`)
   chạy `tools/mirror/sync_r2.py` sau mỗi lần đẩy lên `main` và 10 phút một lần: chép javis-os, javis-store, javis-zalo
   (bản git tĩnh), file lẻ máy cài đọc, gói store và file nén từng tag của javis-zalo. Chỉ chép thứ đã đổi, xác thực bằng
   token OIDC như workflow image nhưng chỉ được ghi các khoá dự phòng. File nén theo tag ghi một lần rồi không bao giờ
   thay, vì npm nhớ byte của bản đã cài. Muốn chạy tay từ máy cloud:
   `JAVIS_PUSH_TOKEN_FILE=<file khoá> python tools/mirror/sync_r2.py` (thêm `--dry-run` để chỉ xem).
9. Kho image tự dọn (từ 2026-12-25). Bước cuối của **Publish image** gọi `tools/image/cleanup.py --keep 10`: `git.javisos.com` giữ
   10 số bản cao nhất cùng `latest`, bản cũ hơn bị gỡ. Bản cũ vẫn còn đủ ở `ghcr.io/blogminhquy/javis-os`.
   - Luật xoá nằm ở `tools/image/registry_cleanup.mjs`, chạy trong Worker `javisos-registry` (phần còn lại của Worker đó chỉ có
     trên Cloudflare). Sửa file này xong phải triển khai lại Worker kèm nó thì luật mới mới có hiệu lực. Worker chưa có phần
     dọn thì bước này chỉ ghi một dòng rồi bỏ qua.
   - Một file chỉ bị xoá khi không còn manifest nào của BẤT KỲ kho image nào nhắc tới nó, và nó đã đủ một ngày tuổi: lúc đang đẩy
     bản mới, file lên trước, manifest và tag lên sau, nên file vừa lên trông như không ai dùng.
   - Dọn lỗi không làm đỏ lượt phát hành; bản sau dọn tiếp phần còn sót.
   - Xem trước từ máy cloud: `JAVIS_PUSH_TOKEN_FILE=<file khoá> python tools/image/cleanup.py --keep 10 --dry-run`.
