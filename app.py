"""Flyer Lab:チラシを、誰でも読める案内ページに。"""
import hmac
import io

import qrcode
import streamlit as st

import ai
import db
import guide
from checks import COLORS, LABELS, NOTICE_COLORS, contrast_ratio, find_problems, unchanged_count

st.set_page_config(page_title="Flyer Lab", page_icon="📄")

EVENT_NAMES = {"view": "開いた数", "speak": "読み上げ", "big": "文字拡大",
               "invert": "白黒反転", "easy": "やさしい日本語"}


def page_url(flyer_id):
    base = st.secrets.get("APP_URL") or st.context.url or "http://localhost:8501"
    return f"{base.split('?')[0].rstrip('/')}/?id={flyer_id}"


def qr_png(url):
    buffer = io.BytesIO()
    qrcode.make(url, box_size=12, border=4).save(buffer, format="PNG")
    return buffer.getvalue()


def login():
    """管理画面はパスワードを知っている人だけが使える。"""
    password = st.secrets.get("ADMIN_PASSWORD")
    if not password:
        st.error('secrets.toml に ADMIN_PASSWORD = "好きなパスワード" を1行足して、アプリを起動し直してください。')
        st.stop()
    if st.session_state.get("logged_in"):
        return
    with st.form("login"):
        typed = st.text_input("管理用パスワード", type="password")
        if st.form_submit_button("ログイン"):
            if hmac.compare_digest(typed.encode(), str(password).encode()):
                st.session_state["logged_in"] = True
                st.rerun()
            st.error("パスワードが違います。")
    st.stop()


def edit_fields(fields, easy_content, prefix, uncertain=(), from_ai=False):
    """内容の入力欄を並べ、入力された値を返す。"""
    values = {}
    for key, label in LABELS.items():
        widget = st.text_area if key == "content" else st.text_input
        values[key] = widget(label, value=fields.get(key, ""), key=f"{prefix}_{key}").strip()
        if key in uncertain:
            st.warning(f"{label}:AIの自信が低い項目です。元のチラシを確認してください。")
        elif from_ai and not fields.get(key):
            st.caption(f"{label}:チラシに書かれていないと判断しました。")
    easy = st.text_area("やさしい日本語(内容)", value=easy_content, key=f"{prefix}_easy").strip()
    return values, easy


def show_problems(values):
    for problem in find_problems(values):
        st.warning(problem)


def tab_new():
    state = st.session_state
    if state.get("published"):
        url = page_url(state["published"])
        st.success("公開しました。")
        show_qr(url, "new")
        if st.button("次のチラシを作る"):
            del state["published"]
            st.rerun()
        return

    uploaded = st.file_uploader("チラシの画像を選んでください", type=["png", "jpg", "jpeg"])
    if uploaded:
        st.image(uploaded, caption="元のチラシ")
        if st.button("AIで読み取る", type="primary"):
            if not st.secrets.get("GEMINI_API_KEY"):
                st.error("secrets.toml に GEMINI_API_KEY がありません。")
            else:
                with st.spinner("読み取り中…"):
                    try:
                        state["draft"] = {**ai.read_flyer(uploaded.getvalue(), uploaded.type), "ai": True}
                        state["draft_no"] = state.get("draft_no", 0) + 1
                    except ai.ReadError as e:
                        st.error(str(e))
    if "draft" not in state:
        if st.button("手で入力する"):
            state["draft"] = {"fields": {}, "easy_content": "", "uncertain": [], "ai": False}
            state["draft_no"] = state.get("draft_no", 0) + 1
            st.rerun()
        return

    draft = state["draft"]
    st.subheader("内容を確認・修正")
    values, easy = edit_fields(draft["fields"], draft["easy_content"],
                               f"draft{state['draft_no']}", draft["uncertain"], draft["ai"])
    show_problems(values)
    checked = st.checkbox("元のチラシと見比べて、内容を確認しました", key=f"ok{state['draft_no']}")
    if st.button("公開してQRを作る", type="primary", disabled=not (checked and values["event_name"])):
        ai_fields = draft["fields"] if draft["ai"] else None
        ai_same = unchanged_count(ai_fields, values) if ai_fields else None
        state["published"] = db.add_flyer(values, easy, ai_fields, ai_same)
        del state["draft"]
        st.rerun()


