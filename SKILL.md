---
name: douji-daotu-generator
description: 把斗技攻略转换成「斗技助手」可直接导入的对局导图 JSON，支持图片版（长图/截图/海报，式神头像矩阵 + 对方 ban 分支）和文字版（文字攻略/思维导图 XMind 导出的 PDF/Word/TXT，阵容用 神平毗凤孔/连 等简称书写）。Whenever the user says 生成导图、做导图、导图json、攻略图转导图、文字版攻略转导图、思维导图生成导图、PDF攻略生成导图、阵容图生成导图、把这张斗技攻略导入斗技助手、对局导图制作, or sends any 阴阳师/斗技攻略 (image, PDF, mindmap, text, docx) wanting daotu JSON, you MUST use this skill even if the format is not explained in detail. Works with a locally installed 斗技助手 (uses its shishen.json and avatars/shishen for accurate id mapping).
metadata:
  version: "1.2.0"
---

# 斗技助手导图 JSON 生成

把攻略转换为斗技助手「对局导图」可导入的 JSON。支持两类输入：

- **图片版（图标矩阵）**：式神头像 + `对方banX` 分支 + 简短文字备注。难点是头像 → 式神 id（用安装目录头像库做 SIFT 匹配）。
- **文字版 / 思维导图**：PDF / DOCX / TXT / MD / XMind 导出图，阵容写作 `神平毗凤孔/连`、`思祸石阎琴/蛇/咲耶` 等简称。难点是简称 → id 的拆词、`/` 备选与树层级（读 [references/text_guide_parsing.md](references/text_guide_parsing.md)）。

也为混合型（少量图标 + 大量文字）提供组合流程，并给出可直接执行的校验脚本。

## 边界

- 只写工作目录/用户指定路径下的输出文件；**未经明确同意不要改安装目录里的 `daotu.json`**（让用户通过界面「导入」更安全）。如果用户明确要求直接写入安装目录，先备份 `daotu.json` 再写。
- 不执行打包、不修改安装目录程序文件。
- 不确定的式神 id 或敌方简称必须标注，不要凭印象编造。

## 1. 找到斗技助手安装目录

运行：

```bash
python scripts/daotu_tool.py locate
```

- 找到后输出 `APP_DIR`，并检查 `shishen.json` 与 `avatars/shishen/` 存在。
- 找不到就询问用户的安装路径，或传 `--root <目录>` / 设环境变量 `YYS_APP_DIR`。
- 可用 `info --app-dir <APP_DIR> --ids 596,573 --grep 神无月` 查 id/名称；头像表用 `sheet --app-dir <APP_DIR> --ids 596,573,592 --out <dir>` 生成。

## 2. 识别输入类型并拆解内容

### A. 图片版（头像矩阵 / 长截图 / 海报）

攻略图常常是 3000×6000 级别的长图，直接看会糊。先用 Pillow 按左右栏/上下段切成多张局部图放大阅读，再逐段转录：

1. **版头**：标题、作者、日期、我方固定 ban（如 `BAN离` → `own_ban=[330]`）。
2. **分区标题**：`对方banX` / `对方banX/Y` → 该分支条目的 `enemy_ban`（X 的 id，组合写多个）。
3. **每一行**：
   - 左侧标签 `打XX`：敌方阵容/体系简称；
   - 中间主头像序列：我方阵容 `own`；
   - 右侧大括号/重叠小头像：备选位（`own_or` 或独立条目）；
   - 头像下的小字：御魂（出世螺/共潜/蚌精…）、速度线（215速以上）、换位（可以换面）、克制提示；
   - `原文:` 文字按图上原文记录，不要漏。
4. **右下/底部补充**：通常是 4~5 行补充打法，可拆成独立「补充」条目或并入对应条目 note。

图上文字如果是简称（`禅吞凤`、`神龙平`、`思祸` 等），意思要与术语表对照；术语表见 [references/glossary.md](references/glossary.md)，表里没有的按名库/上下文推。

### B. 文字版 / 思维导图（PDF、DOCX、TXT、MD、XMind 导出图）

先抽文本：

