# notebook-maple

用于 `pillowmd.LoadMarkdownStyles()` 的仿真笔记本样式。它把 Markdown 渲染成一页干净的浅米色横线笔记纸，带红色边距线、左侧装订孔、细纸张阴影和偏工作笔记的排版节奏。

## 风格特点

- 适合普通聊天记录、说明文档、教程、清单、代码解释和长文本回复。
- 背景是低饱和浅纸色，不使用默认深蓝底，整体更清爽。
- 正文、标题、表格和代码块都优先保证清晰度，避免花纹干扰阅读。
- 代码块使用深色底，和正文纸张形成明显层级。
- 横线和装订孔只作为轻装饰，目标是像真实课堂/会议笔记而不是花哨主题。

## 字体和 Emoji

正文、标题和代码使用 OPPOSans，备用字体为 DejaVu Sans Mono。内置主题通过 `setting.yml` 中的 `emojiAtlas: emoji` 启用 [Noto Color Emoji 离线图集](emoji/README.md)。Pillowmd 按需读取图集；缺少资源或未收录对应序列时，仍用原字体绘制。

## 使用方式

在 AstrBot 的「文转图片」中，将「Pillowmd 样式目录」设为默认值 `data/plugins/astrbot_plugin_outputpro/t2i_style`。请填写目录，而不是 `setting.yml` 文件路径。

若想在自定义主题中启用彩色 Emoji，请将本主题的整个 `emoji/` 目录（含授权文件）复制到自定义主题目录，并在该主题的 `setting.yml` 中加入：

```yaml
emojiAtlas: emoji
```

使用插件依赖中指定的 `pillowmd[color-emoji]` 版本。未配置 `emojiAtlas` 的主题继续使用原有字体。
