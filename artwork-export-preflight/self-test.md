# S06 Skill 验证记录（2026-12-08）

## 验证方式

自备样例：matplotlib 样例图（sin/cos 双曲线，含 α/β 特殊字符标题、0.5pt 细线）+ 三份要求 JSON，运行 `export_artwork.py` 后读回真实文件核对。

## 结果（修复后三格式全过）

- TIFF（85×60mm、300dpi、RGB、LZW、最小线宽 0.75pt、上限 5120KB）：实测 1003×708px、dpi 300、RGB、LZW、88.5KB，all_pass=true
- PDF（170×120mm）：实测 MediaBox 170.0×120.0mm、字体已嵌入（FontFile 存在）、all_pass=true
- EPS（85×60mm）：BoundingBox 换算尺寸通过、all_pass=true（PostScript 后端不支持透明度，脚本已记录该限制）

## 验证中真实发现并修复的失败

1. TIFF 首跑 color_mode 失败：matplotlib 导出为 RGBA。修复：rgb 且不透明时在白底上压平为 RGB 后重写。
2. PDF 首跑 fonts_embedded 失败：默认 Type3 字体无 FontFile。修复：设置 pdf.fonttype=42 嵌入 TrueType 子集。

两次失败均由预检读回真实文件发现，修复在导出环节完成、报告未作任何数值修饰。

## 限制

- PDF/EPS 的字体检查为「嵌入字体程序存在」级别，未逐字体核对字形完整性
- 未在 Illustrator 等外部软件中实测兼容性，报告不作此声称
- CMYK 转换走 PIL 通道转换，未做 ICC 色彩管理
