# ユメザメの仮説 한국어 패치 빌드 (일본어 자리를 한국어로 교체)
#   python tools/build.py [게임 폴더] [출력 폴더]
#     게임 폴더: 패치 전 원본 (기본값: Steam 기본 설치 경로). meta/game.json 의 해시와 맞아야 한다
#     출력 폴더: 게임 폴더에 덮어쓸 파일이 만들어진다 (기본값: dist/stage)
#   필요: Python 3.10+, UnityPy, TypeTreeGeneratorAPI, Pillow, fontTools, .NET 9 SDK
#   환경 변수(선택): YZ_FONT  = x12y12pxMaruMinyaHangul.ttf 경로 (없으면 글꼴을 넣지 않아 한글이 안 나온다)
#                    YZ_IMAGES = 번역 이미지 폴더(<파일>__<path_id>.png), YZ_VIDEOS = 번역 영상 폴더(<이름>.webm). 없으면 건너뛴다
import collections, hashlib, json, os, shutil, struct, subprocess, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import UnityPy
from UnityPy.enums import TextureFormat
from UnityPy.helpers.TypeTreeGenerator import TypeTreeGenerator

sys.stdout.reconfigure(encoding="utf-8")
REPO = Path(__file__).resolve().parent.parent
GAME = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(r"C:\Program Files (x86)\Steam\steamapps\common\ユメザメの仮説")
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else REPO / "dist" / "stage"
NAME = "HypotheticalDatingSim_Data"
DATA, ODATA = GAME / NAME, OUT / NAME
FONT = os.environ.get("YZ_FONT"); IMAGES = os.environ.get("YZ_IMAGES"); VIDEOS = os.environ.get("YZ_VIDEOS")
VIDEO_FILE = "yumezame_ko.resource"; CLIPS = ("short_staffrole", "test_endroll", "true_staffrole", "simple_staffrole")

load = lambda p: json.loads((REPO / p).read_text(encoding="utf-8"))
sid = lambda s: hashlib.sha1(s.encode()).hexdigest()[:10]     # 원문 대신 쓰는 이름표(저장소에는 원문을 두지 않는다)
META, TARGETS = load("meta/game.json"), load("tools/data/targets.json")
STORY, LOC = load("translations/story.ko.json"), load("translations/loc.ko.json")

SPEECH = {"text": ("text", 3), "true_event_text": ("true", 3), "meta_event_text": ("meta", 3), "same_text": ("same", 3), "still_text": ("still", 3), "dream_text": ("dream", 4)}
CHOICE = {"choice": "choice", "dream_choice": "dchoice"}
BYID = {"character_name": ("chara", 2), "fashion": ("fashion", 1), "route_table": ("route", 2), "Still_album": ("album", 3), "Still_title_album": ("album_title", 3)}
BYTEXT = {"interact_obj": [("name", 2)], "picture_object_id": [("name", 2)], "event": [("evname", 9), ("place", 11)], "background": [("place", 7)]}
TABLES = {*SPEECH, *CHOICE, *BYID, *BYTEXT}


def patch_table(name, text):
    """표(TSV) 하나를 번역한다. 번역 칸 말고는 한 글자도 바꾸지 않는다."""
    lines, seen = text.split("\n"), collections.Counter()
    for i, line in enumerate(lines):
        if i == 0 or not line:
            continue
        r = line.split("\t")
        if name in SPEECH:
            tag, col = SPEECH[name]; todo = [(col, STORY.get(f"{tag}/{r[0]}/{r[1]}"))]
        elif name in CHOICE:
            seen[r[0], r[1]] += 1; todo = [(2, STORY.get(f"{CHOICE[name]}/{r[0]}/{r[1]}/{seen[r[0], r[1]]}"))]
        elif name in BYID:
            tag, col = BYID[name]; todo = [(col, LOC.get(f"{tag}/{r[0]}"))]
        else:
            todo = [(col, LOC.get(f"{tag}/{sid(r[col])}")) for tag, col in BYTEXT[name]]
        for col, ko in todo:
            if ko is not None:
                assert "\t" not in ko and "\n" not in ko, (name, i)
                r[col] = ko
        lines[i] = "\t".join(r)
    return "\n".join(lines)


