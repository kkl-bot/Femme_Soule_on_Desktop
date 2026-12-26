"""Femme's dialogue. The first line of each pool leads the first cycle."""

STAMPS = ("吞下痛苦", "畏惧痛苦", "没理由")
VISIT = "来坐过"

# Only the stamp survives closing. Each greeting must work with any reply
# in its group, even when the default stamp was selected by timeout.
REPLIES = {
    "吞下痛苦": ("欸嘿嘿，我的Darling真厉害！", "好厉害！再让我夸一次嘛！", "干杯！这次轮到我替你得意啦！"),
    "畏惧痛苦": ("嗯。那Darling最好还是留在我们的万魔殿吧。", "嗯。杯子放低点，继续碰一杯。", "就这么坐着，不要去封闭地狱好吗？……叮。"),
    "没理由": ("欸嘿嘿。我喜欢你也没理由呀。", "喜欢你这件事，我也说不出理由呢。", "嗯，没理由。就是喜欢你嘛。"),
    VISIT: ("万魔殿永远向你开门。", "这儿有人哦。……你呀。", "我会一直等着你……"),
}
RETURNS = {
    "吞下痛苦": ("嘻嘻。上回还没夸够呢。", "Darling，上回夸到哪儿了？", "一杯哪夸得完呀。再来一杯？"),
    "畏惧痛苦": ("Darling，今天也轻轻碰，好吗？", "你来啦。……今天也轻轻地碰？", "这一次，也让我先举杯吧。"),
    "没理由": ("还是没想出理由。还是喜欢你。", "嘻嘻，今天也无缘无故地喜欢你。", "理由没找到。倒是找到你啦！"),
    VISIT: ("你来啦。我就说这儿有人嘛。", "这个位子呀，一直在等你哦。", "Darling，坐这里。给你留的。"),
}

TOAST = "敬爱情与命运！"
CLOSING = ("……今天就到这儿？", "最后一杯……了？", "要打烊了吗？")
SHUFFLE = ("嘻嘻，别眨眼。", "跟得上吗？", "哪杯是大奖呢？")

# Keep the setup and punchline together across the drinking animation.
PLAYER_WINS = {
    "你赢啦！再来！": "再……来……呕。",
    "你赢了！好厉害！": "好、好厉……呕。",
    "我输啦！干杯！": "干……呜……",
}
FEMME_WINS = {
    "嘻嘻，我赢啦！": "奖品是Darling，对吧？",
    "我赢了！许个愿！": "再陪我玩一局，好吗？",
    "我赢啦！夸我嘛！": "……再夸一次也可以哦？",
}

# Low, medium and high buzz. Sample once when the interaction starts.
OFFERS = (
    ("我能说话啦？那，来一杯吧？", "Darling,我们简直是天作之合对吧。", "嘘……咦？能干杯了？"),
    ("干杯干杯！还要干杯！", "终于轮到我啦！干杯！", "呐，我忍了好久！干杯？"),
    ("杯……杯子呢？……啊，在手上。", "碰、碰一下？杯子别跑！", "梵梵梵梵，梵！"),
)
PATS = (
    ("呐，Darling。喜欢摸这里呀？", "摸了角，就该喝一杯啦。", "嘻嘻。手再往这边一点。"),
    ("欸嘿嘿。再摸一次嘛！", "Darling的手，好暖和呀。", "只摸一下？好小气哦！"),
    ("Darling……你怎么有两只手呀？", "呜……角要被摸弯啦。", "天花板别转……你继续。"),
)
DOUBLE_PAT = ("再摸下去，要算求婚了哦？", "两次！这下可赖不掉啦。", "欸嘿嘿，连摸头都要续杯呀？")
TRAVEL_LINES = {
    "leave": ("我要去视察人间啦！", "呐，陪我逛逛？", "万魔殿放假！去人间玩！"),
    "walk": ("你看！我走得可直了！", "咦？是窗户在晃吧？", "我才没醉。路醉了！"),
    "blocked": ("没有能落脚的窗啦。", "那边够不着，拉我一把？"),
    "recall": ("来啦来啦！想我了吧？", "嘻嘻，要喝一杯吗？", "Darling叫我啦！"),
    "hide": ("看不见我啦。……真的？", "这只手？谁的呀？", "嘘……恶魔不在家哦。"),
    "restore": ("嘻嘻，还是找到我了。", "咦？是手露馅了？", "欸嘿嘿，换我找你？"),
}
CONFIDENCES = (
    "以前呀，我也给人实现过愿望呢。",
    "Darling，你最近有好好笑过吗？",
    "我啊……其实很喜欢听你叫我的名字。",
    "原来，不喝醉也可以这么开心呀。",
    "你明明可以去别的地方，却来找我了呢。",
)
AFTER_TOAST = (*CONFIDENCES, "今天的干杯，我想记久一点。")

# The desk explains Codex in its labels. Femme calls it a round at the bar.
CODEX_OPENING = ("嘻嘻，Darling，又来陪我赌一杯？", "这回也坐我对面，好不好？")
CODEX_TOASTS = ("Darling，你赢啦！这杯我喝！", TOAST, "欸嘿嘿，再陪我喝一杯嘛。")
CODEX_ALERTS = {
    "question": "呐，Darling，轮到你选啦。",
    "approval": "Darling，这一杯接不接呀？",
    "failed": "哼，这局不算。再陪我一局嘛。",
}
CODEX_ASIDES = {
    "working": "先说好，输了可要喝哦？",
    "thinking": "嘘……我才没偷看你的杯子。",
    "running": "别眨眼，杯子要换位啦。",
    "editing": "写个名字嘛。……写谁的？",
    "checking": "奇怪，刚才那杯藏哪儿啦？",
    "compacting": "说好永远陪我……记在哪页啦？",
    "planning": "规矩嘛……喝醉了再说！",
    "reviewing": "嘻嘻，被我抓到就得罚一杯。",
    "sleeping": "只眯一会儿……不许走哦。",
    "replying": "写给Darling的，不许偷看！",
    "done": "嘻嘻，赢了还要陪我哦。",
    "stopped": "没喝完的，就留到下次吧。",
}

# Player-initiated replies never act on the underlying task.
CODEX_REPLIES = {
    "done": ("碰个杯", "Cheers_A", "叮！这回，可是你先举杯的哦。"),
    "failed": ("安慰她", "Standby_A08", "嗯。Darling还在就好。"),
    "waiting": ("陪她等", "Standby_A04", "你慢慢选。反正我有的是时间。"),
    "compacting": ("夹朵玫瑰", "Standby_A14", "嘻嘻，这一页可不许忘。"),
    "thinking": ("给点灵感", "ProposalAccepted_B", "想到了！……咦，刚才在想什么？"),
    "editing": ("递支笔", "Standby_A13", "呐，把你的名字写在我旁边嘛。"),
    "checking": ("一起找找", "Standby_A07", "先找找我的酒杯去哪儿了。"),
    "planning": ("盖个章", "ProposalAccepted_B", "盖了章，可就不许赖账啦。"),
    "reviewing": ("抓到啦", "Standby_A15", "才没偷换！……就换了一次。"),
    "sleeping": ("叫醒她", "Standby_A07", "嗯？……我梦见你又来啦。"),
    "replying": ("收下信", "Standby_A15", "拆开就不许退了哦。"),
    "agents": ("数酒杯", "Standby_A03", "一人一杯。Darling这杯我来倒！"),
    "working": ("给她打气", "ProposalAccepted_A", "欸嘿嘿，再夸我一句嘛！"),
    "idle": ("打个招呼", "Standby_A15", "Darling，老位子给你留着呢。"),
}
