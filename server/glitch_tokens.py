"""Remove junk "glitch tokens" (Chinese gambling and porn spam) from a model's answer before anyone reads it.

The tokenizer of OpenAI's GPT-4o family and later (o200k_base) learned whole tokens from Chinese spam pages: the names
of lottery and gambling apps, porn sites and spam-blog footers. Token 150771, for example, is the single token
"彩神争霸电脑版" (the PC edition of a gambling app). These tokens barely occur in training, so the model knows almost
nothing about them, and now and then it emits one at random, mostly at the end of a very short answer. On 2026-11-30 a
Zalo group bot answered a member with "Dạ chị 彩神争霸电脑版": customers read the name of a gambling app in a shop's
group. Any engine can print such a string, but the o200k models are where it was seen.

What is removed: every o200k token that contains one of `ROOTS`, plus each root on its own (in case the model spells it
with several smaller tokens). A root is a phrase that only spam uses: a gambling app or game, a betting-agent phrase,
a porn site or porn term, a spam-blog footer. Ordinary Chinese stays, including words that merely sit near spam
(彩票 lottery, 中文字幕 subtitles, 在线观看 watch online, 国产精品 domestic goods), because a customer may really write
them.

`TOKENS` was generated on 2026-11-30 from the o200k_base vocabulary: every token whose text contains a root. To
regenerate after changing `ROOTS`, decode the vocabulary (tiktoken, or the ranks file of the js-tiktoken package read as
data) and keep the tokens that contain a root. `tests/python/test_glitch_tokens.py` checks that every token holds a
root.

Where it runs: `channel_context.strip_control_blocks`, the step every answer passes before it goes to a channel
(Telegram, Zalo, Messenger, inbox, reminders, Kanban results) or into the stored conversation, and
`main._bot_doc_stream`, so a dedicated bot's own history never keeps the junk and an answer made of nothing else is a
failed turn rather than an empty message.
"""
import re

ROOTS = tuple("""
彩神争霸 神彩争霸 彩争霸 天天中彩票 天天彩票 天天爱彩票 天天乐彩票 天天乐购彩票 天天买彩票 天天好彩票
天天种彩票 天天购彩票 天天赢彩票 天天送彩票 天天送钱 天天中奖彩票 天天大奖彩票站 全民彩票 人人中彩票
福利彩票天天 大发快三 大发时时彩 大发分分彩 大发彩票 大发娱乐 大发棋牌 大发扑克 大发游戏 大发极速 大发官网
快三大发 高频彩 北京赛车 北京pk赛车 幸运飞艇 极速赛车 分分彩 一分彩 二分彩 三分彩 五分彩 时时彩 六合彩
六和彩 香港六 彩娱乐 娱乐总代 娱乐开户 娱乐开号 娱乐招商 娱乐直属 娱乐注册 娱乐登录 娱乐登陆 娱乐代理
代理娱乐 娱乐主管 平台开户 平台开号 平台总代 平台招商 平台直属 平台主管 彩票平台 彩票总代 彩票开户 彩票开号
彩票招商 彩票直属 彩票主管 彩票代理 彩票注册 开号网址 开号地址 开号链接 助赢软件 刷流水 申博 开元棋牌
棋牌官网 心水论坛 曾道人 一肖中特 肖中特 码中特 平特一肖 打一肖 定位胆 送彩金 跑狗图 玄机图 百家乐 红黑大战
现金网 直营网 购彩官网 购彩平台 不中返 不中反 盈彩票 赢彩票 经彩票 爱彩票 乐彩票 网彩票 空彩票 种彩票
一本道 一本到 东京热 久久热 久久爱 久久精品 久久免费 久久综合 久久国产 热久久 大香蕉 大香线蕉 无码 毛片
特黄 做爰 三级片 经典三级 一级片 人人碰 人人摸 人人操 人人澡 人人爽 天天啪 夜夜啪 日日啪 色综合 综合色
色视频 色情网 黄色录像 黄网站 亚洲人成 免费人成 国产自拍 自拍偷拍 偷拍自拍 偷拍视频 自产拍 午夜福利 福利视频
成人电影 成人视频 伦理片 伦理电影 乱子伦 变态另类 丁香五月 五月丁香 五月婷婷 婷婷五月 奇米影视 米奇影视
影音先锋 先锋影音 男人天堂 男人的天堂 俺也去 俺去也 俺去啦 手机看片 在线看片 人體藝術 多野结衣 夫妻性生活
不卡免费 不卡无码 在线不卡 第四色 老熟妇 超碰在线 中文字幕无码 中文字幕在线 在线观看中文字幕 给主人留下
留下些什么吧 植物百科通 蜘蛛词 娱乐平台注册
""".split())