def patch_strings(raw, ids):
    """컴포넌트 안의 '길이 + UTF-8 + 4바이트 맞춤' 문자열 가운데 이름표가 ids 에 있는 것을 모두 바꾼다."""
    out, i, hit = bytearray(), 0, set()
    while i < len(raw):
        if i + 4 <= len(raw):
            n = struct.unpack_from("<i", raw, i)[0]
            if 0 < n <= len(raw) - i - 4:
                try: key = "ui/" + sid(raw[i + 4:i + 4 + n].decode("utf-8"))
                except UnicodeDecodeError: key = None
                if key in ids:
                    b = LOC[key].encode(); out += struct.pack("<i", len(b)) + b + b"\0" * (-len(b) % 4)
                    i += 4 + n + (-n % 4); hit.add(key); continue
        out += raw[i:i + 4]; i += 4
    assert hit == set(ids), ("못 찾은 문구", set(ids) - hit)
    return bytes(out)


def job(f):
    log = collections.Counter(); env = UnityPy.load(str(DATA / f)); ob = {o.path_id: o for o in env.objects}
    if f == "resources.assets":
        for o in env.objects:
            if o.type.name == "TextAsset" and o.peek_name() in TABLES:
                d = o.read(); d.m_Script = patch_table(d.m_Name, d.m_Script); d.save(); log["표"] += 1
        if VIDEOS:
            pos = {}
            with open(ODATA / VIDEO_FILE, "wb") as w:
                for v in CLIPS:
                    b = (Path(VIDEOS) / f"{v}.webm").read_bytes(); pos[v] = (w.tell(), len(b)); w.write(b + b"\0" * (-len(b) % 16))
            for o in env.objects:
                if o.type.name == "VideoClip":
                    t = o.read_typetree(); off, size = pos[t["m_Name"]]
                    t["m_ExternalResources"] = {"m_Source": VIDEO_FILE, "m_Offset": off, "m_Size": size}; o.save_typetree(t); log["영상"] += 1
    for pid, ids in TARGETS["ui"].get(f, {}).items():
        o = ob[int(pid)]; o.set_raw_data(patch_strings(bytes(o.get_raw_data()), ids)); log["화면 문구"] += len(ids)
    if f in ("resources.assets", "sharedassets0.assets"):
        gen = TypeTreeGenerator(META["unity"]); gen.load_local_dll_folder(str(DATA / "Managed"))
        patch_font(f, ob, gen)
        if f == "resources.assets":
            patch_photo_list(ob, gen)
    if IMAGES:
        for p in sorted(Path(IMAGES).glob(f"{f}__*.png")):
            from PIL import Image
            d = ob[int(p.stem.rsplit("__", 1)[1])].read(); im = Image.open(p).convert("RGBA"); assert im.size == (d.m_Width, d.m_Height), p.name
            d.set_image(im, target_format=TextureFormat.RGBA32, mipmap_count=1); d.save(); log["이미지"] += 1
    (ODATA / f).write_bytes(env.file.save())
    return f, dict(log)


def edit(o, node, fn):
    t = o.read_typetree(node); fn(t); o.save_typetree(t, node)


def patch_font(f, ob, gen):
    """비어 있던 동적 글꼴을 한글 글꼴로 바꾸고 폴백으로 건다 (글꼴 데이터는 sharedassets0:165)."""
    FA, ST = gen.get_nodes_up("Unity.TextMeshPro", "TMPro.TMP_FontAsset"), gen.get_nodes_up("Unity.TextMeshPro", "TMPro.TMP_Settings")
    if not FONT:
        print("[글꼴] YZ_FONT 없음 — 한글 글꼴 생략"); return
    from fontTools.ttLib import TTFont
    h = TTFont(FONT); em = h["head"].unitsPerEm; PT, PAD, AT = 48, 6, 2048; asc = h["hhea"].ascent / em * PT; des = h["hhea"].descent / em * PT
    first = f == "sharedassets0.assets"
    pid, mat, scale, name = (313, 7, .75, "MaruMinyaHangul x0.75") if first else (23370, 57, 1.0, "MaruMinyaHangul")

    def font(t):
        t["m_FaceInfo"].update(m_FamilyName="x12y12pxMaruMinyaHangul", m_StyleName="Regular", m_PointSize=PT, m_Scale=scale, m_LineHeight=asc - des, m_AscentLine=asc, m_CapLine=asc, m_MeanLine=asc * .6, m_Baseline=0.0, m_DescentLine=des)
        t.update(m_Name=name, m_AtlasWidth=AT, m_AtlasHeight=AT, m_AtlasPadding=PAD, m_AtlasRenderMode=4165, m_IsMultiAtlasTexturesEnabled=1, m_FreeGlyphRects=[{"m_X": 0, "m_Y": 0, "m_Width": AT - 1, "m_Height": AT - 1}])
    edit(ob[pid], FA, font)
    m = ob[mat].read_typetree(); fl = {"_GradientScale": PAD + 1.0, "_TextureWidth": float(AT), "_TextureHeight": float(AT)}
    m["m_SavedProperties"]["m_Floats"] = [(k, fl.get(k, v)) for k, v in m["m_SavedProperties"]["m_Floats"]]; ob[mat].save_typetree(m)
    if first:
        t = ob[165].read_typetree(); b = Path(FONT).read_bytes(); t["m_FontData"] = list(b) if isinstance(t["m_FontData"], list) else b
        t["m_FontNames"] = ["x12y12pxMaruMinyaHangul"]; ob[165].save_typetree(t)
        for p in (311, 312):
            edit(ob[p], FA, lambda t: t.update(m_FallbackFontAssetTable=[{"m_FileID": 0, "m_PathID": 313}]))
    else:
        edit(ob[23386], ST, lambda t: t.update(m_fallbackFontAssets=[{"m_FileID": 0, "m_PathID": 23370}], m_UseModernHangulLineBreakingRules=1))


