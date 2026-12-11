"""Build data/campus/registry.json from hand-transcribed official 3D legends.

Numbers/names/categories were read by eye from the SKKU official campus map
images; anchors are eyeballed pin positions (ESTIMATED). No map art is copied.
"""

import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "data/campus/registry.json"
SIZE = {"natural": (1294, 1356), "humanities": (1354, 1418)}
PLAN = {"natural": (1622, 1028), "humanities": (1312, 1018)}
PREFIX = {"natural": "nsc", "humanities": "hssc"}

# number|name|pin_x|pin_y  grouped by official legend category
NATURAL = {
    "생활/체육시설": "01|킹고광장|708|332 02|글로벌광장|796|328 06|대운동장|234|368 07|축구장|315|441 08|테니스장|376|489 09|야구장|554|576 10|농구장|192|347",
    "편의시설 등": "03|학생회관|628|313 04|복지회관|518|348 05|수성관|544|414 11|유틸리티센터|923|152 48|삼성학술정보관|725|255 49|운용재|393|356 70|대강당|650|460 72|체육관|407|506 89|학군단|370|369",
    "공과/정보통신대학": "21|제1공학관|835|237 22|제1공학관|853|208 23|제1공학관|790|203 24|공학실습동|966|208 25|제2공학관|723|192 26|제2공학관|753|157 27|제2공학관|672|165 30|건축환경실험실|886|239 40|반도체관|1167|252 99|모듈러|910|373",
    "자연과학대학 등": "31|제1과학관|636|245 32|제2과학관|580|242 33|화학관|1117|287 51|기초학문관|519|251 53|약학관|1047|299 61|생명공학관|431|255 62|생명공학관|488|209 71|의학관|735|393",
    "연구시설": "36|E센터|822|132 37|CNS센터|878|147 81|제1종합연구동|1095|212 82|전자현미경동|1044|259 83|제2종합연구동|1008|164 84|제약기술관|1078|329 85|산학협력센터|596|171 86|N센터|967|316",
    "기숙사": "91|인관|369|200 92|의관|449|157 93|예관|529|147 95|지관|685|72 96|게스트하우스|754|103 98|신관|286|234",
    "기타시설": "19|후문(서문)|142|319 100|정문|983|456 101|공자로|804|281 103|북문|615|146 104|북서문(쪽문)|385|175 105|해오름길|409|281",
    "기타시설(건물)": "12|환경플랜트|1041|397",
}
HUMANITIES = {
    "생활/체육시설": "01|금잔디광장|513|646 02|대운동장|360|690 03|농구코트|425|686 04|노천극장|514|690",
    "편의시설 등": "1|600주년기념관|752|610 4|교수회관|519|547 7|중앙학술정보관|680|556 8|학생회관|616|696",
    "범례 제목 없음": "2|법학관|229|672 5|호암관|409|600 9|국제관|879|672 17|양현관|471|458 31|퇴계인문관|320|528 32|다산경제관|410|528 33|경영관|479|574 61|수선관|272|650 62|수선관(별관)|286|570",
    "성균관": "97|비천당|850|742 98|명륜당|941|735 99|대성전|1022|773",
    "기숙사": "100|킹고하우스(K-하우스)|804|580 101|인터내셔널하우스(I-하우스)|685|781",
    "기타시설": "05|유림회관|1100|744 06|정문|1174|770 07|철문|829|796 08|동문(쪽문)|613|568 09|후문|148|585 10|옥류정|144|642",
}
# Kakao plan label positions, only where the label is readable
PLAN_ANCHORS = {
    "natural": {
        "85": (968, 95),
        "61": (660, 118),
        "51": (731, 218),
        "32": (811, 322),
        "31": (861, 433),
        "48": (829, 543),
        "03": (587, 517),
        "49": (285, 408),
        "05": (333, 712),
        "72": (50, 897),
        "70": (378, 898),
        "71": (535, 938),
        "86": (945, 964),
        "53": (1137, 1000),
        "24": (1364, 678),
        "81": (1427, 917),
        "22": (1211, 576),
        "27": (1180, 198),
        "26": (1280, 247),
    },
    "humanities": {
        "31": (376, 45),
        "32": (460, 135),
        "33": (557, 188),
        "4": (656, 200),
        "5": (463, 298),
        "61": (268, 372),
        "2": (191, 462),
        "02": (406, 465),
        "01": (640, 352),
        "8": (668, 462),
        "9": (1014, 617),
        "97": (926, 678),
        "98": (1123, 788),
        "99": (1154, 920),
        "101": (885, 805),
    },
}
CONFLICTS = {
    ("natural", "06"): "Kakao plan labels 대운동장 as 42",
    ("natural", "07"): "Kakao plan labels 축구장 as 44",
    ("natural", "96"): "Kakao plan labels 게스트하우스 as 37 (official 37 is CNS센터)",
    ("humanities", "01"): "Kakao plan labels 금잔디광장 as 15",
    ("humanities", "02"): "Kakao plan labels 대운동장 as 21",
    ("humanities", "101"): "Kakao plan labels I-하우스 as 16",
}


def anchor(x, y, size, source, status):
    return {
        "x": round(x / size[0], 3),
        "y": round(y / size[1], 3),
        "anchor_source": source,
        "verification_status": status,
    }


def build():
    rows = []
    for campus, groups in (("natural", NATURAL), ("humanities", HUMANITIES)):
        for category, packed in groups.items():
            for item in packed.split():
                number, name, x, y = item.split("|")
                plan = PLAN_ANCHORS[campus].get(number)
                row = {
                    "campus_id": campus,
                    "building_id": f"{PREFIX[campus]}-{number}",
                    "official_number": number,
                    "official_name": name,
                    "category": category,
                    "map_anchor": anchor(
                        int(x),
                        int(y),
                        SIZE[campus],
                        "official_3d_pin_eyeballed",
                        "ESTIMATED",
                    ),
                    "plan_anchor": anchor(
                        *plan,
                        PLAN[campus],
                        "kakao_plan_label_eyeballed",
                        "UNVERIFIED" if campus == "humanities" else "ESTIMATED",
                    )
                    if plan
                    else None,
                    "geometry": {"kind": "unmodelled"},
                    "source": "SKKU official campus 3D map legend",
                    "verification_status": "VERIFIED",
                }
                if (campus, number) in CONFLICTS:
                    row["conflict"] = CONFLICTS[(campus, number)]
                rows.append(row)
    return {"schema_version": "0.2-beta", "buildings": rows}


if __name__ == "__main__":
    OUT.write_text(json.dumps(build(), ensure_ascii=False, indent=1) + "\n")
    print(len(build()["buildings"]), "entries")