TOKENS = tuple("""
_日本毛片免费视频观看 微信公众号天天中彩票 ,最新高清无码专区 _日本一级特黄大片 久久免费热在线精品
天天中彩票大神推荐 微信上的天天中彩票 微信里的天天中彩票 无码不卡高清免费v 给主人留下些什么吧 av不卡免费播放
qq的天天中彩票 中国福利彩票天天 全民彩票天天送钱 公众号天天中彩票 在线观看中文字幕 大发快三大小单双
大发快三开奖结果 天天中彩票APP 天天中彩票app 天天中彩票nba 天天中彩票一等奖 天天中彩票不中返
天天中彩票不能买 天天中彩票中大奖 天天中彩票中奖了 天天中彩票为什么 天天中彩票公众号 天天中彩票双色球
天天中彩票怎么买 天天中彩票是不是 天天彩票与你同行 天天爱彩票app 彩神争霸大发快三 彩神争霸官方下载
微信的天天中彩票 手机上天天中彩票 手机版天天中彩票 无码一区二区三区 无码不卡高清免费 最新高清无码专区
毛片免费视频观看 毛片高清免费视频 _北京赛车pk qq天天中彩票 一本道高清无码 久久综合久久爱 全民彩票天天送
大发快三怎么看 大发快三是不是 大发快三是什么 大发快三是国家 大发快三走势图 大发时时彩开奖 大发时时彩怎么
大发时时彩计划 天天中彩票qq 天天中彩票不能 天天中彩票中了 天天中彩票中奖 天天中彩票人工 天天中彩票任选
天天中彩票充值 天天中彩票公司 天天中彩票出票 天天中彩票可以 天天中彩票在哪 天天中彩票大奖 天天中彩票如何
天天中彩票官方 天天中彩票官网 天天中彩票实名 天天中彩票开奖 天天中彩票彩金 天天中彩票微信 天天中彩票怎么
天天中彩票怎样 天天中彩票投注 天天中彩票提款 天天中彩票提现 天天中彩票无法 天天中彩票有人 天天中彩票派奖
天天中彩票篮球 天天中彩票网站 天天中彩票网络 天天中彩票腾讯 天天中彩票足彩 天天中彩票足球 天天中彩票软件
天天中彩票这个 天天中彩票追号 天天大奖彩票站 天天彩票app 天天彩票中大奖 天天爱彩票中奖 天天爱彩票怎么
天天爱彩票提现 天天爱彩票网站 夫妻性生活影片 彩神争霸app 彩神争霸大发快 彩神争霸怎么样 彩神争霸是不是
彩神争霸电脑版 彩神争霸邀请码 微信天天中彩票 手机天天中彩票 海南天天中彩票 福利彩票天天彩 腾讯天天中彩票
高清毛片在线看 高频彩大发快三 +天天中彩票 _植物百科通 一级a做爰片 一级特黄大片 下载彩神争霸 不卡免费播放
中文字幕在线 中文字幕无码 久久国产视频 久久精品国产 久久综合久久 买天天中彩票 亚洲男人天堂 免费人成视频
全民彩票天天 北京pk赛车 北京赛车pk 北京赛车冠军 北京赛车女郎 北京赛车如何 北京赛车开奖 北京赛车微信
北京赛车怎么 北京赛车投注 北京赛车计划 和天天中彩票 在天天中彩票 大发彩票官网 大发彩票快三 大发快三和值
大发快三如何 大发快三官网 大发快三开奖 大发快三彩票 大发快三怎么 大发快三计划 大发快三豹子 大发时时彩是
大发游戏官网 天天中奖彩票 天天中彩票上 天天中彩票不 天天中彩票中 天天中彩票买 天天中彩票会 天天中彩票和
天天中彩票在 天天中彩票是 天天中彩票有 天天中彩票未 天天中彩票的 天天中彩票粤 天天中彩票网 天天中彩票能
天天中彩票被 天天中彩票谁 天天乐购彩票 天天彩票中奖 天天彩票怎么 天天彩票提现 天天彩票软件 天天爱彩票是
天天送钱彩票 娱乐平台主管 娱乐平台开户 娱乐平台招商 娱乐平台注册 娱乐彩票注册 彩神争霸下载 彩神争霸代理
彩神争霸充值 彩神争霸可以 彩神争霸大发 彩神争霸如何 彩神争霸安卓 彩神争霸官方 彩神争霸官网 彩神争霸平台
彩神争霸快三 彩神争霸怎么 彩神争霸提现 彩神争霸破解 彩神争霸网站 彩神争霸苹果 彩神争霸输钱 彩票大发快三
彩票娱乐注册 彩票平台开户 彩票平台招商 彩票平台注册 彩网大发快三 微信天天彩票 手机天天彩票 无码中文字幕
最新高清无码 毛片免费观看 留下些什么吧 的天天中彩票 福利彩票天天 重庆时时彩彩 重庆时时彩杀 重庆时时彩的
黄色录像影片 久久综合网 人人中彩票 人人摸人人 人人爽人人 分分彩计划 北京赛车前 北京赛车女 北京赛车开 北京赛车有
北京赛车的 北京赛车群 北京赛车能 在线大香蕉 大发分分彩 大发彩票网 大发快三是 大发快三有 大发快三的 大发时时彩
大香蕉伊人 天天中彩票 天天乐彩票 天天买彩票 天天好彩票 天天彩票是 天天彩票网 天天爱彩票 天天种彩票 天天购彩票
天天赢彩票 天天送彩票 夫妻性生活 娱乐总代理 平台总代理 彩大发快三 彩娱乐平台 彩娱乐彩票 彩彩票平台 彩神争霸快
彩神争霸是 彩神争霸有 彩神争霸的 彩神争霸能 彩神争霸高 彩票总代理 新天天彩票 日本一本道 时时彩官网 时时彩平台
时时彩开奖 时时彩计划 植物百科通 波多野结衣 热久久精品 玩北京赛车 玩大发快三 玩彩神争霸 申博太阳城 男人的天堂
的天天彩票 腾讯分分彩 菲律宾申博 重庆时时彩 香港六合彩 ＿奇米影视 ＿影音先锋 ￣奇米影视 ￣影音先锋 ,一本道
,久久热 ,大香蕉 A级毛片 _一本道 _久久爱 _人人碰 _天天啪 一级毛片 一级特黄 一肖中特 丁香五月 不卡无码
中文无码 久久免费 久久国产 久久精品 久久综合 五月丁香 五月婷婷 亚洲人成 人體藝術 代理娱乐 伦理电影 偷拍自拍
偷拍视频 先锋影音 免费人成 免费无码 全民彩票 分时时彩 助赢软件 北京赛车 午夜福利 变态另类 国产自拍 在线不卡
在线看片 多野结衣 大发娱乐 大发官网 大发彩票 大发快三 大发扑克 大发极速 大发棋牌 大发游戏 大香线蕉 大香蕉网
天天彩票 天天送钱 天空彩票 奇米影视 娱乐主管 娱乐代理 娱乐开号 娱乐开户 娱乐彩票 娱乐总代 娱乐招商 娱乐注册
娱乐登录 娱乐登陆 娱乐直属 婷婷五月 平台主管 平台开号 平台开户 平台总代 平台招商 平台直属 平特一肖 幸运飞艇
开元棋牌 开号地址 开号网址 开号链接 彩神争霸 彩票主管 彩票代理 彩票平台 彩票开号 彩票开户 彩票总代 彩票招商
彩票注册 彩票直属 彩经彩票 影音先锋 心水论坛 快三大发 成人电影 成人视频 手机看片 无码不卡 无码专区 无码亚洲
无码视频 无码高清 时时彩后 极速赛车 棋牌官网 男人天堂 神彩争霸 福利视频 米奇影视 红黑大战 经典三级 综合色啪
老时时彩 自拍偷拍 色综合网 购彩官网 购彩平台 超碰在线 高清无码 高清毛片 鲁夜夜啪 黄色录像 ＿一本道 ＿久久爱
＿俺去也 ￣第四色 一分彩 一本到 一本道 一级片 三分彩 三级片 不中反 不中返 东京热 久久热 久久爱 乐彩票
乱子伦 二分彩 五分彩 人人摸 人人操 人人澡 人人爽 人人碰 伦理片 俺也去 俺去也 俺去啦 做爰片 六合彩 六和彩
分分彩 刷流水 夜夜啪 大香蕉 天天啪 定位胆 彩争霸 彩娱乐 打一肖 日日啪 时时彩 曾道人 爱彩票 玄机图 现金网
百家乐 盈彩票 直营网 码中特 种彩票 空彩票 第四色 级毛片 经彩票 综合色 网彩票 老熟妇 肖中特 自产拍 色情网
色综合 色视频 蜘蛛词 赢彩票 跑狗图 送彩金 香港六 黄网站
""".split())

