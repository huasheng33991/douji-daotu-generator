#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""斗技助手 · 导图生成辅助工具。

子命令：
  locate   查找本机斗技助手安装目录（含 shishen.json + avatars/shishen）
  info     输出式神名库摘要 / 按 id 查名
  sheet    用 Pillow 生成带 id 标注的头像对照表（人工辨认头像用）
  icons    从攻略图中自动检测圆形头像并用 SIFT 匹配式神 id（需 opencv + numpy）
  match    指定圆心/半径，手工匹配单个或几个圆形头像（检测漏掉的图标用）
  validate 校验导图 JSON 结构、式神 id、多选组引用与可命中性

依赖：
  - locate / info / validate：仅需 Python 标准库
  - sheet：需要 Pillow
  - icons / match：需要 opencv-python、numpy、Pillow
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

ONMYOJI_IDS = {10, 11, 12, 13, 14, 15, 16}


# ---------------------------------------------------------------- app dir

def is_app_dir(p: Path) -> bool:
    return (p / "shishen.json").is_file() and (p / "avatars" / "shishen").is_dir()


def candidate_dirs(extra: list[str] | None = None) -> list[Path]:
    cands: list[Path] = []
    if extra:
        cands.extend(Path(x).expanduser() for x in extra)
    env = os.environ.get("YYS_APP_DIR")
    if env:
        cands.append(Path(env).expanduser())
    home = Path.home()
    for base in [home, home / "Desktop", home / "Documents", home / "AppData" / "Local",
                 home / "AppData" / "Local" / "Programs", home / "AppData" / "Roaming"]:
        if base.is_dir():
            try:
                for child in base.iterdir():
                    if child.is_dir() and ("斗技" in child.name or "douji" in child.name.lower()):
                        cands.append(child)
                        if (child / "斗技助手").is_dir():
                            cands.append(child / "斗技助手")
            except OSError:
                pass
    for fixed in [Path("D:/others/斗技助手"), Path("C:/others/斗技助手"),
                  Path("D:/斗技助手"), Path("C:/斗技助手"), Path("E:/斗技助手")]:
        cands.append(fixed)
    # 去重并保留发现顺序
    seen = set()
    out = []
    for c in cands:
        key = str(c).lower()
        if key not in seen:
            seen.add(key)
            out.append(c)
    return out


def find_app_dir(extra: list[str] | None = None) -> Path | None:
    for c in candidate_dirs(extra):
        try:
            if is_app_dir(c):
                return c
        except OSError:
            continue
    # 常见根目录向下最多扫两层
    roots = list(extra or []) + [str(Path.home()), "D:/", "C:/", "E:/"]
    for r in roots:
        rp = Path(r)
        if not rp.is_dir():
            continue
        try:
            for pat in ("*/shishen.json", "*/*/shishen.json"):
                for sj in rp.glob(pat):
                    d = sj.parent
                    if (d / "avatars" / "shishen").is_dir():
                        return d
        except OSError:
            pass
    return None


def load_names(app_dir: Path) -> dict[int, str]:
    p = app_dir / "shishen.json"
    raw = json.loads(p.read_text(encoding="utf-8"))
    names: dict[int, str] = {}
    if isinstance(raw, list):
        for s in raw:
            try:
                names[int(s.get("id"))] = str(s.get("name") or "")
            except Exception:
                pass
    return names


def cmd_locate(args) -> int:
    d = find_app_dir(args.root)
    if not d:
        print("未找到斗技助手安装目录（需包含 shishen.json 与 avatars/shishen/）。")
        print("请用 --root <安装目录> 或设置环境变量 YYS_APP_DIR 指定。")
        return 2
    print(f"APP_DIR={d}")
    for rel in ["shishen.json", "avatars/shishen", "battles.db", "daotu.json", "yuhun_names.json"]:
        p = d / rel
        print(f"  {'OK ' if p.exists() else '-- '} {rel}")
    return 0


