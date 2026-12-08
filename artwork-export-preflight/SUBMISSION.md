# SUBMISSION.md — 规范导出与文件检查

## 好任务

本 Skill 面向科研图稿的规范导出与交付前检查：图在作图软件里预览正常，导出后却可能边缘裁切、特殊符号缺失、尺寸/分辨率/颜色模式/字体/线宽不合规，甚至文件打不开。

- 适用对象与场景：已有作图脚本（make_figure() 返回 matplotlib Figure）+ 技术要求 JSON（文件名、格式 TIFF/PDF/EPS、物理尺寸、分辨率、颜色模式、压缩、字体、透明度、线宽、文件大小上限）的导出任务。
- 期望产出：按 file_name 命名的真实导出文件 + preflight.json（每项 required/measured/pass 与 all_pass 汇总）+ result.json。
- 明确不处理：新增科学数据分析、重新设计科研内容、声称未实测的外部软件兼容性、用改 dpi 标签或插值放大冒充原生高分辨率。
- 为什么值得做：期刊交付的返工大多出在导出环节；把「按规范导出—读回真实文件逐项实测—失败修导出而非修报告」做成固定流程，能让每份交付自带可信的预检证据。

## 好作品

- 入口：`SKILL.md`（name: artwork-export-preflight）；`export_artwork.py` 为随包脚本（调用方式 export_artwork.py <要求.json> <作图脚本.py> <输出目录>）；`self-test.md` 记录真实验证。
- 核心流程：读要求 → 应用到图（物理尺寸、字体、最小线宽抬升）→ 分格式导出（TIFF：PIL 压缩映射+色彩模式在像素层落实+dpi 标签；PDF：pdf.fonttype=42 嵌入 TrueType 并保留矢量；EPS：PostScript 后端并记录透明度限制）→ 读回真实文件实测（TIFF 像素/dpi/模式/压缩标签，PDF MediaBox 与字体程序，EPS BoundingBox）→ preflight.json 逐项判定（像素 ±2、dpi ±1、物理尺寸 ±1mm 容差）→ 失败修导出重测（最多 3 轮）→ result.json。
- 判断规则：实测值只能来自导出文件本身；测不了的项记 null 并判不通过，绝不猜测；all_pass 为假时如实交付并点名失败项。
- 复用：换案例只换要求 JSON 与作图脚本，脚本与流程不变；新格式按同一「导出—读回—判定」骨架扩展测量函数。

## 好效果

实际验证（见 `self-test.md`）：自备样例图（含特殊字符与 0.5pt 细线）在 TIFF/PDF/EPS 三种要求下运行，修复后三格式 all_pass=true。验证中预检真实抓到两个失败并已在导出环节修复：TIFF 导出为 RGBA（修复为白底压平 RGB）、PDF 字体未嵌入（修复为 pdf.fonttype=42）。

已知限制：PDF/EPS 字体检查为「嵌入字体程序存在」级别，未逐字形核对；CMYK 走通道转换未做 ICC 管理；未在外部软件实测兼容性。平台案例表现以评测为准，本说明不声称基准分数。