# Longest first, so a whole token wins over the root inside it ("彩神争霸电脑版" goes, not just "彩神争霸").
_ALTS = "|".join(re.escape(t) for t in sorted(set(ROOTS) | set(TOKENS), key=lambda t: (-len(t), t)))
# Runs of junk (several tokens, maybe spaced) with the spaces around them, so the sentence closes up cleanly.
_JUNK_RE = re.compile(rf"(?P<pre>[ \t]*)(?:{_ALTS})(?:[ \t]*(?:{_ALTS}))*(?P<post>[ \t]*)", re.IGNORECASE)
# After these, a removed run leaves no space behind ("Dạ chị 彩神争霸." becomes "Dạ chị.").
_CLOSE = ".,!?;:)]}…。，！？；：）」』"


def _replace(m: re.Match) -> str:
    text, start, end = m.string, m.start(), m.end()
    before = text[start - 1] if start > 0 else "\n"
    after = text[end] if end < len(text) else "\n"
    keep_space = (m.group("pre") or m.group("post")) and before != "\n" and after != "\n" and after not in _CLOSE
    return " " if keep_space else ""


def found(text: str) -> list:
    """The junk strings in `text`, in order (for the log line that says what was removed)."""
    if not text:
        return []
    return [m.group(0).strip(" \t") for m in _JUNK_RE.finditer(text)]


def strip(text: str) -> str:
    """`text` without glitch tokens. Unchanged (the same object) when there is none, trimmed when something went."""
    if not text or not _JUNK_RE.search(text):
        return text
    return _JUNK_RE.sub(_replace, text).strip()