```bash
python scripts/daotu_tool.py extract --input <攻略.pdf|docx|txt|md> --render-dir <工作目录>
```

- 输出文本 → 按 [references/text_guide_parsing.md](references/text_guide_parsing.md) 解析树/段落。
- 输出 `[[PDF 无可提取文本…]]` + `RENDERED_PAGES=...` → PDF 是图片/思维导图导出图，读渲染出的 PNG（大图继续按区域裁剪放大）。
- 文字版不需要跑 `icons` 头像匹配；直接把简称拆词成 id（用 [references/glossary.md](references/glossary.md) + `info --grep/--ids` 校验，最长匹配，`sp06/sp日和坊/sp岳` 等整体优先）。
- 树层级：根=标题/固定 ban；一级=`对方banX`→`enemy_ban`；二级=敌方体系/阵容→`enemy`/`enemy_or`；叶子=我方阵容简称→`own`/`own_or`；红框旁注/括号提醒进 `note`。
- `/` 多选手 → 备选组（组首=主阵容被替换位）；`x`/`+1`/`任意` 占位符不写 id 但保留在 note；不认识的简称查名库或标 `[待确认]` 问用户，不臆造。

### C. 混合型

少量图标 + 大量文字时：先按文字版解析简称 → 只有文本没写名字的图标才用 `icons`/`match` 匹配并填入 id。

## 3. 头像 → 式神 id（仅图片版 / 混合型的图标部分；文字版跳过）

依赖：`pip install opencv-python numpy pillow`（缺库时脚本会提示）。

```bash
python scripts/daotu_tool.py icons \
  --image <攻略图> --app-dir <APP_DIR> --out <工作目录> \
  --region x0,y0,x1,y1
```

- `--region` 用于排除标题/背景误检（把版头以下区域传进来，例如 3695×6074 长图用 `0,1250,3695,6074`）。默认检测参数适用于大头像行；若检测为空或偏少，调整 `--scale/--min-radius/--max-radius/--param2/--min-dist`（先用 `icons` 默认值试，再看 `icon_matches.json`）。
- 输出：
  - `icon_matches.json`：每个检测圆的 `(x,y,r)` 与 top3 匹配 id/分数；
  - `annotated.jpg`：原图叠加 id 标注，先看它；
  - `icon_sheet.png`：所有圆的缩略索引图。
- **低置信度（score < 20）或重叠漏检的小图标**：
  - 用 Pillow 从原图裁剪放大该区域，人工看；
  - 用 `match --image <图> --app-dir <APP_DIR> --circle cx,cy,r` 补匹配；
  - 用 `sheet --ids ...` 生成候选头像对照表目视确认。
- `SIFT` 匹配分数通常 >60 很可靠；20~40 需目视确认；<20 基本是误检圆（文字/装饰）。同一图标在华丽的圆形描边+叠图下仍可能被遮挡，务必对照 `annotated.jpg` 确认主阵容顺序。

## 4. 生成导图 JSON

严格按照 [references/daotu_format.md](references/daotu_format.md)：

