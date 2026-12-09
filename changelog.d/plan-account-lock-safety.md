---
bump: minor
title: A locked plan account pauses its card; Antigravity cards warn about the lock risk
---
## vi
### Thêm mới
- **Cầu dao khi tài khoản gói bị khoá.** Nhà cung cấp báo đã khoá một tài khoản (ví dụ Google: "disabled in this account for violation of Terms of Service") thì Javis ngắt cả thẻ đó, không chạy tiếp bằng tài khoản kế của thẻ. Chat, chatbot, workflow, nhóm và việc nền chuyển sang thẻ kế trong Thứ tự dùng, chuông báo một lần kèm việc cần làm. Trước đây Javis coi đó là lỗi thường: chạy lại ngay việc đó bằng tài khoản Google kế, rồi 6 tiếng sau thử lại tài khoản đã bị khoá.
- **Mở lại thẻ do bạn quyết.** Tắt hoặc Gỡ tài khoản bị khoá trong danh sách tài khoản của thẻ thì thẻ chạy lại bằng các tài khoản còn lại; chọn lại thẻ làm model chính cũng mở lại. Việc ngắt được nhớ qua lần khởi động lại. Tài khoản bị khoá hiện "Bị khoá, đã tạm ngắt thẻ".

### Cải thiện
- **Thẻ Antigravity nói rõ rủi ro bị khoá.** Nút (i) của thẻ và của danh sách tài khoản giải thích Google không hỗ trợ xoay vòng tài khoản trên gói cá nhân, mức phạt và cách kháng nghị. Bảng thêm tài khoản Google có thêm một dòng cảnh báo: đừng thêm tài khoản chính.
- **Javis trả lời đúng khi được hỏi về Antigravity.** Hỏi về chạy nền hay nhiều tài khoản Google, Javis nói rõ rủi ro và khuyên dùng tài khoản phụ cộng API key cho chatbot khách.
- **Cảnh báo nhiều tài khoản của ChatGPT và Grok hết nhắc claude.ai.** Dòng cảnh báo giờ bảo kháng nghị với chính nhà cung cấp gói.

### Bảo mật
- **Thư mục đăng nhập của tài khoản gói phụ chỉ chủ máy mở được.** Trên Linux và macOS, thư mục giữ token của các tài khoản ChatGPT, Grok, Claude và Google phụ được đặt quyền 700, kể cả thư mục tạo từ trước.
- **Khách không làm ngắt được thẻ của bạn.** Javis chỉ tin câu báo khoá khi nó nằm trong lỗi của chính engine, không bao giờ trong câu trả lời, nên khách dụ chatbot nhắc lại câu đó cũng không ngắt được gì. AI bên ngoài nối qua Javis Gate cũng không mở lại được thẻ đang ngắt.
- **Token của tài khoản gói phụ không lọt vào git.** Trên bản cài Linux, thư mục đăng nhập của các tài khoản ChatGPT, Grok, Claude và Google phụ nằm trong thư mục mã nguồn; nay git bỏ qua nó, nên một lệnh commit nhầm không mang token theo.

## en
### Added
- **A breaker for locked plan accounts.** When the provider says it locked an account (Google, for example: "disabled in this account for violation of Terms of Service"), Javis pauses that whole card and does not carry on with its next account. Chat, chatbots, workflows, teams and background work move to the next card of the Usage order, and the bell tells you once with what to do. Before, Javis read it as an ordinary error: it ran the same job again at once on the next Google account, then tried the locked one again 6 hours later.
- **You decide when the card reopens.** Turn off or remove the locked account in the card's account list and the card runs again on the other accounts; choosing the card as the main model also reopens it. The pause is kept over a restart. The locked account reads "Locked, card paused".

### Improved
- **The Antigravity card states the lock risk.** The (i) of the card and of its account list explain that Google does not support account rotation on consumer plans, the penalty and how to appeal. The add-a-Google-account sheet gains a warning line: do not add your main account.
- **Javis answers accurately about Antigravity.** Asked about background work or several Google accounts, Javis states the risk and advises spare accounts plus an API key for customer chatbots.
- **The ChatGPT and Grok several-account warning no longer points to claude.ai.** It now says to appeal to the plan's own provider.

### Security
- **Extra plan account sign-in folders open for their owner only.** On Linux and macOS, the folders holding the tokens of extra ChatGPT, Grok, Claude and Google accounts get mode 700, folders made earlier included.
- **A customer cannot pause your card.** Javis trusts the lock sentence only in an engine's own error, never in an answer, so a customer who gets a chatbot to repeat it pauses nothing. An outside AI connected through Javis Gate cannot reopen a paused card either.
- **Extra plan account tokens stay out of git.** On a Linux install, the sign-in folders of extra ChatGPT, Grok, Claude and Google accounts sit inside the code folder; git now ignores them, so a stray commit cannot carry the tokens along.
