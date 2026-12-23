"""チラシのQRから開く、見る人のための案内ページ。"""
from html import escape

import streamlit as st

import db
from checks import COLORS, FACTS, NOTICE_COLORS

# 読み上げボタン。ブラウザに入っている音声合成を使う
speak_button = st.components.v2.component(
    "speak_button",
    html='<button type="button" lang="ja">読み上げる</button>',
    css="""button{width:100%;min-height:48px;font-size:1.05rem;font-weight:700;border-radius:8px;
      border:2px solid #0b57d0;background:#0b57d0;color:#fff;cursor:pointer}
      button:focus-visible{outline:4px solid #f5a300;outline-offset:2px}""",
    js="""export default function({parentElement, data, setTriggerValue}) {
      const button = parentElement.querySelector('button');
      const synth = window.speechSynthesis;
      if (!synth) { button.textContent = '読み上げ非対応のブラウザです'; button.disabled = true; return; }
      const label = () => { button.textContent = synth.speaking ? '読み上げを止める' : '読み上げる'; };
      label();
      button.onclick = () => {
        if (synth.speaking) { synth.cancel(); button.textContent = '読み上げる'; return; }
        const u = new SpeechSynthesisUtterance(data.text);
        u.lang = 'ja-JP';
        u.onend = u.onerror = () => { button.textContent = '読み上げる'; };
        window.flyerLabUtterance = u;
        synth.speak(u);
        button.textContent = '読み上げを止める';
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


def _lines(text):
    return escape(text).replace("\n", "<br>")


@st.fragment(run_every=15)
def _notices(flyer_id):
    """当日のお知らせ。開いたままでも15秒ごとに新しくなる。"""
    items = "".join(
        f'<div class="n"><b>お知らせ {n["created_at"][5:].replace("-", "/")}</b>{_lines(n["body"])}</div>'
        for n in db.list_notices(flyer_id)
    )
    st.html(f'<div class="g" lang="ja" role="status">{items}</div>')


def show(flyer_id):
    flyer = db.get_flyer(flyer_id)
    if not flyer or not flyer["is_public"]:
        st.error("この案内ページは見つからないか、公開を終了しています。")
        return
    _log_once(flyer_id, "view")
    fields = flyer["fields"]

    if st.query_params.get("preview") == "1":
        st.caption("プレビュー表示中(利用数には数えません)")

    col1, col2, col3 = st.columns(3)
    big = col1.toggle("文字を大きく")
    invert = col2.toggle("白黒反転")
    easy = col3.toggle("やさしい日本語", disabled=not flyer["easy_content"])
    for on, kind in ((big, "big"), (invert, "invert"), (easy, "easy")):
        if on:
            _log_once(flyer_id, kind)
    _style(big, invert)

    content = flyer["easy_content"] if easy else fields["content"]
    facts = [(label, fields[key]) for key, label in FACTS.items() if fields.get(key)]

    spoken = [f"お知らせ。{n['body']}" for n in db.list_notices(flyer_id)]
    spoken += [fields["event_name"]] + [f"{label}。{value}" for label, value in facts] + [content]
    result = speak_button(
        data={"text": "。\n".join(s for s in spoken if s)},
        key="speak", on_spoken_change=lambda: None,
    )
    if result.spoken:
        _log_once(flyer_id, "speak")

    _notices(flyer_id)
    rows = "".join(f"<dt>{label}</dt><dd>{_lines(value)}</dd>" for label, value in facts)
    st.html(f"""<div class="g" lang="ja"><h1>{escape(fields["event_name"] or "ご案内")}</h1>
      {f"<dl>{rows}</dl>" if rows else ""}
      {f"<h2>内容</h2><div>{_lines(content)}</div>" if content else ""}</div>""")
    st.caption(f"最終更新 {flyer['updated_at']}　当日のお知らせは、このページの上に表示されます。")