- 一个分组：`{"groups":[{"id":"g-<slug>","name":"<攻略名+日期>","created_at":<epoch>}],"active_gid":"g-<slug>","entries":[...]}`。
- 每条 entry：`id, gid, created_at, own, enemy, own_or, enemy_or, own_ban, enemy_ban, note`。
- `own`：主阵容 5 个 id（顺序按图）。
- 备选：`own_or`/`enemy_or` 为「数组套数组」，**组首必须是主阵容里的那个 id**，例如主队含镰鼬 261，可换面灵气 311 → `[[261,311]]`；每个备选组固定替换一手。
- `enemy`：**不能为空且最好 ≥2 个 id**，否则匹配器（jaccard 阈值 0.4）永远命不中。按 `打XX` 简称还原敌方核心；简称模糊（如「有小狗」「言和肉队」）时放核心 id 并在 note/回复中注明是推断。
- `own_ban`：版头写明固定 ban 才填，否则 `[]`。
- `enemy_ban`：`对方banX` 分支 → X 的 id；`ban封/熊` 这种写多个 `[575,578]`；没有分支时 `[]`。
- `note`：统一采用 **三段式结构** `<分类>｜<子项/敌方简称>｜<打法/御魂/速度要点>`（全角 `｜` 分隔），前端「对局导图」会自动将首段渲染为顶部一键分类筛选胶囊与卡片主题标签、第二段渲染为卡片小标题、其余渲染为结构化备注，同时保持实时推荐命中可读：
  - **第 1 段 `<分类>`（必填，2~12 字，可复用，禁止带 `1、` / `2.` 序号或长括号说明）**：
    - **有「对方 ban 分支」的攻略**（图片/思维导图）：统一写简洁分支名，如 `对方ban阎魔`、`对方ban平`、`对方ban禅/吞`（同分支所有条目字面完全一致）；
    - **无「对方 ban 分支」的攻略**（名士以下/小赛季/视频文字攻略）：按**敌方大体系**归并到 3~10 个可复用大类，如 `对抗挖土`、`对抗离封`、`对抗禅吞`、`对抗祸思`、`对抗火山`、`对抗坐地`、`神龙平内战`、`对抗象狐`、`对抗冲浪`、`对方ban核心`、`补充对策` 等；
  - **第 2 段 `<子项>`（推荐，≤ 28 字）**：写具体小变阵或原攻略编号（如 `敌·神卑`、`1. 离封阎`、`思祸琴修挖土`）；
  - **第 3 段 `<要点>`**：保留原图/原文简称、打法/御魂/速度要点、阴阳师和原文，**默认不要自行展开成「神无月+龙珏+…」的阵容全名翻译**（用户明确偏好）。例如：
    - 图片（有 ban 分支）：`对方ban阎魔｜敌·神卑｜备注：鲸汐千姬带出世螺。原文：打神卑（出世螺）`
    - 文字（有 ban 分支）：`对方ban禅/吞｜敌·离封x阎猫川｜我·神平毗凤孔/连。原文：神平毗凤孔/连`
    - 无 ban 分支攻略：`对抗挖土｜1. 神卑/因卑茶挖土｜阴阳师带藤原；五手市加美/SP星熊/SP彼岸花。`
  若用户要求加翻译再加。
- 同一行的多个备选组合如果跨越两个位置且图上成对出现，可拆成多条 entry，比笛卡尔积更忠实。
- 补充区文字若给出完整阵容，单独生成「补充｜…」条目；若只是要点，并入相关条目 note。

写一个临时 Python 生成脚本到工作目录，用 json 模块输出（`ensure_ascii=False, indent=1`），不要手拼 JSON。

## 5. 校验与交付

```bash
python scripts/daotu_tool.py validate --json <输出.json> --app-dir <APP_DIR>
```

必须 `OK` 且无 ERROR；关注 WARN（尤其 `enemy 少于 2 个` 与分类归并提醒）。然后：

1. 输出文件默认放用户指定目录，否则 `<当前目录>/<攻略标题>_<YYYYMMDD>.json`。
2. 回复用户：文件路径、分组名、条目数、分类分布（可复用 `validate` 输出）、分支覆盖范围、任何推断/存疑的 id，以及导入步骤：
   `斗技助手 → 对局导图 → 导入/导出 ▾ → 导入导图（新建分组）`（导入后会自动新建分组并设为生效；旧版客户端请手动点击「设为生效」）。
3. 不要把输出写进安装目录的 `daotu.json`（除非用户明确要求）。

## 自带工具速查

| 命令 | 用途 | 依赖 |
|---|---|---|
| `scripts/daotu_tool.py locate` | 定位安装目录 | 标准库 |
| `extract --input` | 抽文字版攻略文本；PDF 无文本时渲染 PNG | 标准库 / PyMuPDF（可选） |
| `info --ids/--grep` | 查 id / 名称 | 标准库 |
| `sheet --ids --out` | 生成头像对照表 | Pillow |
| `icons --image --out --region` | 自动检测圆头像+SIFT匹配 | cv2/numpy/Pillow |
| `match --circle cx,cy,r` | 手工匹配单个头像 | cv2/numpy/Pillow |
| `validate --json` | 校验导图 JSON | 标准库 |
