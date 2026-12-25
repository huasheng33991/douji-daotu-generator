# douji-daotu-generator

给已安装「斗技助手」的玩家用的 skill：把斗技攻略转成斗技助手「对局导图」可导入的 JSON。支持：

- 图片版：长图/截图/海报（式神圆形头像 + 对方 ban 分支 + 备注）
- 文字版：PDF / DOCX / TXT / MD / 思维导图 XMind 导出图（阵容用 `神平毗凤孔/连` 等简称书写）

## 安装

把整个 `douji-daotu-generator` 文件夹复制到你的 Agent skill 目录，例如：

- ZCode / Claude 系：`~/.zcode/skills/` 或 `~/.claude/skills/`
- 其他支持 Agent Skills 的客户端：其 skills 目录

然后重启/刷新 skill 列表即可。

或者直接将本项目链接复制下来发个agent，告诉他：使用。

## 依赖

- Python 3
- 自动识别头像时：`pip install opencv-python numpy pillow`
- 只做校验/定位时：仅需 Python 标准库

## 使用示例

直接对 Agent 说：

> 根据这张攻略图生成导图 json：`C:/Users/me/Desktop/guide.jpg`
> 斗技助手装在 `D:/others/斗技助手`

Agent 会：
1. 自动定位斗技助手安装目录（读取 `shishen.json` 和头像库）；
2. 读图拆解「对方banX」分支、我方阵容、备选位与备注；
3. 用头像或简称匹配出准确式神 id，并按 `分类｜子项｜要点` 规范生成导图 JSON；
4. 校验结构、id 与分类分布后给出文件路径与导入步骤（对局导图 → 导入/导出 ▾ → 导入导图（新建分组），导入后自动生效）。

## 工具

`scripts/daotu_tool.py` 可单独使用：

```bash
python scripts/daotu_tool.py locate
python scripts/daotu_tool.py extract --input guide.pdf --render-dir work
python scripts/daotu_tool.py icons --image guide.jpg --app-dir "D:/others/斗技助手" --out work --region 0,1250,3695,6074
python scripts/daotu_tool.py match --image guide.jpg --app-dir "D:/others/斗技助手" --circle 526,1401,88
python scripts/daotu_tool.py sheet --app-dir "D:/others/斗技助手" --ids 596,573,592 --out work
python scripts/daotu_tool.py validate --json guide_daotu.json --app-dir "D:/others/斗技助手"
```

文字版/思维导图 PDF 若无可提取文本，`extract` 会自动把页面渲染成 PNG（`RENDERED_PAGES=...`），Agent 再视觉读取并按 `references/text_guide_parsing.md` 解析树结构。
