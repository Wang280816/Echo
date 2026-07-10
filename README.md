# Echo

`echo` 是一个面向代码仓库的轻量本地 coding agent。它直接跑在终端里，先看当前工作区，再用一组受约束的工具去读文件、改文件、跑命令，并把会话状态保存在本地 `.echo/` 目录里。

它更像一个能在仓库里持续工作的命令行助手，不是纯聊天窗口。你可以拿它做代码排查、测试修复、仓库分析，或者让它在当前项目里执行一次性的工程任务。

## 适合做什么

- 在本地仓库里排查测试失败
- 读取当前代码结构并给出修改建议
- 基于现有文件做小步迭代，而不是脱离仓库空想
- 在会话中保留上下文，支持继续上一次工作

## 主要特性

- 项目名是 `echo`
- CLI 命令是 `echo`
- Python 包和模块入口是 `echo` / `python -m echo`
- 会话保存在 `.echo/sessions/`
- 每次运行的工件保存在 `.echo/runs/<run_id>/`
- 支持四类模型后端：
  - Ollama
  - OpenAI 兼容 Responses API
  - DeepSeek / OpenAI 兼容 Chat Completions API
  - Anthropic 兼容 Messages API

## 使用截图

CLI 帮助信息：

![echo help](assets/screenshots/echo-help.png)

启动界面：

![echo start](assets/screenshots/echo-start.png)

REPL 内置命令与会话路径：

![echo repl](assets/screenshots/echo-repl.png)

## 安装

需要 Python 3.10+。

如果你用 `uv`，直接安装依赖：

```bash
uv sync
```

如果你已经在自己的 Python 环境里工作，也可以直接装成可编辑模式：

```bash
pip install -e .
```

## 快速开始

在当前仓库里启动交互模式：

```bash
uv run echo
```

指定另一个工作目录：

```bash
uv run echo --cwd /path/to/repo
```

直接跑一次性任务：

```bash
uv run echo "inspect the test failures and propose a fix"
```

如果当前环境已经安装过包，也可以直接这样启动：

```bash
python -m echo
python -m echo --provider deepseek
python -m echo --provider openai
```

指定另一个工作目录：

```bash
python -m echo --provider deepseek --cwd /path/to/repo
```

### Windows PowerShell + `.env`

在 Windows 下，推荐把模型配置写到项目根目录的 `.env` 文件里，避免每次打开终端都重新输入 API Key。

示例：

```env
OPENAI_API_KEY=your-api-key
OPENAI_API_BASE=https://dashscope.aliyuncs.com/compatible-mode/v1
OPENAI_MODEL=qwen3.5-plus
```

然后在 PowerShell 里启动：

```powershell
.\.venv\Scripts\Activate.ps1
python -m echo --provider openai
```

说明：

- 程序启动时会自动读取当前工作目录下的 `.env`
- 已经存在的系统环境变量优先级更高，不会被 `.env` 覆盖
- `.env` 已加入 `.gitignore`，不建议把真实密钥提交到仓库

## 模型后端

### Ollama

```bash
ollama serve
ollama pull qwen3.5:4b
uv run echo --provider ollama --model qwen3.5:4b
```

### OpenAI 兼容接口

```bash
export OPENAI_API_BASE="https://your-api.example/v1"
export OPENAI_API_KEY="your-api-key"
export OPENAI_MODEL="gpt-5.4"
uv run echo --provider openai
```

### DeepSeek / Chat Completions 兼容接口

DeepSeek 走的是 OpenAI 风格的 Chat Completions API，不是 Responses API。

```bash
export DEEPSEEK_API_BASE="https://api.deepseek.com"
export DEEPSEEK_API_KEY="your-api-key"
export DEEPSEEK_MODEL="deepseek-v4-pro"
uv run echo --provider deepseek
```

如果你已经把 DeepSeek 配在 `OPENAI_API_BASE`、`OPENAI_API_KEY`、`OPENAI_MODEL` 里，
也可以直接用：

```bash
uv run echo --provider deepseek
```

之后切回支持 `/responses` 的 OpenAI-compatible 后端时，继续使用：

```bash
uv run echo --provider openai
```

### Anthropic 兼容接口

```bash
export ANTHROPIC_API_BASE="https://www.right.codes/claude/v1"
export ANTHROPIC_API_KEY="your-api-key"
export ANTHROPIC_MODEL="claude-sonnet-4-6"
uv run echo --provider anthropic
```

如果你的服务端对多个兼容接口复用了同一套密钥，`echo` 也支持从 `ANTHROPIC_API_KEY` 回退到 `RIGHT_CODES_API_KEY` 或 `OPENAI_API_KEY`。

## 常用交互命令

- `/help`：查看内置命令
- `/memory`：查看提炼后的工作记忆
- `/session`：查看当前会话文件路径
- `/reset`：清空当前会话状态
- `/exit` 或 `/quit`：退出 REPL

## 安全与持久化

`echo` 不会默认把所有动作都放开。像 shell 执行、文件写入这类高风险操作，会受审批模式控制：

- `--approval ask`
- `--approval auto`
- `--approval never`

每次运行结束后，都会在 `.echo/runs/<run_id>/` 下写出这些文件：

- `task_state.json`
- `trace.jsonl`
- `report.json`

这些内容默认只保存在本地，不需要跟仓库一起提交。

## 开发

如果装了 Ruff，可以这样检查：

```bash
uv run ruff check .
```
