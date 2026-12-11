"""Tiny synthetic fixtures. No real review text, names or ids."""

import io
import zipfile


def review_div(rating_pct: float, semester: str, text: str, up: str = "") -> str:
    up_span = f'<span class="posvote">{up}</span>' if up else ""
    return (
        '<div class="article"><div class="article_header"><div class="title">'
        f'<div class="rate"><span class="star"><span class="on" style="width: {rating_pct}%;"></span></span></div>'
        f'<div class="info"><span class="semester">{semester}</span></div></div>'
        f'<div class="buttons"><button class="posvote">추천{up_span}</button></div></div>'
        f'<div class="text">{text}</div></div>'
    )


def page_html(
    lecture_id: str = "111", name: str = "테스트과목", avg: str = "4.00", reviews: list[str] | None = None
) -> str:
    body = "".join(reviews or [])
    empty = '<p class="noarticles">none</p>' if not reviews else ""
    return (
        f"<html><head><title>{name} 강의실 - 에브리타임</title>"
        f'<meta property="og:url" content="https://everytime.kr/lecture/view/{lecture_id}"></head><body>'
        f'<div class="container"><div class="bottombar"><div class="tabbar"><a href="/lecture/view/{lecture_id}"><figure class="article"></figure></a></div></div>'
        '<div class="pane"><div class="article_tab"><div class="header"><div class="average">'
        f'<span class="title">{avg}</span><span class="star"><span class="on" style="width: 80%;"></span></span></div></div>'
        f'<div class="articles">{body}</div>{empty}</div></div></div></body></html>'
    )


SAMPLE_REVIEWS = [
    review_div(100, "24년 1학기 작성", "과제 많음<br>시험 어려움", "3"),
    review_div(60, "23년 2학기 작성", "조모임 있음 추천"),
]


def zip_bytes(entries: dict[str, bytes], utf8_flag: bool = True) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in entries.items():
            zi = zipfile.ZipInfo(n)
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, b)
    return buf.getvalue()