def cmd_info(args) -> int:
    d = Path(args.app_dir).expanduser() if args.app_dir else find_app_dir()
    if not d or not is_app_dir(d):
        print("未找到斗技助手安装目录，请先运行 locate 或传 --app-dir。", file=sys.stderr)
        return 2
    names = load_names(d)
    if args.ids:
        for tok in args.ids.split(","):
            tok = tok.strip()
            if not tok:
                continue
            try:
                i = int(tok)
            except ValueError:
                print(f"{tok}\t<非数字>")
                continue
            print(f"{i}\t{names.get(i, '<未知/阴阳师?>')}")
        return 0
    if args.grep:
        kw = args.grep
        for i in sorted(names):
            if kw in names[i]:
                print(f"{i}\t{names[i]}")
        return 0
    print(f"app_dir={d}  shishen={len(names)}")
    print("ids:", ",".join(str(i) for i in sorted(names)[:10]), "...")
    return 0


# ---------------------------------------------------------------- extract text / pdf render

def _extract_docx(path: Path) -> str:
    import zipfile
    import xml.etree.ElementTree as ET
    with zipfile.ZipFile(path) as z:
        try:
            xml = z.read("word/document.xml")
        except KeyError:
            return ""
    root = ET.fromstring(xml)
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    out = []
    for p in root.iter(ns + "p"):
        texts = [t.text or "" for t in p.iter(ns + "t")]
        if texts:
            out.append("".join(texts))
    return "\n".join(out)


def _render_pdf(pdf: Path, render_dir: Path, max_side: int = 2000) -> list[Path]:
    render_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    try:
        import fitz  # PyMuPDF
    except Exception:
        fitz = None
    if fitz is not None:
        doc = fitz.open(str(pdf))
        for i, pg in enumerate(doc):
            w, h = pg.rect.width, pg.rect.height
            scale = min(2.0, max_side / max(w, h)) if max(w, h) > max_side else 1.5
            pix = pg.get_pixmap(matrix=fitz.Matrix(scale, scale))
            out = render_dir / f"{pdf.stem}_p{i + 1}.png"
            pix.save(str(out))
            written.append(out)
        return written
    import subprocess
    prefix = render_dir / f"{pdf.stem}_p"
    r = subprocess.run(["pdftoppm", "-png", "-r", "150", "-scale-to", str(max_side),
                        str(pdf), str(prefix)], capture_output=True, text=True)
    if r.returncode != 0:
        print("PDF 渲染失败：可安装 PyMuPDF（pip install pymupdf）或 poppler。", file=sys.stderr)
        print(r.stderr[:400], file=sys.stderr)
        return []
    return sorted(render_dir.glob(f"{pdf.stem}_p*.png"))


def cmd_extract(args) -> int:
    p = Path(args.input).expanduser()
    if not p.is_file():
        print("文件不存在:", p, file=sys.stderr)
        return 2
    suf = p.suffix.lower()
    if suf == ".pdf":
        text = ""
        err = ""
        try:
            import fitz
            doc = fitz.open(str(p))
            pages = [pg.get_text() for pg in doc]
            text = "\n\n".join(pages)
        except Exception as e:
            err = str(e)
        if not text.strip():
            import subprocess
            try:
                r = subprocess.run(["pdftotext", "-layout", str(p), "-"],
                                   capture_output=True, text=True)
                if r.returncode == 0:
                    text = r.stdout
            except Exception as e:
                err = err or str(e)
        if text.strip():
            print(text)
        else:
            print("[[PDF 无可提取文本（图片/扫描/思维导图导出图），已渲染为 PNG 供视觉读取]]")
            if err:
                print(f"(text extract note: {err})")
        if args.render or not text.strip():
            rdir = Path(args.render_dir).expanduser() if args.render_dir else p.parent / f"{p.stem}_pages"
            paths = _render_pdf(p, rdir, max_side=args.max_side)
            print("RENDERED_PAGES=" + ";".join(str(x) for x in paths))
        return 0
    if suf == ".docx":
        print(_extract_docx(p))
        return 0
    raw = p.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk", "big5"):
        try:
            print(raw.decode(enc))
            return 0
        except UnicodeDecodeError:
            continue
    print(raw.decode("utf-8", errors="replace"))
    return 0


# ---------------------------------------------------------------- sheet

def load_rgb_pil(path: Path):
    from PIL import Image
    return Image.open(path).convert("RGB")


