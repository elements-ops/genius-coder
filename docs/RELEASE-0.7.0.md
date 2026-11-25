# 天才程序员 0.7.0 说明

GeniusCoder · 版本 0.7.0 · 作者：山泽野修

天才程序员是跑在你自己电脑上的编程向 AI 代理。这一版在 0.6.0 的插件和服务器监控之上，加上一键部署、计划任务和代码审查。界面默认简体中文，可以在标题栏或设置里切到 English。原来的安全策略没有放宽：清空磁盘、格式化、关机仍然要单独确认，部署和回滚在你点确认之前不会执行。

## 这一版新增

- **一键部署。** 在「部署」页选择已保存的服务器。程序先看本地项目是静态页面、Node、Python 还是 Docker，再给出 dry-run：远程目录、systemd 或 docker compose、Nginx 反向代理、域名，以及有域名时用 certbot 申请 Let's Encrypt 证书。确认后才通过 SSH 上传并执行。发布目录按时间戳保留，可以回滚到上一版。应用名和域名会先校验，生成的命令如果落到硬拒绝，整次部署取消。
- **计划任务。** 「计划」页用五段 cron 安排服务器备份、依赖漏洞扫描（已安装的 pip-audit、npm audit、osv-scanner）或自定义提示。运行记录留在本机。结果进入界面、桌面托盘，以及已配置允许名单的 Telegram、QQ 或企业微信。应用或托盘开着时就会按点执行。也可以再确认一次，把每分钟检查注册到 Windows 任务计划程序。
- **代码审查。** 「审查」页读取已暂存的 diff。配置好的模型查找 bug、安全问题和风格问题；本机有 ruff、eslint 或 semgrep 时一并运行。报告按严重程度排列。可以选择安装 git pre-commit 钩子，严重级别达到 high 时阻止提交。未确认不会改 `.git/hooks`。
- **更新清单版本。** 打 tag 构建时，`manifest.json` 里的版本号使用标签上的版本，例如 `v0.7.0` 写出 `0.7.0`，不再沿用旧的产品常量。

## 到 0.7.0 为止仍保留的行为

- 安全模式分确认和自动。硬拒绝的命令即使在自动模式下也要单独确认。
- 密钥进凭据存储，不进 `config.json`。审计日志会打码密钥。
- 插件安装仍要核对 sha256 和权限。监控剧本默认要确认。
- 界面语言默认 `zh-CN`，可切换 `en-US`。

## 系统要求

- 目标系统是 Windows 10 或 Windows 11。双击 `GeniusCoder.exe` 时不需要预先安装 Python。
- 从源码运行需要 Python 3.11 或以上。
- 部署和备份需要库存里已有的 SSH 服务器，并先执行 `genius-coder server trust`。
- 证书步骤需要服务器上已安装 certbot 和 Nginx。漏洞扫描需要本机自己安装 pip-audit、npm 或 osv-scanner，没有安装的工具会跳过并记在结果里。
- 代码审查的模型使用当前供应商设置。没有密钥时仍会给出本地检查器的结果。

## 下载

正式下载地址由 GitHub Actions 的 Windows 工作流在标签 `v0.7.0` 上发布：

- 主程序：<https://github.com/elements-ops/genius-coder/releases/download/v0.7.0/GeniusCoder.exe>
- 安装包：<https://github.com/elements-ops/genius-coder/releases/download/v0.7.0/GeniusCoder-Setup.exe>
- 主程序校验和：<https://github.com/elements-ops/genius-coder/releases/download/v0.7.0/GeniusCoder.exe.sha256>
- 更新清单：<https://github.com/elements-ops/genius-coder/releases/download/v0.7.0/manifest.json>

应用内更新默认查看 `elements-ops/genius-coder` 的最新 Release，并优先下载 `GeniusCoder.exe`。没有 64 位 sha256 时，程序拒绝下载。安装包不会被当成主程序。

## 用法

部署：

```powershell
genius-coder deploy preview --app web --server lab --domain app.example.com --email ops@example.com
genius-coder deploy apply --app web --server lab --domain app.example.com --email ops@example.com --yes
genius-coder deploy rollback --app web --server lab --yes
```

计划任务：

```powershell
genius-coder schedule add --name nightly --kind backup --cron "0 3 * * *" --server lab
genius-coder schedule tick
genius-coder schedule register --yes
```

审查：

```powershell
genius-coder review run --fail-on high
genius-coder review hook --yes
```

## 更新记录

**0.7.0** 一键部署：识别静态页面、Node、Python、Docker，配置 systemd 或 compose、Nginx 和 certbot，先预览再确认，可回滚。计划任务：cron、备份、漏洞扫描、自定义提示、运行记录、界面托盘和聊天渠道通知，可选 Windows 任务计划。代码审查：暂存 diff、模型意见、ruff / eslint / semgrep、按严重程度排序、可选 pre-commit 钩子。发布清单版本与 tag 对齐。

山泽野修
