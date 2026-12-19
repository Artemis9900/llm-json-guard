# 改造说明：llm-json-guard

## 改造目标

把原始 `outputguard` 独立实现打包为可 pip 安装的库 + CLI，并增强对真实 LLM 畸形 JSON 的修复能力与诊断输出。

## 新增与改动

1. 包名改为 `llm-json-guard` / `llm_json_guard`，提供 `[project.scripts]` 入口。
2. 增强修复管线：
   - 支持代码围栏、前后说明文字与首个对象/数组提取；
   - 删除字符串外注释；
   - 转换 Python `True`/`False`/`None`；
   - 处理尾逗号、缺失闭合括号、错配闭合括号、未闭合字符串与尾部反斜杠。
3. 新增 `repair_json_with_trace`，输出实际生效的修复步骤列表。
4. `repair_and_validate` 增加 `changes` 字段，严格拒绝 `NaN`/`Infinity`，并在失败时不返回伪造数据。
5. `repair` 命令在修复后仍无效时返回非零，不写出损坏文件。
6. CLI 支持从 stdin 读取，输出文件自动创建父目录。
7. `__init__.py` 导出库 API 但不导入 `cli`，消除模块入口 RuntimeWarning。
8. `pyproject.toml` 为 `click` 增加依赖上界，并提供 `dev` 可选依赖。

## 未做/限制

- 不做 JSON Schema 校验。
- 不修复单引号、裸键、模板字符串等非 JSON 语法。
- 不包含联网重试或提示词模板生成。

## 验证

- `python -m pytest -q`：27 个测试通过。
- 真实 CLI 示例：把包含代码围栏、注释、`True` 和尾逗号的 LLM 输出修复为合法 JSON，并通过必需字段校验。
