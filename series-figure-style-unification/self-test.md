# G01 Skill 验证记录（2026-12-08）

## 验证方式

自备两图系列样例：fig1（反应器+传感器）、fig2（反应器+阀门+传感器），共享 style_config.json（色板/字体/几何 token）与 asset_mapping.json（对象→规范素材），两图均以 SVG `<symbol>`+`<use data-object/data-asset>` 生成，标签与节点数按 inventory 冻结。用 `verify_series.py` 程序化核查。

## 结果

- 干净样例：all_pass=true（色板、字体、素材对应、标签逐字、节点数五项全过）
- 注入违规测试：把 fig2 传感器颜色改成色板外 #00ff00 后，校验器正确报 palette violations=['#00ff00'] 且 all_pass=false；改回后恢复全过

## 验证中真实发现并修复的问题

校验器首跑误报字体违规：SVG 中 font-family="DejaVu Sans, sans-serif" 被整串捕获。修复：按逗号拆分字体栈逐个比对。修复后干净样例全过、注入违规仍能抓出。

## 限制

- 样例为示意级 SVG，未覆盖位图素材（PNG 参考图）的风格迁移
- 校验器核查 token 合规与内容保真，不判断美学质量；生图模型路径的视觉一致性仍需人工/模型评审
- 标签核查为逐字文本匹配，未做位置/遮挡检查
