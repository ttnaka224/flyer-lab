"""AIを使わず、自分のプログラムで計算・判定する部分。"""
import re
import unicodedata

FACTS = {
    "date_time": "日時",
    "place": "場所",
    "belongings": "持ち物",
    "deadline": "申込締切",
    "how_to_apply": "申込方法",
    "contact": "問い合わせ先",
}
LABELS = {"event_name": "イベント名", **FACTS, "content": "内容"}

LANGUAGES = {"ja": "日本語", "en": "English", "zh": "中文"}
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]

# 案内ページの配色(文字, 背景)
COLORS = {
    "通常": ("#1a1a1a", "#ffffff"),
    "白黒反転": ("#ffffff", "#000000"),
}
NOTICE_COLORS = ("#5c1a00", "#fff1e0")


def _luminance(color):
    """色の明るさ(0〜1)。WCAG 2.xの相対輝度の計算式。"""
    values = []
    for i in (1, 3, 5):
        c = int(color[i : i + 2], 16) / 255
        values.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = values
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(color1, color2):
    """文字と背景の色の差(1〜21)。通常の文字は4.5以上が目安。"""
    light, dark = sorted((_luminance(color1), _luminance(color2)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def is_phone_only(text):
    """連絡先が電話番号だけなら True。"""
    if not text:
        return False
    has_phone = re.search(r"0\d{1,4}[-‐ー−(\s]?\d{1,4}[-‐ー−)\s]?\d{3,4}", text)
    has_other = re.search(
        r"@|http|www\.|メール|mail|LINE|ライン|DM|インスタ|Instagram|Twitter|フォーム|QR|FAX",
        text,
        re.IGNORECASE,
    )
    return bool(has_phone and not has_other)


def find_problems(fields):
    """公開前に知らせる、情報の漏れと届きにくい点。"""
    problems = []
    for key in ("event_name", "date_time", "place"):
        if not fields.get(key):
            problems.append(f"{LABELS[key]}がありません。")
    contact = fields.get("contact")
    if not contact:
        problems.append("問い合わせ先がありません。")
    for key in ("contact", "how_to_apply"):
        if is_phone_only(fields.get(key)):
            problems.append(
                f"{LABELS[key]}が電話だけです。電話を使えない人のために、メールやSNSなど文字で連絡できる方法を足しましょう。"
            )
    return problems


def lost_details(original, translated, lang):
    """訳したときに消えたり変わったりした、数字・メールアドレス・URLを返す。"""
    source = unicodedata.normalize("NFKC", original or "")
    target = unicodedata.normalize("NFKC", translated or "")
    lost = []
    for text in re.findall(r"https?://[!-~]+|[\w.+-]+@[\w.-]+", source, re.ASCII):
        if text not in target:
            lost.append(text)
        source = source.replace(text, " ")
    if lang == "en":  # 「1月」は January などに変わるので、月の名前で確かめる
        for month in re.findall(r"(\d{1,2})月", source):
            number = int(month)
            name = MONTHS[number - 1] if 1 <= number <= 12 else month
            if name not in target.lower() and month not in re.findall(r"\d+", target):
                lost.append(f"{month}月")
        source = re.sub(r"\d{1,2}月", " ", source)
    numbers = [n.lstrip("0") or "0" for n in re.findall(r"\d+", target)]
    for n in re.findall(r"\d+", source):
        if (n.lstrip("0") or "0") not in numbers:
            lost.append(n)
    return lost


def unchanged_count(ai_fields, final_fields):
    """AIの読み取りを人が直さずに済んだ項目数。"""
    return sum((ai_fields.get(k) or "") == (final_fields.get(k) or "") for k in LABELS)
