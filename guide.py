"""チラシのQRから開く、見る人のための案内ページ。"""
from html import escape

import streamlit as st

import db
from checks import COLORS, FACTS, LANGUAGES, NOTICE_COLORS

# 案内ページの言葉
WORDS = {
    "ja": {**FACTS, "big": "文字を大きく", "invert": "白黒反転", "speak": "読み上げる", "stop": "読み上げを止める",
           "no_voice": "読み上げ非対応のブラウザです", "notice": "お知らせ", "content": "内容", "updated": "最終更新",
           "notice_hint": "当日のお知らせは、このページの上に表示されます。", "ai": ""},
    "en": {"date_time": "Date and time", "place": "Place", "belongings": "What to bring",
           "deadline": "Apply by", "how_to_apply": "How to apply", "contact": "Contact",
           "big": "Larger text", "invert": "High contrast", "speak": "Read aloud", "stop": "Stop reading",
           "no_voice": "Read aloud is not supported in this browser", "notice": "Notice", "content": "About",
           "updated": "Last updated", "notice_hint": "Notices on the day appear at the top of this page.",
           "ai": "This page was translated by AI. If something is unclear, please check the Japanese version."},
    "zh": {"date_time": "日期和时间", "place": "地点", "belongings": "携带物品",
           "deadline": "报名截止", "how_to_apply": "报名方法", "contact": "联系方式",
           "big": "放大文字", "invert": "黑白反转", "speak": "朗读", "stop": "停止朗读",
           "no_voice": "此浏览器不支持朗读", "notice": "通知", "content": "内容",
           "updated": "最后更新", "notice_hint": "当天的通知会显示在本页上方。",
           "ai": "本页由AI翻译。如有不清楚的地方,请查看日语版。"},
}
HTML_LANG = {"ja": "ja", "en": "en", "zh": "zh-Hans"}
VOICE_LANG = {"ja": "ja-JP", "en": "en-US", "zh": "zh-CN"}

# ページの言語をブラウザに伝える。誤った自動翻訳を防ぎ、読み上げソフトも正しい言語で読めるようにする
page_language = st.components.v2.component(
    "page_language",
    js="export default function({data}) { document.documentElement.lang = data.lang; }",
)

# 読み上げボタン。ブラウザに入っている音声合成を使う
speak_button = st.components.v2.component(
    "speak_button",
    html='<button type="button"></button>',
    css="""button{width:100%;min-height:48px;font-size:1.05rem;font-weight:700;border-radius:8px;
      border:2px solid #0b57d0;background:#0b57d0;color:#fff;cursor:pointer}
      button:focus-visible{outline:4px solid #f5a300;outline-offset:2px}""",
    js="""export default function({parentElement, data, setTriggerValue}) {
      const button = parentElement.querySelector('button');
      const synth = window.speechSynthesis;
      button.lang = data.lang;
      if (!synth) { button.textContent = data.no_voice; button.disabled = true; return; }
      if (window.flyerLabLang && window.flyerLabLang !== data.lang) synth.cancel();
      window.flyerLabLang = data.lang;
      button.textContent = synth.speaking ? data.stop : data.speak;
      button.onclick = () => {
        if (synth.speaking) { synth.cancel(); button.textContent = data.speak; return; }
        const u = new SpeechSynthesisUtterance(data.text);
        u.lang = data.lang;
        u.onend = u.onerror = () => { button.textContent = data.speak; };
        window.flyerLabUtterance = u;
        synth.speak(u);
        button.textContent = data.stop;
        setTriggerValue('spoken', true);
      };
    }""",
)


def _log(flyer_id, kind):
    if st.query_params.get("preview") != "1":
        db.add_event(flyer_id, kind)


def _log_once(flyer_id, kind):
    """同じ人が同じ機能を何度押しても、1回の訪問で1回と数える。"""
    key = f"logged_{flyer_id}_{kind}"
    if key not in st.session_state:
        st.session_state[key] = True
        _log(flyer_id, kind)


def _style(big, invert):
    text, back = COLORS["白黒反転" if invert else "通常"]
    n_text, n_back = COLORS["白黒反転"] if invert else NOTICE_COLORS
    size = "1.7rem" if big else "1.15rem"
    st.html(f"""<style>
      .stApp{{background:{back}}}
      .stApp label p, .stApp [data-testid="stCaptionContainer"] p{{color:{text};font-size:1rem}}
      .stApp [data-testid="stCaptionContainer"]{{opacity:1;color:{text}}}
      .g{{color:{text};font-size:{size};line-height:1.8;overflow-wrap:anywhere}}
      .g h1{{color:{text};font-size:1.5em;line-height:1.4;padding:0;margin:0 0 .6em}}
      .g h2{{color:{text};font-size:1.1em;padding:0;margin:1.2em 0 .3em}}
      .g dl{{border:2px solid {text};border-radius:10px;padding:.6em .9em;margin:0}}
      .g dt{{font-weight:700;font-size:.85em;margin-top:.3em}}
      .g dd{{margin:0 0 .5em}}
      .g .n{{background:{n_back};color:{n_text};border:3px solid {n_text};border-radius:10px;
             padding:.6em .9em;margin-bottom:.6em}}
      .g .n b{{display:block;font-size:.85em}}
    </style>""")


