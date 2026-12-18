# VS Code Code Runner 本地环境配置

先用 VS Code 打开项目根目录，并建立支持 Tk 的项目 Python 环境。不要只打开某个文件，否则工作区路径可能无法按预期解析。

## macOS 使用 .venv

在项目根目录本机新建 `.vscode/settings.json`：

```json
{
  "python.defaultInterpreterPath": "${workspaceFolder}/.venv/bin/python",
  "python.terminal.activateEnvironment": true,
  "code-runner.executorMap": {
    "python": "\"$workspaceRoot/.venv/bin/python\" -u $fullFileName"
  },
  "code-runner.fileDirectoryAsCwd": true,
  "code-runner.ignoreSelection": true,
  "code-runner.runInTerminal": false,
  "code-runner.clearPreviousOutput": true
}
```

打开根目录 `snap-to-slide.py`，点击 Run Code，先出现桌面启动窗口。Code Runner 输出中的命令应同时包含项目 `.venv/bin/python` 和入口文件。

`$fullFileName` 由 Code Runner 展开并处理引号，应保留该占位符。设置 `ignoreSelection` 可避免误运行选中的代码片段；独立进程模式可避免复用停留在 Python `>>>` 的终端。

## 使用 Conda 前缀环境

如果按 `environment.yml` 创建了 `.conda`，解释器和执行器应同时改为：

```json
{
  "python.defaultInterpreterPath": "${workspaceFolder}/.conda/bin/python",
  "code-runner.executorMap": {
    "python": "conda run --no-capture-output --prefix \"$workspaceRoot/.conda\" python -u $fullFileName"
  }
}
```

其余 Code Runner 配置保持一致。Windows / Linux 应按照本机解释器路径和 shell 配置，不直接复用 macOS 的路径。

## 配置未生效

1. 执行 VS Code 的 `Developer: Reload Window`。
2. 检查 Code Runner 输出的实际命令，确认使用项目环境。
3. 若 Python 扩展曾选过其他解释器，使用 `Python: Select Interpreter` 选择项目环境；Code Runner 的运行命令由 `executorMap` 独立指定。
4. 缺少 Tk 时，重建包含 Tk 的 Conda 环境，或使用 `--headless` 后台模式。

`.vscode/` 是本机配置，已在 `.gitignore` 中忽略，不推送到 GitHub；新机器应参考本文重新创建。
