# 天才程序员 0.7.3 说明

GeniusCoder · 版本 0.7.3 · 作者：山泽野修

天才程序员是跑在你自己电脑上的编程向 AI 代理。0.7.3 只修正简体中文 Windows 上的编码崩溃。安全策略和 0.7.2 的对话界面都没有改。

## 这一版修复

在系统区域设为中文（GBK / cp936）的 Windows 上，打开「本地模型」或点「开始配置」时可能出现：

`gbk codec can't decode byte 0xb0 in position 8: illegal multibyte sequence`

原因是子进程用 `text=True`，按系统默认编码去解 nvidia-smi、ollama、winget 的输出。这些程序经常输出 UTF-8，里面的字节对 GBK 来说不合法。wmic 和 dxdiag 则可能是 GBK 或 UTF-16。

现在统一先拿到字节，再按 UTF-8、GBK、cp936、UTF-16 的顺序尝试，最后才用替换字符。解码失败不会再抛到界面上。本地模型状态接口即使探测失败也会返回可用数据和一句中文说明，页面不会空白。

## 系统要求

- 目标系统是 Windows 10 或 Windows 11。双击 `GeniusCoder.exe` 时不需要预先安装 Python。
- 从源码运行需要 Python 3.11 或以上。

## 下载

正式下载地址由 GitHub Actions 的 Windows 工作流在标签 `v0.7.3` 上发布：

- 主程序：<https://github.com/elements-ops/genius-coder/releases/download/v0.7.3/GeniusCoder.exe>
- 安装包：<https://github.com/elements-ops/genius-coder/releases/download/v0.7.3/GeniusCoder-Setup.exe>
- 主程序校验和：<https://github.com/elements-ops/genius-coder/releases/download/v0.7.3/GeniusCoder.exe.sha256>
- 安装包校验和：<https://github.com/elements-ops/genius-coder/releases/download/v0.7.3/GeniusCoder-Setup.exe.sha256>
- 更新清单：<https://github.com/elements-ops/genius-coder/releases/download/v0.7.3/manifest.json>

## 更新记录

**0.7.3** 子进程输出不再按系统 GBK 硬解码。nvidia-smi、ollama、wmic、dxdiag、审查、计划任务和插件命令都先按字节读取，再依次尝试 UTF-8、GBK 和 UTF-16。本地模型页在探测失败时仍能打开。

山泽野修
