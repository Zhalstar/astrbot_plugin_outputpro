# 彩色 Emoji 资源

内置笔记本主题在 `pillowmd==0.7.3` 时使用本目录的离线 Noto Color Emoji 图集。键帽、肤色、旗帜和家庭等组合按完整序列匹配。渲染只读取命中序列所在的 WebP 分片，图集未收录的序列保留原文。自定义样板、其他渲染器版本和资源缺失时均由样板原生渲染原文。

图集来自 [Noto Color Emoji 2D](https://github.com/googlefonts/noto-emoji/blob/e20cbc2bbec1926686be9f9bee7d1d2cfa1fea0e/2D/fonts/NotoColorEmoji.ttf)。资源经缩放、排版并重新编码为 WebP，使用 SIL Open Font License 1.1。见 [OFL.txt](OFL.txt)。

运行时至少需要 `emoji==2.15.0`。重新生成图集时使用 `emoji==2.15.0`、Pillow 和 fontTools。

```shell
python tools/build_emoji_atlas.py /path/to/NotoColorEmoji.ttf t2i_style/emoji
```
