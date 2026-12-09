---
bump: patch
title: Antigravity cards warn about account lock risk
---
## vi
### Cải thiện
- **Thẻ Antigravity nói rõ rủi ro bị khoá.** Nút (i) của thẻ và của danh sách tài khoản giải thích Google không hỗ trợ xoay vòng tài khoản trên gói cá nhân, mức phạt và cách kháng nghị. Bảng thêm tài khoản Google có thêm một dòng cảnh báo: đừng thêm tài khoản chính.
- **Javis trả lời đúng khi được hỏi về Antigravity.** Hỏi về chạy nền hay nhiều tài khoản Google, Javis nói rõ rủi ro và khuyên dùng tài khoản phụ cộng API key cho chatbot khách.
- **Cảnh báo nhiều tài khoản của ChatGPT và Grok hết nhắc claude.ai.** Dòng cảnh báo giờ bảo kháng nghị với chính nhà cung cấp gói.

### Bảo mật
- **Token của tài khoản gói phụ không lọt vào git.** Trên bản cài Linux, thư mục đăng nhập của các tài khoản ChatGPT, Grok, Claude và Google phụ nằm trong thư mục mã nguồn; nay git bỏ qua nó, nên một lệnh commit nhầm không mang token theo.

## en
### Improved
- **The Antigravity card states the lock risk.** The (i) of the card and of its account list explain that Google does not support account rotation on consumer plans, the penalty and how to appeal. The add-a-Google-account sheet gains a warning line: do not add your main account.
- **Javis answers accurately about Antigravity.** Asked about background work or several Google accounts, Javis states the risk and advises spare accounts plus an API key for customer chatbots.
- **The ChatGPT and Grok several-account warning no longer points to claude.ai.** It now says to appeal to the plan's own provider.

### Security
- **Extra plan account tokens stay out of git.** On a Linux install, the sign-in folders of extra ChatGPT, Grok, Claude and Google accounts sit inside the code folder; git now ignores them, so a stray commit cannot carry the tokens along.
