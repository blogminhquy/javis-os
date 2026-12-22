# Nghiệm thu Cloud và Local

Nhánh `feature/cloud-local-execution` trong `blogminhquy/javis-os` bắt đầu tại `c92bcc2e572546ce85c582223da93e13b40cd8e8`. Đã tích hợp main đến `7e30f7df` trên nhánh tính năng và mở [PR #2649](https://github.com/blogminhquy/javis-os/pull/2649). Không thay đổi dependency sản phẩm hay VERSION.

## Bỏ bước thiết lập, gửi thẳng

Nhánh `claude/cloud-or-local-picker` bỏ bước **Kết nối và kiểm tra** của mục dưới. Codex gửi thẳng, Claude Code mở trang của hãng với tin điền sẵn. Mục dưới giữ lại để tra lịch sử, `test_cloud_setup.py` và `cloud-setup.js` không còn. Lý do và giới hạn có trong [hướng dẫn](docs/dev/cloud-local-execution.md), kiểm thử ở `tests/python/test_cloud_direct.py`.

## Thiết lập trong dashboard sau 0.781.2

[PR #2655](https://github.com/blogminhquy/javis-os/pull/2655) đã đưa bộ chọn vào bản 0.781.2. Nhánh `feature/cloud-setup-dashboard` bổ sung thiết lập theo từng chat. Xem [hướng dẫn](docs/dev/cloud-local-execution.md). Cấu hình quản trị vẫn được tôn trọng. Khi chưa đặt biến môi trường, chủ dashboard có thể kiểm tra Cloud và chọn dùng sau khi kết quả khớp. Không tự gửi bản nháp.

- Kiểm tra bằng `python tests/run.py test_cloud_ github project_repos test_route_access windows_no_console loop_blocking_budget --jobs 4 -v` và `python tests/run.py --js --jobs 4 -v`. Kiểm thử riêng bằng Chromium ở 320, 390 và 1440 px dùng dịch vụ giả lập. Luồng HTTP, SQLite, kiểm tra trùng phiên, tiếp tục hai lượt và dọn sau khi xóa chat có trong `tests/python/test_cloud_setup.py`.
- Xác minh bằng phản hồi của model. Không có API xác nhận model thật trong phiên Claude hosted. CLI của Claude chỉ nhận tin, phải xác nhận phản hồi từ web. Phiên Codex trống chưa có dự án không chứng minh Cloud đã mở đúng mã. Không coi việc đăng nhập thành công là nghiệm thu checkout.
- Khi cần ngừng sử dụng, chọn Local trước khi gửi hoặc mở chat mới. Quản trị viên có thể tắt cờ của hãng một cách tường minh. Giữ cơ sở dữ liệu khi quay lại bản trước và không tự gửi lại yêu cầu đang chờ kết quả.

### Kiểm tra bổ sung trên bản thiết lập

- Kiểm thử Chromium 20 trạng thái, bao gồm mở lại khi đang chờ, xác nhận sai rồi sửa và quay lại Local. Thêm kiểm thử giữ lựa chọn khi tạo chat trong nhóm có dự án mặc định, tài khoản bị tắt và không dùng chung phiên Claude.
- Javis Gate với kho mẫu riêng, hai nhánh và không có workflow. Cả hai nhà cung cấp qua kiểm tra đăng nhập và GitHub. Codex trả đúng dự án, mã commit và mã thử. Chỉ quan sát thấy phản hồi văn bản, không có sự kiện thực thi lệnh. CLI 0.179.0 từ chối tham số model khi tiếp tục phiên. Đã tái hiện bằng CLI thật không đăng nhập, bỏ tham số model và môi trường khi tiếp tục và bổ sung kiểm thử. Chưa xác nhận được nội dung tệp qua lượt tiếp theo trên dịch vụ thật. Chưa gửi tin tới phiên Claude hosted thật.

## Kiểm tra sau khi phát hành 0.781.0

[PR #2649](https://github.com/blogminhquy/javis-os/pull/2649) đã vào main tại `ec29199a`, bản phát hành `e0c6fabd`. Các thay đổi sau đây thuộc nhánh riêng `fix/cloud-live-preflight`. Bộ chọn hiển thị mặc định trên bản mới. Không cần chỉnh Docker. Đặt `JAVIS_CLOUD_PICKER=0` để tắt. Cloud chỉ nhận yêu cầu khi bật riêng adapter và đã xác minh môi trường.

- Trên mã dashboard và server từ image 0.781.0, Chromium với GitHub giả lập trả về `picker=false` khi tắt cờ. Bật riêng `JAVIS_CLOUD_PICKER=1` hiện Cloud cạnh repo và đổi sang Local được. Gửi Cloud vẫn cần cờ riêng, quyền và cấu hình đã xác minh. Tệp Compose bổ sung và cách khôi phục nằm trong [hướng dẫn](docs/dev/cloud-local-execution.md).
- Từ Javis Gate, Codex 0.179.0 trả đúng mã thử hai lượt cùng một phiên trong môi trường trống. CLI yêu cầu thư mục Git ngay cả với Cloud. Bản sửa khởi tạo Git trống tạm thời cho mỗi lượt và hỗ trợ ID môi trường có phạm vi tài khoản. Chưa xác minh checkout của repo GitHub hai nhánh hay thu hồi quyền thật.
- Lần thử tạo phiên Claude Code thật không nhận được ID hay URL. CLI 2.1.353 yêu cầu terminal tương tác để mở phiên hosted. Nhánh sửa hỗ trợ phiên hosted riêng đã mở và xác minh, không dùng lại ID sau khi xóa chat. Với pool tự quản, kiểm tra biên nhận tạo phiên bằng JSON. Chỉ báo đã nhận tin khi có biên nhận đúng phiên. Cả hai đường mới được thử bằng fixture. Chưa hoàn thành hai lượt Claude thật.
- Kiểm thử nhánh sửa bằng `python tests/run.py test_cloud_ windows_no_console loop_blocking_budget deploy_environment hostinger_compose_size hostinger_khong_traefik domain_setup_ui github project_repos test_route_access --jobs 4 -v` đạt 42/42 tệp. Ruff, mypy, compileall và cấu hình Compose chuẩn, Hostinger đạt. Kiểm tra giao diện ở 390 px đạt 13 trạng thái với dịch vụ giả lập. Chưa bật adapter trên máy thật.

## Phạm vi ban đầu của PR #2649

- `dashboard/cloud-execution.js`, `github-connect.js`, `app.js` và bộ chọn model dùng chung chat hiện có. Bản nháp chưa có sid chỉ giữ lựa chọn trong tab. Người dùng có thể chọn Local, đổi nhánh, mở lại phiên hoặc mở chat mới từ một phiên đã khóa.
- `server/routes/cloud.py`, `cloud_store.py`, `cloud_runner.py`, `sessions.py` và `main.py` kiểm tra chủ, brain, repo, tài khoản và revision trước khi vào luồng Local. Schema bổ sung tự tạo khi mở SQLite. Lượt chưa rõ kết quả không tự gửi lại lên Cloud. Có kiểm tra khóa qua HTTP và WebSocket.
- `cloud_process.py`, `cloud_codex.py` và `cloud_claude.py` điều phối CLI theo hồ sơ với stdin, giới hạn bộ nhớ đầu ra, timeout và hai tiến trình đồng thời. Codex đọc JSONL và tiếp tục theo UUID. Claude gửi tiếp theo ID, chỉ báo nhận tin và liên kết. Không có hủy từ xa hoặc tự chuyển hãng.
- `cloud_results.py` kiểm tra nhánh và SHA do chủ cung cấp, đối chiếu PR và theo dõi CI. `cloud_gate.py` cho phép đọc tổng mã HTTP một lần. Chủ xem lại trong ô nhập trước khi gửi.
- [Hướng dẫn bật, kiểm tra và rollback](docs/dev/cloud-local-execution.md) và [smoke test có kiểm soát](tools/cloud_smoke.py). Trong bản 0.781.0 tất cả cờ đều tắt mặc định. Chỉ bật adapter khi đã xác minh bộ cấu hình tương ứng trong `JAVIS_CLOUD_VERIFIED`. Rollback bằng cách tắt cờ và khởi động lại sau khi kiểm tra lượt đang chạy. Giữ SQLite và mã hiểu khóa cũ.

## Bằng chứng và giới hạn

- Kiểm tra CLI thật không gửi tác vụ. Codex 0.172.0-alpha.2 thiếu cờ Cloud. Codex 0.179.0 có ChatGPT, hỗ trợ exec Cloud và resume với JSONL, chọn môi trường bằng `--env`. Claude Code 2.1.353 có cờ Cloud nhưng chưa đăng nhập. Không có sandbox từ xa được phép để dùng quota hoặc thử thu hồi quyền.
- FastAPI, WebSocket, SQLite, Git, subprocess và dashboard Chromium chạy thật. Dịch vụ GitHub và phản hồi hai CLI dùng fixture. Mỗi adapter có hai lượt cùng phiên, kiểm tra gửi lặp, cô lập Local và lưu câu trả lời. Local tạo worktree Git thật tại nhánh develop. Chưa chạy một lượt model trả phí. Các ca thử tính năng không tạo PR hay kích hoạt CI trên repo thật. PR triển khai #2649 chạy CI riêng.
- Kiểm tra Git Claude với hai nhánh qua upload-pack cô lập, lấy một đối tượng commit, 2.164 byte tệp trong .git, không checkout. Sai SHA bị chặn. Đây là đo trong sandbox tổng hợp.
- Đo bằng wait4 trên Linux, gồm khởi động Python và dependency. Test hai adapter dùng CPU 0,637 giây và RSS đỉnh 31.524 KiB. Test socket Claude dùng 3,46 giây CPU và 120.792 KiB. Test Local gồm worktree và retry dùng 3,43 giây CPU và 132.888 KiB. Không ngoại suy mức tiết kiệm hoặc chi phí dịch vụ thật.
- 50 ảnh dashboard trong Javis-UI.zip và kịch bản chạy lại. Đối chiếu riêng với HTML duyệt ở 320×670, 390×844, 1024×768, 1440×900. Sáng, tối, sidebar, hai lối chọn, nhãn dài, Escape, model, Cloud, Local, khóa, cấp quyền, khôi phục lịch sử, gửi tiếp. Không lỗi console hoặc tràn ngang trong các ca đã chạy. Bàn phím mô phỏng bằng giảm chiều cao. Bản đóng gói đã chạy lại ở 390 px.
- Cần xác minh thủ công kết quả Cloud, quyền của nhà cung cấp và setup. Cache chỉ lưu nhãn thiết lập đã xác minh. Không tự cài môi trường, suy ra branch, tải transcript Claude, gọi callback MCP, review chéo hoặc tự tiếp tục sau unknown. Gate chỉ hỗ trợ thống kê từ nguồn log đã cấu hình. Không thử trên thiết bị vật lý.

## Kết quả kiểm thử

Đếm theo tệp của tests/run.py. Các nhóm có phần trùng nhau. Không cộng dồn, không quy đổi thành số test case. Các lần chạy riêng của pytest có thể có skip theo hệ điều hành.

| Lệnh hoặc phạm vi | Kết quả |
| --- | --- |
| `python tests/run.py test_cloud_ -v` | 10/10, gồm 9 Python và 1 JS |
| `python tests/run.py github --jobs 3 -v` | 23/23 |
| `python tests/run.py project_repos --jobs 2 -v` | 2/2 |
| `python tests/run.py test_route_access -v` | 1/1 |
| `python tests/run.py --js --jobs 3 -v` | 501/501 |
| Lọc Python theo các hàm session, socket, routing, lưu lượt đã sửa, cộng Cloud, route access và ignore_files | 48/48 sau khi đưa tệp Git mới vào commit |
| `python -m compileall -q server system/plugins tools/cloud_smoke.py`, `node --check` từng JS đã sửa, `python tools/release.py check`, `git diff --check` | Đạt |
| Ruff `--select E9,F,B023` trên module Cloud, smoke và test Python mới. mypy `--follow-imports=skip --ignore-missing-imports --check-untyped-defs` trên 10 tệp triển khai | Đạt, chỉ kiểm tra phạm vi đã nêu |
| `python tests/run.py --py --jobs 4 --timeout 1200 -v` | 1.516/1.520 tệp qua, 4 lỗi, 2.062 giây. Bản sao khi đang triển khai, trước các sửa cuối và một số test mới. |
| Chạy lại riêng bốn tệp lỗi trên nhánh đã commit | 4/4 qua. Không sửa test gốc. |

Ba lỗi môi trường cũng tái hiện tại c92bcc2e. `test_antigravity_stop.py` cần tiến trình cha thu hồi tiến trình cháu đã dừng. Chạy qua Linux child subreaper, riêng pytest báo 11 pass và 1 skip theo nền tảng. `test_ba_loi_mac_va_telegram.py` cần HOME không có Codex. `test_terminal_cmd_goc.py` giả định PATH không có hai bản sao ~/.local/bin. Lần chạy lại dùng HOME tạm, PATH chỉ có venv/bin, /usr/bin và /bin. `test_ignore_files.py` bắt đúng tệp mới chưa track ở bản chụp giữa chặng. Đã đưa toàn bộ mã mới vào commit và chạy lại. Các nhóm đều được đếm theo tệp, runner không thống kê tổng số case skip bên trong từng tệp.

## Rà soát trước khi merge

- Ghi tin Cloud, tạo lượt và khóa phiên trong cùng giao dịch SQLite. Test chủ động làm INSERT thất bại rồi gửi lại, chỉ tạo một lượt.
- Chuẩn bị Git trước khi đánh dấu đã gửi Claude. Nếu chuẩn bị thất bại và chưa gọi CLI, cho phép chủ gửi yêu cầu mới. Không tự gửi lại sau trạng thái chưa rõ.
- Đổi lượt sẽ xóa trạng thái CI cũ. Test dashboard mô phỏng sự kiện trùng và phản hồi lịch sử từ lượt trước về trễ.
- Bản tích hợp chạy qua 41/41 tệp liên quan, kiểm tra fragment, compileall, Ruff và mypy theo phạm vi trên. GitHub kiểm tra lại từng commit của PR.
- Rà soát lần hai đã bổ sung kiểm tra tài khoản API, phương thức đăng nhập Claude, SHA sau thời gian chờ và worktree trước khi chạy. Với Codex chỉ dùng môi trường đã xác minh ghim đúng SHA. Máy chủ kiểm tra lại khi xóa phiên và giải phóng tiến trình khi đầu ra quá giới hạn.
- Tin nhắn chờ gắn với ID lượt. Mất đồng bộ thì khôi phục bản nháp. Kiểm thử JS đạt 502/502 tệp sau khi cập nhật bản dịch và xử lý kết nối lại.
- Codex Local kiểm tra ID tài khoản trong hồ sơ trước khi chạy và từ chối đổi model tự động nếu model đã khóa biến mất khỏi danh mục. Có test đăng nhập lại cùng hồ sơ, thiếu xác thực trên đĩa và đổi danh mục giữa hai lượt.
- Test WebSocket với lời chào và hai tài khoản đã tái hiện việc gọi đường tắt thuê bao dùng tài khoản chính. Phiên gắn repo nay dùng engine đã chọn. Chạy lại nhóm Cloud, CLI project và Fast Path đạt 13/13 tệp.
- CI trên `60387a18` phát hiện thiếu cập nhật bảng route, lời gọi đồng bộ trong luồng async, cờ Windows, module trong bộ thử WebSocket giọng nói và đường chọn thư mục dùng chung cho bốn engine. Đã chuyển thao tác đọc sang luồng phụ, thêm cờ ẩn console và dùng hàm chọn thư mục hiện có với worktree đã kiểm chứng. Chỉ thêm hai module thực vào môi trường test giọng nói, giữ nguyên mọi assertion. Chụp lại bảng route bằng `python tests/python/test_route_table.py --update` và đối chiếu 989 mục cũ cùng thứ tự và nhóm cha. Thêm một router cùng năm endpoint. Chạy lại nhóm 51/51 và 5/5 tệp, có phần trùng.
- Sau khi đồng bộ main 0.780.1, 52/52 tệp liên quan đã đạt. Nhóm CI cuối phát hiện dấu chọn chưa dùng thư viện icon của dashboard. Đã thay bằng icon Lucide của Javis, bổ sung aria-pressed và cập nhật phiên bản cache.
- Push nhánh tính năng và mở PR không chạy Release. Sau merge, main có thể tự đánh phiên bản, xuất bản Docker image latest và khiến các máy dùng Watchtower tự cập nhật.

## Nhật ký checkpoint

- 0. Checked CLI help and official docs. Installed Codex alpha lacks exec Cloud. Stable 0.179.0 uses --env and supports exec resume --cloud. Claude 2.1.353 supports --cloud but is signed out. No verified sandbox, keep remote submission disabled unless explicitly configured.
- 1. Red test with python tests/python/test_cloud_execution.py, missing cloud_store. Next add transactional selection and dispatch.
- Baseline python tests/run.py github --jobs 4 and project_repos passed 23 + 2 files.
- 1. SessionStore migration, admission, owner routes and guards added. Three execution and two policy cases passed. test_cloud_http.py passed against fixture GitHub with real Git develop worktree. Route access test caught sorting, corrected via its --update command. Next integrate composer.
- 2. Added composer integration and eight-connection JS matrix. GitHub regression group 23/23. Initial browser click closed the menu via the document handler, now stopped on the shortcut. First full JS run 498/501. Fixed the turn_done hook, dynamic i18n key and deferred the execution module outside the core bundle. Retest in progress.
- 3. Codex JSONL contract handles split UTF-8, resume UUID, approval, recovered text and public events. Adapter tests passed using fixtures. No live submission.
- 4. Claude bootstrap and stdin follow-up, bounded process worker and replay. test_cloud_adapters.py passed 3 fixtures, test_cloud_process.py passed two turns per adapter via fixture executables. No Claude transcript inferred. JS suite rerun 501/501 files passed. Next verify remote GitHub results and restricted logs.
- 5. Cloud GitHub results verified by branch and full SHA supplied by the owner. The watcher reads CI only, no Local ship queue. Two fixture tests cover PR reuse, draft, red checks, wrong SHA and fork. Setup fingerprints use manifest object IDs and explicitly verified recipe labels only. Live PR creation and provider setup untested.
- 6. Optional one-time local HTTP status counts. No shell, remote target, raw log text or automatic delivery. test_cloud_gate.py covered denial, scope, expiry, replay and untrusted log fields. Next review and acceptance.
- 7a. Reviewed the picker with the reference offline at all four sizes. In the real dashboard, 46 Playwright captures covered the sidebar, reduced mobile viewport, Gate deny/allow, lock, new chat and restore. Fixed the missing Cloud icon, dialog scope, queued send path, identity binding, replay, an inherited-project bypass and initial Local failure rollback. Cloud group 9/9 files. Two voice source guards found the extra queued call in a later JS run (499/501). Reused guiTinCho, rerun underway. tools/cloud_smoke.py in probe mode verified Codex 0.179.0, Claude returned login. No sandbox submissions.
- 7b. Added worker snapshot and subscriber disconnect tests, a real Git upload-pack with two refs and a restarted CI watcher test. The thin context contained a single commit object and 2164 bytes of Git files. JS rerun 501/501. GitHub 23/23, project_repos 2/2 and route access 1/1. Final Playwright pass captured 50 states, including sensitive draft rejection and a second message after restore. Release fragment and docs added. The broader runs copied the checkout while some new files were not yet tracked. Test ignore_files passed on the committed source, repeat after the last commit.
- 7c. The socket test now rejects a changed principal, unavailable provider, sensitive text and Local GitHub write endpoints, then requests the missing sequence. Passed standalone. Fixed type annotations on process streams and concurrency maps after mypy. A test-only Linux subreaper and empty HOME without Codex on PATH passed the two baseline tests plus ignore_files (3/3). No existing tests modified.
- 7d. Added two Codex socket turns with JSONL fixture, replayed both request IDs and checked one stored answer each. Both provider socket cases passed. python tests/run.py test_cloud_ -v passed 10/10 files. test_terminal_cmd_goc.py also reproduced on the base due to duplicate PATH entries. All four earlier failures passed together in the isolated rerun.