def cmd_sheet(args) -> int:
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        print("需要 Pillow：pip install pillow", file=sys.stderr)
        return 2
    d = Path(args.app_dir).expanduser() if args.app_dir else find_app_dir()
    if not d or not is_app_dir(d):
        print("未找到斗技助手安装目录，请传 --app-dir。", file=sys.stderr)
        return 2
    names = load_names(d)
    ids = ([int(x) for x in args.ids.split(",") if x.strip()] if args.ids
           else sorted(names))
    av_dir = d / "avatars" / "shishen"
    size = args.size
    cols = args.cols
    out_dir = Path(args.out).expanduser() if args.out else Path.cwd()
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        font = ImageFont.truetype("arial.ttf", max(12, size // 8))
    except Exception:
        font = ImageFont.load_default()
    pages = [ids[i:i + cols * 5] for i in range(0, len(ids), cols * 5)]
    written = []
    for pi, page in enumerate(pages):
        rows = (len(page) + cols - 1) // cols
        canvas = Image.new("RGB", (cols * size, max(1, rows) * size), (24, 24, 24))
        dr = ImageDraw.Draw(canvas)
        for k, sid in enumerate(page):
            p = av_dir / f"{sid}.webp"
            if not p.is_file():
                continue
            im = load_rgb_pil(p).resize((size, size))
            x, y = (k % cols) * size, (k // cols) * size
            canvas.paste(im, (x, y))
            label = f"{sid}"
            dr.rectangle([x, y, x + len(label) * (size // 12) + 8, y + size // 7 + 4], fill=(0, 0, 0))
            dr.text((x + 3, y + 2), label, fill=(255, 60, 60), font=font)
        name = out_dir / (f"avatar_sheet_{pi + 1}.png" if len(pages) > 1 else "avatar_sheet.png")
        canvas.save(name)
        written.append(str(name))
    print("written:", ", ".join(written))
    return 0


# ---------------------------------------------------------------- vision match

def _require_cv():
    try:
        import cv2
        import numpy as np
        from PIL import Image
        return cv2, np, Image
    except Exception as e:
        print("icons/match 需要 opencv-python、numpy、Pillow：pip install opencv-python numpy pillow", file=sys.stderr)
        print(f"import error: {e}", file=sys.stderr)
        raise SystemExit(2)


def _load_avatar_feats(app_dir: Path, sift):
    import numpy as np
    from PIL import Image
    import glob as _glob
    avs = {}
    for p in _glob.glob(str(app_dir / "avatars" / "shishen" / "*.webp")):
        try:
            sid = int(os.path.basename(p).split(".")[0])
            im = np.array(Image.open(p).convert("RGB"))[:, :, ::-1].copy()
        except Exception:
            continue
        im = __import__("cv2").resize(im, (180, 180))
        kp, des = sift.detectAndCompute(__import__("cv2").cvtColor(im, __import__("cv2").COLOR_BGR2GRAY), None)
        if des is not None:
            avs[sid] = (kp, des)
    return avs


def _match_crop(cv2, bf, avs, crop, names, topn=3):
    if crop is None or crop.size == 0:
        return []
    crop = cv2.resize(crop, (180, 180))
    kp, des = cv2.SIFT_create(nfeatures=400).detectAndCompute(
        cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), None)
    if des is None:
        return []
    res = []
    for sid, (akp, ades) in avs.items():
        m = bf.knnMatch(des, ades, k=2)
        good = sum(1 for a, b in m if a.distance < 0.75 * b.distance)
        res.append((good, sid))
    res.sort(reverse=True)
    return [(int(n), int(sid), names.get(sid, "")) for n, sid in res[:topn]]


def _make_matcher(app_dir: Path):
    cv2, np, Image = _require_cv()
    sift = cv2.SIFT_create(nfeatures=400)
    avs = _load_avatar_feats(app_dir, sift)
    bf = cv2.BFMatcher()
    return cv2, np, avs, bf


def cmd_match(args) -> int:
    cv2, np, avs, bf = _make_matcher(Path(args.app_dir).expanduser())
    names = load_names(Path(args.app_dir).expanduser())
    img = cv2.imread(args.image)
    if img is None:
        print("无法读取图片:", args.image, file=sys.stderr)
        return 2
    for spec in args.circle:
        try:
            cx, cy, r = [int(float(x)) for x in spec.split(",")]
        except Exception:
            print("圆参数格式应为 cx,cy,r :", spec, file=sys.stderr)
            continue
        pad = int(r * 0.86)
        crop = img[max(0, cy - pad):cy + pad, max(0, cx - pad):cx + pad]
        top = _match_crop(cv2, bf, avs, crop, names)
        print(f"({cx},{cy},r={r}) -> " + " ; ".join(f"{sid}:{nm}({n})" for n, sid, nm in top))
    return 0


def cmd_icons(args) -> int:
    cv2, np, avs, bf = _make_matcher(Path(args.app_dir).expanduser())
    names = load_names(Path(args.app_dir).expanduser())
    img = cv2.imread(args.image)
    if img is None:
        print("无法读取图片:", args.image, file=sys.stderr)
        return 2
    h, w = img.shape[:2]
    scale = args.scale if args.scale else (0.4 if max(h, w) > 2000 else 0.8)
    sm = cv2.resize(img, (int(w * scale), int(h * scale)))
    gray = cv2.cvtColor(sm, cv2.COLOR_BGR2GRAY)
    gray = cv2.medianBlur(gray, 3)
    cs = cv2.HoughCircles(gray, cv2.HOUGH_GRADIENT, dp=1, minDist=args.min_dist,
                          param1=args.param1, param2=args.param2,
                          minRadius=args.min_radius, maxRadius=args.max_radius)
    pts = []
    if cs is not None:
        for x, y, r in cs[0]:
            x, y, r = x / scale, y / scale, r / scale
            pts.append((int(x), int(y), int(r)))
    if args.region:
        try:
            x0, y0, x1, y1 = [int(float(v)) for v in args.region.split(",")]
        except Exception:
            print("--region 格式应为 x0,y0,x1,y1", file=sys.stderr)
            return 2
        pts = [p for p in pts if x0 <= p[0] <= x1 and y0 <= p[1] <= y1]
    pts.sort(key=lambda p: (p[1], p[0]))
    out_dir = Path(args.out).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    ann = img.copy()
    tiles = []
    for i, (x, y, r) in enumerate(pts):
        pad = int(r * 0.86)
        crop = img[max(0, y - pad):y + pad, max(0, x - pad):x + pad]
        top = _match_crop(cv2, bf, avs, crop, names, topn=3)
        sid, score = (top[0][1], top[0][0]) if top else (0, 0)
        rows.append({"index": i, "x": x, "y": y, "r": r, "id": sid,
                     "name": names.get(sid, ""), "score": score,
                     "top": [{"id": t[1], "name": t[2], "score": t[0]} for t in top]})
        cv2.putText(ann, str(sid), (x - 45, y + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 3)
        cv2.putText(ann, str(i), (x - 10, y - r - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 0, 0), 2)
        t = cv2.resize(crop, (120, 120))
        cv2.putText(t, f"{i}:{sid}", (2, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 255), 1)
        tiles.append(t)
    (out_dir / "icon_matches.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    cv2.imwrite(str(out_dir / "annotated.jpg"), ann, [cv2.IMWRITE_JPEG_QUALITY, 80])
    if tiles:
        cols = 10
        while len(tiles) % cols:
            tiles.append(np.zeros((120, 120, 3), np.uint8))
        grid = np.vstack([np.hstack(tiles[k:k + cols]) for k in range(0, len(tiles), cols)])
        cv2.imwrite(str(out_dir / "icon_sheet.png"), grid)
    print(f"detected={len(rows)} -> {out_dir / 'icon_matches.json'}")
    low = [r for r in rows if r["score"] < 20]
    if low:
        print(f"低置信度 {len(low)} 个（请用 match 子命令或人工核对）：")
        for r in low[:20]:
            print(f"  #{r['index']} ({r['x']},{r['y']},r={r['r']}) -> {r['id']}:{r['name']} score={r['score']}")
    print("提示：重叠小图标可能漏检；用原图裁剪放大 + match 子命令补查。")
    return 0


# ---------------------------------------------------------------- validate

def cmd_validate(args) -> int:
    d = Path(args.app_dir).expanduser() if args.app_dir else find_app_dir()
    names = load_names(d) if d and is_app_dir(d) else {}
    doc = json.loads(Path(args.json).expanduser().read_text(encoding="utf-8"))
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(doc, dict):
        print("ERROR: 顶层必须是对象 {groups, active_gid, entries}")
        return 1
    groups = doc.get("groups")
    entries = doc.get("entries")
    if not isinstance(groups, list):
        errors.append("groups 必须是数组")
        groups = []
    if not isinstance(entries, list):
        errors.append("entries 必须是数组")
        entries = []
    gids = set()
    for g in groups:
        if not isinstance(g, dict) or not g.get("id"):
            errors.append(f"group 无效: {g!r}")
            continue
        gid = str(g["id"])
        if gid in gids:
            errors.append(f"group id 重复: {gid}")
        gids.add(gid)
        if not g.get("name"):
            warnings.append(f"group {gid} 缺少 name")
    if doc.get("active_gid") not in gids:
        errors.append(f"active_gid={doc.get('active_gid')!r} 不在 groups 中")

    def valid_id(x) -> bool:
        if not isinstance(x, int) or isinstance(x, bool) or x <= 0:
            return False
        if x in ONMYOJI_IDS:
            return True
        return (not names) or (x in names)

    def check_ids(field: str, vals, eid: str, allow_empty=False):
        if not isinstance(vals, list):
            errors.append(f"{eid}: {field} 必须是数组")
            return []
        if not vals and not allow_empty:
            errors.append(f"{eid}: {field} 为空")
        for x in vals:
            if not valid_id(x):
                errors.append(f"{eid}: {field} 含无效 id {x!r}")
        if len(set(vals)) != len(vals):
            errors.append(f"{eid}: {field} 含重复 id {vals}")
        return vals

    seen_eids = set()
    cat_counts_by_gid: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    entry_count_by_gid: dict[str, int] = defaultdict(int)
    for idx, e in enumerate(entries):
        eid = str(e.get("id") or f"entries[{idx}]")
        if not isinstance(e, dict):
            errors.append(f"entries[{idx}] 不是对象")
            continue
        if not e.get("id"):
            errors.append(f"entries[{idx}] 缺少 id")
        if eid in seen_eids:
            errors.append(f"entry id 重复: {eid}")
        seen_eids.add(eid)
        gid_str = str(e.get("gid"))
        if gid_str not in gids:
            errors.append(f"{eid}: gid={e.get('gid')!r} 不在 groups")
        else:
            entry_count_by_gid[gid_str] += 1
        own = check_ids("own", e.get("own"), eid)
        enemy = check_ids("enemy", e.get("enemy"), eid)
        check_ids("own_ban", e.get("own_ban", []), eid, allow_empty=True)
        check_ids("enemy_ban", e.get("enemy_ban", []), eid, allow_empty=True)
        for key, board in (("own_or", own), ("enemy_or", enemy)):
            for g in e.get(key, []) or []:
                if not isinstance(g, list) or len(g) < 2:
                    errors.append(f"{eid}: {key} 组 {g!r} 至少 2 项")
                    continue
                if len(set(g)) != len(g):
                    errors.append(f"{eid}: {key} 组 {g!r} 有重复")
                for x in g:
                    if not valid_id(x):
                        errors.append(f"{eid}: {key} 组 {g!r} 含无效 id {x!r}")
                if board and g[0] not in board:
                    errors.append(f"{eid}: {key} 组首 {g[0]} 不在主阵容 {board} 中")
        if len(enemy) < 2:
            warnings.append(f"{eid}: enemy 少于 2 个式神，匹配器 jaccard>=0.4 很难命中（建议至少 2-3 个）")
        note_str = str(e.get("note") or "").strip()
        if not note_str:
            warnings.append(f"{eid}: note 为空")
        else:
            segs = [s.strip() for s in re.split(r"\s*｜\s*|\s+\|\s+", note_str) if s.strip()]
            if len(segs) < 2:
                warnings.append(f"{eid}: note 缺少「分类｜…」前缀，客户端将无法归类筛选")
            else:
                cat = segs[0]
                if gid_str in gids:
                    cat_counts_by_gid[gid_str][cat] += 1
                if re.match(r"^\d+[、.．)）\s]", cat) or len(cat) > 16:
                    warnings.append(
                        f"{eid}: 分类前缀 {cat!r} 含编号或过长（建议 2~12 字简洁大类，编号与细项放入第二段）"
                    )

    print(f"groups={len(groups)} entries={len(entries)} app_dir={d}")
    for g in groups:
        if not isinstance(g, dict) or not g.get("id"):
            continue
        gid_str = str(g["id"])
        total_g = entry_count_by_gid.get(gid_str, 0)
        cats = cat_counts_by_gid.get(gid_str, {})
        if cats:
            sorted_cats = sorted(cats.items(), key=lambda kv: (-kv[1], kv[0]))
            summary = ", ".join(f"{k}({v})" for k, v in sorted_cats)
            print(f"categories[{gid_str}]: {summary}")
        else:
            print(f"categories[{gid_str}]: (无)")
        reusable = [k for k, v in cats.items() if v >= 2]
        if total_g >= 6 and len(reusable) < 2:
            warnings.append(
                f"group {gid_str}: 共 {total_g} 条但仅 {len(reusable)} 个可复用分类（≥2条），"
                "客户端将难以聚合分类筛选，建议按对方ban分支或敌方大体系归并首段分类"
            )
    for w in warnings:
        print("WARN:", w)
    for er in errors:
        print("ERROR:", er)
    if errors:
        print(f"FAILED: {len(errors)} errors, {len(warnings)} warnings")
        return 1
    print(f"OK: {len(entries)} entries, {len(warnings)} warnings")
    return 0


# ---------------------------------------------------------------- cli

def main() -> int:
    ap = argparse.ArgumentParser(description="斗技助手导图生成辅助工具")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("locate", help="查找斗技助手安装目录")
    p.add_argument("--root", action="append", help="额外候选目录（可重复）")
    p.set_defaults(func=cmd_locate)

    p = sub.add_parser("info", help="查看式神名库 / id 查名")
    p.add_argument("--app-dir")
    p.add_argument("--ids", help="逗号分隔 id，如 596,573,592")
    p.add_argument("--grep", help="名称包含关键字")
    p.set_defaults(func=cmd_info)

    p = sub.add_parser("extract", help="提取文字攻略文本；PDF 无文本时自动渲染为 PNG")
    p.add_argument("--input", required=True, help="PDF/DOCX/TXT/MD 路径")
    p.add_argument("--render", action="store_true", help="PDF 无论有无文本都渲染页面 PNG")
    p.add_argument("--render-dir", help="PNG 输出目录（缺省 <PDF所在目录>/<文件名>_pages）")
    p.add_argument("--max-side", type=int, default=2000, help="渲染图最长边像素（默认 2000）")
    p.set_defaults(func=cmd_extract)

    p = sub.add_parser("sheet", help="生成带 id 标注的头像对照表")
    p.add_argument("--app-dir")
    p.add_argument("--ids", help="逗号分隔 id；缺省全部")
    p.add_argument("--out", help="输出目录（缺省当前目录）")
    p.add_argument("--size", type=int, default=140)
    p.add_argument("--cols", type=int, default=8)
    p.set_defaults(func=cmd_sheet)

    p = sub.add_parser("icons", help="自动检测攻略图圆形头像并匹配式神 id")
    p.add_argument("--image", required=True)
    p.add_argument("--app-dir", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--scale", type=float, default=0.0)
    p.add_argument("--min-dist", type=float, default=45)
    p.add_argument("--param1", type=float, default=80)
    p.add_argument("--param2", type=float, default=24)
    p.add_argument("--min-radius", type=int, default=25)
    p.add_argument("--max-radius", type=int, default=42)
    p.add_argument("--region", help="只保留该区域内的圆心 x0,y0,x1,y1（排除标题/背景误检）")
    p.set_defaults(func=cmd_icons)

    p = sub.add_parser("match", help="手工匹配指定圆形头像")
    p.add_argument("--image", required=True)
    p.add_argument("--app-dir", required=True)
    p.add_argument("--circle", action="append", required=True, help="cx,cy,r（可重复）")
    p.set_defaults(func=cmd_match)

    p = sub.add_parser("validate", help="校验导图 JSON")
    p.add_argument("--json", required=True)
    p.add_argument("--app-dir")
    p.set_defaults(func=cmd_validate)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