def patch_photo_list(ob, gen):
    """찍힌 것 이름 목록(2열 x 3행): 옆 칸에 닿을 만큼 긴 이름만 글자를 줄인다. 촬영 직후 화면(23740)은 오른쪽 칸을 13 옮긴다."""
    TM, SN = gen.get_nodes_up("Unity.TextMeshPro", "TMPro.TextMeshProUGUI"), gen.get_nodes_up("Assembly-CSharp", "Serial")
    rect = lambda go: ob[go].read_typetree()["m_Component"][0]["component"]["m_PathID"]
    for sp in (23740, 23741, 26600, 26601, 26602):
        t = ob[sp].read_typetree(SN); P = [t[f"textmeshpro_{i}"]["m_PathID"] for i in range(1, 7)]
        GO = [ob[q].read_typetree(TM)["m_GameObject"]["m_PathID"] for q in P]; R = [ob[rect(g)].read_typetree() for g in GO]; gap = 24
        if sp == 23740:
            gap = 48
            for i in (3, 4, 5):
                R[i]["m_AnchoredPosition"]["x"] += 13.0; ob[rect(GO[i])].save_typetree(R[i])
        sc = R[0]["m_LocalScale"]["x"]; left = [r["m_AnchoredPosition"]["x"] - r["m_SizeDelta"]["x"] * sc * r["m_Pivot"]["x"] for r in R]
        for i, q in enumerate(P):
            j = i % 3; width = min(302.0, (left[j + 3] - left[j]) / sc - gap); full = R[i]["m_SizeDelta"]["x"]

            def fit(t, full=full, width=width):
                t["m_margin"]["z"] = full - width
                t.update(m_enableAutoSizing=1, m_fontSizeMax=t["m_fontSize"], m_fontSizeMin=18.0, m_enableWordWrapping=0)
            edit(ob[q], TM, fit)


def dll():
    rules = [{"type": t, "id": i, "new": LOC[f"code/{i}"].replace("\\n", "\n")} for i, ts in TARGETS["code"].items() for t in ts]
    tmp = OUT / "dll_rules.json"; tmp.write_text(json.dumps(rules, ensure_ascii=False), encoding="utf-8")
    r = subprocess.run(["dotnet", "run", "-c", "Release", "--project", str(REPO / "tools" / "dllpatch"), "--", str(DATA / "Managed" / "Assembly-CSharp.dll"), str(ODATA / "Managed" / "Assembly-CSharp.dll"), str(DATA / "Managed"), str(tmp)], capture_output=True, text=True, encoding="utf-8")
    tmp.unlink(); print((r.stdout + r.stderr).strip()); r.check_returncode()


if __name__ == "__main__":
    for f, h in META["sha256"].items():
        p = DATA / f
        if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest() != h:
            sys.exit(f"원본과 다른 파일: {f} (패치가 이미 적용됐거나 게임이 업데이트됨 — Steam 무결성 검사로 원본을 받을 것)")
    shutil.rmtree(ODATA, ignore_errors=True); (ODATA / "Managed").mkdir(parents=True)
    with ProcessPoolExecutor(6) as ex:
        for f, log in ex.map(job, [f for f in META["sha256"] if not f.startswith("Managed/")]):
            print(f, log)
    dll()
    print(f"빌드 완료 → {ODATA}")