def show_qr(url, key):
    if "localhost" in url or "127.0.0.1" in url:
        st.info("今はこのパソコンの中だけで動いています。スマホでQRを読むには、アプリをネットに公開してください。")
    png = qr_png(url)
    st.image(png, width=220)
    st.download_button("QR画像を保存", png, "flyer_qr.png", "image/png", key=f"qr_{key}")
    st.code(url, language=None)
    st.link_button("案内ページを見る", url + "&preview=1")


def tab_manage():
    flyers = db.list_flyers()
    if not flyers:
        st.info("公開したチラシがここに並びます。")
        return
    by_id = {f["id"]: f for f in flyers}
    flyer_id = st.selectbox("チラシ", by_id, format_func=lambda i: by_id[i]["fields"]["event_name"])
    flyer = by_id[flyer_id]

    st.subheader("当日のお知らせ")
    with st.form(f"notice_{flyer_id}", clear_on_submit=True):
        body = st.text_input("お知らせの内容", placeholder="開始が10分遅れます。18:10から始めます。")
        if st.form_submit_button("お知らせを出す") and body.strip():
            db.add_notice(flyer_id, body.strip())
    for n in db.list_notices(flyer_id):
        left, right = st.columns([5, 1])
        left.write(f"{n['created_at']}　{n['body']}")
        if right.button("消す", key=f"del_{n['id']}"):
            db.delete_notice(n["id"])
            st.rerun()

    st.subheader("QRコード")
    show_qr(page_url(flyer_id), flyer_id)

    st.subheader("内容を直す")
    st.caption("直しても、QRコードはそのまま使えます。")
    values, easy = edit_fields(flyer["fields"], flyer["easy_content"], f"edit_{flyer_id}")
    show_problems(values)
    is_public = st.toggle("公開する", value=flyer["is_public"], key=f"pub_{flyer_id}")
    if st.button("保存する", type="primary", disabled=not values["event_name"]):
        db.update_flyer(flyer_id, values, easy, is_public)
        st.success("保存しました。")


def tab_results():
    flyers = db.list_flyers()
    counts = db.count_events()
    if flyers:
        st.subheader("利用数")
        st.dataframe(
            [{"チラシ": f["fields"]["event_name"],
              **{name: counts.get(f["id"], {}).get(kind, 0) for kind, name in EVENT_NAMES.items()}}
             for f in flyers],
            hide_index=True,
        )
        st.caption("1回の訪問で、同じ機能は1回だけ数えます。")

        read = [f for f in flyers if f["ai_fields"]]
        if read:
            same, total = sum(f["ai_same"] for f in read), len(read) * len(LABELS)
            st.subheader("AIの読み取り")
            st.metric("人が直さずに済んだ項目", f"{same / total:.0%}", help="公開した時点の数字です。公開後の変更は含みません。")
            st.caption(f"チラシ{len(read)}枚、{total}項目のうち{same}項目")
    else:
        st.info("チラシを公開すると、ここに数字が出ます。")

    st.subheader("案内ページの色の差")
    st.dataframe(
        [{"表示": name, "色の差": f"{contrast_ratio(*pair):.1f}",
          "判定": "基準を満たす" if contrast_ratio(*pair) >= 4.5 else "読みにくい"}
         for name, pair in {**COLORS, "お知らせ": NOTICE_COLORS}.items()],
        hide_index=True,
    )
    st.caption("国際的な基準(WCAG)では、通常の文字は4.5以上が目安です。")


# ページの言語を日本語と伝える。ブラウザの誤った自動翻訳を防ぎ、読み上げソフトも日本語で読めるようにする
japanese_page = st.components.v2.component(
    "japanese_page",
    js="export default function() { document.documentElement.lang = 'ja'; }",
)
japanese_page(key="lang", height=1)

flyer_id = st.query_params.get("id")
if flyer_id:
    guide.show(flyer_id)
else:
    st.title("Flyer Lab")
    st.write("チラシを、誰でも読める案内ページに。")
    login()
    new, manage, results = st.tabs(["チラシを作る", "お知らせ・修正", "結果を見る"])
    with new:
        tab_new()
    with manage:
        tab_manage()
    with results:
        tab_results()
