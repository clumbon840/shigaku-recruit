#!/usr/bin/env python3
"""日私教研の教職員募集情報を取得し、data.json を更新する。変更があるときだけ書き込む。"""
import json, re, sys, os, urllib.request, datetime
from html.parser import HTMLParser

URL = "https://www.shigaku.or.jp/employ/index.html"
OUT = os.path.join(os.path.dirname(__file__), "..", "data.json")
SUBJ = ["国語","社会","数学","理科","英語","その他外国語","保健体育","音楽","美術","その他芸術","技術・家庭","情報","専門教育","養護","事務","その他"]
PREFS = set("北海道 青森県 岩手県 宮城県 秋田県 山形県 福島県 茨城県 栃木県 群馬県 埼玉県 千葉県 東京都 神奈川県 三重県 新潟県 富山県 石川県 福井県 山梨県 長野県 岐阜県 静岡県 愛知県 滋賀県 京都府 大阪府 兵庫県 奈良県 和歌山県 鳥取県 島根県 岡山県 広島県 山口県 徳島県 香川県 愛媛県 高知県 福岡県 佐賀県 長崎県 熊本県 大分県 宮崎県 鹿児島県 沖縄県 海外".split())
JST = datetime.timezone(datetime.timedelta(hours=9))

class ToText(HTMLParser):
    def __init__(self):
        super().__init__(); self.out = []; self.skip = 0; self.href = None; self.abuf = []
    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"): self.skip += 1
        elif tag == "a": self.href = dict(attrs).get("href", ""); self.abuf = []
        elif tag not in ("b", "strong", "em", "span"): self.out.append("\n")
    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"): self.skip = max(0, self.skip - 1)
        elif tag == "a":
            t = "".join(self.abuf)
            self.out.append("\n§%s§学校サイトへ\n" % self.href if "学校サイトへ" in t else t)
            self.href = None
        elif tag not in ("b", "strong", "em", "span"): self.out.append("\n")
    def handle_data(self, d):
        if self.skip: return
        (self.abuf if self.href is not None else self.out).append(d)

def to_text(html):
    p = ToText(); p.feed(html); return "".join(p.out)

def parse(text):
    lines = [s.strip() for s in text.replace("\r", "").split("\n") if s.strip()]
    pref = ""; cur = None; st = ""; prev = ""; out = []
    def fin(name=None):
        nonlocal cur
        if not cur: return
        if name and cur["_n"] and cur["_n"][-1] == name: cur["_n"].pop()
        cur["note"] = " ".join(cur["_n"])[:300]; del cur["_n"]; out.append(cur); cur = None
    for l0 in lines:
        l = re.sub(r"^#+\s*", "", l0)
        m = re.match(r"^§(.*)§学校サイトへ$", l) or re.match(r"^\[学校サイトへ\]\((.*)\)$", l)
        if m or l == "学校サイトへ":
            name = prev; fin(prev)
            cur = {"pref": pref, "name": name, "url": m.group(1) if m else "", "subjects": [], "date": "", "deadline": "", "_n": []}
            st = "pre"; prev = ""; continue
        if l in PREFS: fin(); pref = l; prev = l; continue
        if re.match(r"^(日私教研について|Copyright|〒)", l): fin(); prev = l; continue
        if cur:
            if l.startswith("募集教科"): st = "subj"; prev = l; continue
            if st == "pre": prev = l; continue
            if st == "subj" and "情報掲載日" not in l:
                for s in re.split(r"[\s、,]+", l):
                    s = re.sub(r"※\d?", "", s)
                    if s in SUBJ and s not in cur["subjects"]: cur["subjects"].append(s)
                prev = l; continue
            r = l
            md = re.search(r"情報掲載日[：:]\s*(\d{4})/(\d{1,2})/(\d{1,2})", r)
            if md: cur["date"] = "%s-%02d-%02d" % (md[1], int(md[2]), int(md[3])); r = r.replace(md[0], ""); st = "meta"
            mk = re.search(r"募集締切日[：:]\s*(随時|(\d{4})/(\d{1,2})/(\d{1,2}))", r)
            if mk: cur["deadline"] = "随時" if mk[1] == "随時" else "%s-%02d-%02d" % (mk[2], int(mk[3]), int(mk[4])); r = r.replace(mk[0], "")
            r = r.strip()
            if r: cur["_n"].append(r)
        prev = l
    fin()
    return [x for x in out if x["subjects"] and x["name"]]

def sig(x): return [sorted(x["subjects"]), x["date"], x["deadline"], x["note"], x["url"]]
def key(x): return x["pref"] + "|" + x["name"]

def main():
    req = urllib.request.Request(URL, headers={"User-Agent": "shigaku-recruit-viewer (personal use; daily check)"})
    html = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
    items = parse(to_text(html))
    if len(items) < 100:
        print("取得件数が少なすぎます(%d件)。構造変更の可能性があるため中断します。" % len(items)); sys.exit(1)
    today = datetime.datetime.now(JST).strftime("%Y-%m-%d")
    prev = {}; prev_changes = {"at": "", "list": []}; first_run = True
    if os.path.exists(OUT):
        old = json.load(open(OUT, encoding="utf-8")); first_run = False
        prev = {key(x): x for x in old["items"]}; prev_changes = old.get("last_changes", prev_changes)
    changes = []
    for x in items:
        o = prev.get(key(x))
        if first_run: x["changed_at"] = ""
        elif o is None: x["changed_at"] = today; changes.append({"type": "新規", "pref": x["pref"], "name": x["name"], "detail": "、".join(x["subjects"])})
        elif sig(o) != sig(x):
            x["changed_at"] = today; d = []
            if sorted(o["subjects"]) != sorted(x["subjects"]): d.append("教科 " + "、".join(o["subjects"]) + " → " + "、".join(x["subjects"]))
            if o["deadline"] != x["deadline"]: d.append("締切 %s → %s" % (o["deadline"], x["deadline"]))
            if o["date"] != x["date"]: d.append("掲載日 %s → %s" % (o["date"], x["date"]))
            if o["note"] != x["note"]: d.append("備考更新")
            changes.append({"type": "更新", "pref": x["pref"], "name": x["name"], "detail": " / ".join(d) or "内容更新"})
        else: x["changed_at"] = o.get("changed_at", "")
    new_keys = {key(x) for x in items}
    for k, o in prev.items():
        if k not in new_keys: changes.append({"type": "掲載終了", "pref": o["pref"], "name": o["name"], "detail": ""})
    if not first_run and not changes: print("変更なし"); return
    lc = {"at": today, "list": changes[:200]} if changes else prev_changes
    now = datetime.datetime.now(JST).strftime("%Y-%m-%d %H:%M")
    head = json.dumps({"updated_at": now, "source": URL, "last_changes": lc}, ensure_ascii=False)[:-1]
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(head + ', "items": [\n' + ",\n".join(json.dumps(i, ensure_ascii=False) for i in items) + "\n]}\n")
    print("更新: %d校 / 変更 %d件" % (len(items), len(changes)))

if __name__ == "__main__": main()
