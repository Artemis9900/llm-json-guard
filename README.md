# llm-json-guard

修复 LLM 输出的畸形 JSON，并提供可 pip 安装的小型 Python 库与 CLI。核心逻辑为纯函数，不访问网络。

## 功能

- 可单独作为库导入：`repair_and_validate`、`repair_json`、`validate_json`、`repair_json_with_trace` 等。
- 修复步骤：
  1. 提取 Markdown 代码围栏内容或从前后说明文字中提取首个 JSON 对象/数组；
  2. 删除字符串外的 `//` 与 `/* ... */` 注释；
  3. 将字符串外的 Python `True`/`False`/`None` 转为 JSON 的 `true`/`false`/`null`；
  4. 删除 `}`/`]` 前的尾逗号；
  5. 修复错配的闭合括号、补齐缺失闭合括号；
  6. 补齐未闭合字符串（含尾部反斜杠场景）。
- 严格校验 JSON，拒绝非标准 `NaN`/`Infinity`；支持检查必需顶层字段。
- CLI 支持文件或 `-`（stdin），支持 stdout 或写文件。
- `check` 输出修复步骤、错误信息与解析后的数据摘要。

## 安装

```bash
python -m pip install .
# 开发与测试
python -m pip install -e ".[dev]"
```

依赖上界：`click>=8.1,<9`。安装后命令为 `llm-json-guard`，也可以使用 `python -m llm_json_guard`。

库用法：

```python
from llm_json_guard import repair_and_validate

result = repair_and_validate('```json\n{"title": "x",}\n```', ["title"])
assert result["ok"] is True
assert result["data"] == {"title": "x"}
```

## 使用示例（真实运行输出）

`examples/input/llm-output.txt` 包含说明文字、代码围栏、注释、Python `True` 和尾逗号。

```bash
python -m llm_json_guard repair --file examples/input/llm-output.txt --output examples/out/fixed.json
```

```text
已写入 examples\out\fixed.json
```

```bash
python -m llm_json_guard validate --file examples/out/fixed.json --required title,items
```

```text
JSON 校验通过
```

诊断输出：

```bash
python -m llm_json_guard check --file examples/input/llm-output.txt --required title,items
```

```json
{
  "ok": true,
  "repaired": "{\n  \n  \"title\": \"发布报告\",\n  \"published\": true,\n  \"items\": [\"测试\", \"文档\"]\n}",
  "errors": [],
  "data": {
    "title": "发布报告",
    "published": true,
    "items": [
      "测试",
      "文档"
    ]
  },
  "changes": [
    "code-fence",
    "comments",
    "python-literals",
    "trailing-commas"
  ]
}
```

## 与上游项目的关系

本仓库是独立重写，不是上游官方仓库，未复制上游源码。上游许可证为 MIT，版权归原作者所有：

- [ndcorder/outputguard](https://github.com/ndcorder/outputguard)（MIT）

本实现的 MIT 许可证见 [LICENSE](LICENSE)。

## 限制说明

- 不是 JSON Schema 校验器；`--required` 只检查顶层对象字段是否存在。
- 不支持单引号字符串、未加引号的对象键、多行裸字符串、JS 模板字符串或任意语法错误；这些输入会保持无效并返回错误。
- 只提取首个 JSON 值；后续内容不会合并。
- 严格校验拒绝 `NaN`、`Infinity` 等非标准常量。
- 不调用 LLM，也不自动构造重试提示。

## 开发与测试

```bash
python -m pytest -q
```

实测结果：`27 passed`。
