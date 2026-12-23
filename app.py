"""Flyer Lab:チラシを、誰でも読める案内ページに。"""
import hmac
import io

import qrcode
import streamlit as st

import ai
import db
import guide
from checks import (
    COLORS, LABELS, LANGUAGES, NOTICE_COLORS, contrast_ratio, find_problems, lost_details, unchanged_count,
)

st.set_page_config(page_title="Flyer Lab", page_icon="📄")

EVENT_NAMES = {"view": "開いた数", "speak": "読み上げ", "big": "文字拡大",
               "invert": "白黒反転", "easy": "やさしい日本語", "en": "英語", "zh": "中国語"}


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
        translation_editor(db.get_flyer(state["published"]), "new")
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
                        st.error(f"{e} 急ぐときは、下の「手で入力する」を使ってください。")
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


def translation_editor(flyer, prefix):
    """留学生向けの英語・中国語の翻訳を作り、確認して案内ページに出す。"""
    st.subheader("英語・中国語の翻訳")
    state, key = st.session_state, f"trans_{flyer['id']}"
    saved = db.get_translation(flyer["id"], flyer["fields"])
    if saved:
        st.success("案内ページで英語と中国語を選べます。")
    else:
        st.caption("まだ翻訳がありません。日本語の内容を直した後も、作り直しが必要です。")
    if st.button("AIで翻訳を作り直す" if saved else "AIで翻訳を作る", key=f"{prefix}_make_{key}"):
        with st.spinner("翻訳中…"):
            try:
                state[key] = {"source": flyer["fields"], "texts": ai.translate(flyer["fields"])}
                state["trans_no"] = state.get("trans_no", 0) + 1
            except ai.ReadError as e:
                st.error(str(e))

    draft = state.get(key)
    if draft and draft["source"] != flyer["fields"]:
        del state[key]  # 翻訳中に日本語が変わったら、古い下書きは使わない
        draft = None
    texts = draft["texts"] if draft else saved
    if not texts:
        return
    edited = {}
    for lang in ("en", "zh"):
        with st.expander(f"{LANGUAGES[lang]} を確認・修正", expanded=bool(draft)):
            edited[lang] = {}
            for name, label in LABELS.items():
                original = flyer["fields"].get(name)
                if not original:
                    edited[lang][name] = ""
                    continue
                widget = st.text_area if name == "content" else st.text_input
                value = widget(f"{label}({original})" if name != "content" else label, value=texts[lang].get(name, ""),
                               key=f"{prefix}_{key}_{lang}_{name}_{state.get('trans_no', 0)}").strip()
                edited[lang][name] = value
                lost = lost_details(original, value, lang)
                if not value:
                    st.warning(f"{label}:訳がありません。")
                elif lost:
                    st.warning(f"{label}:「{'」「'.join(lost)}」が訳の中に見つかりません。合っているか確認してください。")
    st.caption("分からない言葉は、その言語が分かる人に見てもらいましょう。案内ページには「AIによる翻訳」と表示されます。")
    if st.button("この翻訳を案内ページに出す", type="primary", key=f"{prefix}_save_{key}"):
        db.save_translation(flyer["id"], flyer["fields"], edited)
        state.pop(key, None)
        state["trans_no"] = state.get("trans_no", 0) + 1
        st.rerun()


def post_notice(flyer, body):
    """お知らせを出す。先に日本語を出し、翻訳があるチラシなら後から訳を足す。"""
    notice_id = db.add_notice(flyer["id"], body)
    if not db.get_translation(flyer["id"], flyer["fields"]):
        return
    with st.spinner("お知らせを翻訳中…"):
        try:
            texts = ai.translate({"body": body})
        except ai.ReadError:
            st.warning("お知らせは日本語で出しました。翻訳はできなかったので、英語・中国語のページにも日本語で表示されます。")
            return
    if any(not texts[lang]["body"] or lost_details(body, texts[lang]["body"], lang) for lang in texts):
        st.warning("お知らせは日本語で出しました。訳の数字が合わない可能性があるため、翻訳は出していません。")
        return
    db.save_translation(f"notice:{notice_id}", {"body": body}, texts)


def tab_manage():
    flyers = db.list_flyers()
    if not flyers:
        st.info("公開したチラシがここに並びます。")
        return
    by_id = {f["id"]: f for f in flyers}
    flyer_id = st.selectbox(
        "チラシ", by_id,
        format_func=lambda i: f"{by_id[i]['fields']['event_name']}({by_id[i]['created_at']} 作成)",
    )
    flyer = by_id[flyer_id]

    st.subheader("当日のお知らせ")
    with st.form(f"notice_{flyer_id}", clear_on_submit=True):
        body = st.text_input("お知らせの内容", placeholder="開始が10分遅れます。18:10から始めます。")
        if st.form_submit_button("お知らせを出す") and body.strip():
            post_notice(flyer, body.strip())
    for n in db.list_notices(flyer_id):
        left, right = st.columns([5, 1])
        left.write(f"{n['created_at']}　{n['body']}")
        translated = db.get_translation(f"notice:{n['id']}", {"body": n["body"]})
        if translated:
            left.caption(f"{translated['en']['body']} ／ {translated['zh']['body']}")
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
        flyer = db.get_flyer(flyer_id)
    translation_editor(flyer, "manage")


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


flyer_id = st.query_params.get("id")
if flyer_id:
    guide.show(flyer_id)
else:
    guide.page_language(data={"lang": "ja"}, key="page_language", height=1)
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