def _choose_language(translated):
    """翻訳があれば言語を選べる。最初は、見る人のスマホの言語に合わせる。"""
    if not translated:
        return "ja"
    if "language" not in st.session_state:
        phone = (st.context.locale or "ja").lower()
        st.session_state["language"] = "ja" if phone.startswith("ja") else "zh" if phone.startswith("zh") else "en"
    return st.radio("言語 / Language / 语言", list(LANGUAGES), format_func=LANGUAGES.get,
                    horizontal=True, key="language")


def _notice_list(flyer_id, lang):
    """(時刻, 文, 文の言語) のリスト。訳がないお知らせは日本語のまま出す。"""
    result = []
    for n in db.list_notices(flyer_id):
        texts = None if lang == "ja" else db.get_translation(f"notice:{n['id']}", {"body": n["body"]})
        result.append((n["created_at"], texts[lang]["body"] if texts else n["body"], lang if texts else "ja"))
    return result


def _lines(text):
    return escape(text).replace("\n", "<br>")


@st.fragment(run_every=15)
def _notices(flyer_id, lang):
    """当日のお知らせ。開いたままでも15秒ごとに新しくなる。"""
    items = "".join(
        f'<div class="n"><b>{WORDS[lang]["notice"]} {time[5:].replace("-", "/")}</b>'
        f'<span lang="{HTML_LANG[text_lang]}">{_lines(text)}</span></div>'
        for time, text, text_lang in _notice_list(flyer_id, lang)
    )
    st.html(f'<div class="g" lang="{HTML_LANG[lang]}" role="status">{items}</div>')


def show(flyer_id):
    flyer = db.get_flyer(flyer_id)
    if not flyer or not flyer["is_public"]:
        page_language(data={"lang": "ja"}, key="page_language", height=1)
        st.error("この案内ページは見つからないか、公開を終了しています。")
        return
    _log_once(flyer_id, "view")
    translated = db.get_translation(flyer_id, flyer["fields"])

    if st.query_params.get("preview") == "1":
        st.caption("プレビュー表示中(利用数には数えません)")

    lang = _choose_language(translated)
    page_language(data={"lang": HTML_LANG[lang]}, key="page_language", height=1)
    words = WORDS[lang]
    fields = flyer["fields"] if lang == "ja" else translated[lang]

    col1, col2, col3 = st.columns(3)
    big = col1.toggle(words["big"], key="big")
    invert = col2.toggle(words["invert"], key="invert")
    easy = lang == "ja" and col3.toggle("やさしい日本語", disabled=not flyer["easy_content"], key="easy")
    for on, kind in ((big, "big"), (invert, "invert"), (easy, "easy"), (lang != "ja", lang)):
        if on:
            _log_once(flyer_id, kind)
    _style(big, invert)

    content = flyer["easy_content"] if easy else fields["content"]
    facts = [(words[key], fields[key]) for key in FACTS if fields.get(key)]

    stop = ". " if lang == "en" else "。"
    spoken = [f"{words['notice']}{stop}{text}" for _, text, text_lang in _notice_list(flyer_id, lang) if text_lang == lang]
    spoken += [fields["event_name"]] + [f"{label}{stop}{value}" for label, value in facts] + [content]
    result = speak_button(
        data={"text": f"{stop}\n".join(s for s in spoken if s), "lang": VOICE_LANG[lang],
              "speak": words["speak"], "stop": words["stop"], "no_voice": words["no_voice"]},
        key="speak", on_spoken_change=lambda: None,
    )
    if result.spoken:
        _log_once(flyer_id, "speak")

    _notices(flyer_id, lang)
    rows = "".join(f"<dt>{label}</dt><dd>{_lines(value)}</dd>" for label, value in facts)
    st.html(f"""<div class="g" lang="{HTML_LANG[lang]}"><h1>{escape(fields["event_name"] or flyer["fields"]["event_name"])}</h1>
      {f"<dl>{rows}</dl>" if rows else ""}
      {f"<h2>{words["content"]}</h2><div>{_lines(content)}</div>" if content else ""}</div>""")
    st.caption(f"{words['updated']} {flyer['updated_at']}　{words['notice_hint']}")
    if words["ai"]:
        st.caption(words["ai"])
