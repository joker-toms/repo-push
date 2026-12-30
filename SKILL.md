---
name: 仓库推送
description: 把本地目录（技能包、脚本、项目）推到 GitHub 仓库，并核验线上与本地逐字节一致。用户说“上传到我的代码库”“推到 GitHub”“这个包发布出去”“同步到仓库”“确认线上是不是最新”时使用。先打包成可推送清单，有 git 凭据就用 git 一次推，没凭据走 GitHub 接口，推完必须比哈希到 0 差异才算完成。
---

# 仓库推送（打包 → 推 → 比哈希）

一句话：**推之前先打包，推之后比哈希；0 差异才算推完，别用「我上传了」交差。**

本文对任意 GitHub 账号、任意仓库、Windows / Linux / macOS 通用，把 `<owner>` 和 `<repo>` 换成自己的就行。

## 什么时候用

- 把本地技能包 / 脚本包 / 工程推到自己的 GitHub 仓库。
- 改完文件要更新仓库，想确认线上真的是最新内容。
- 需要回答「线上那几个文件跟本地是不是一模一样」。

## 先决条件：这台机器有没有推送通道

先查一次，决定走哪条路线：

**Bash / zsh**

```bash
git config --global --get credential.helper     # 有没有凭据助手
ls ~/.git-credentials 2>/dev/null                # 有没有明文凭据
ls ~/.ssh                                          # 有没有 ssh 密钥
command -v gh && gh auth status                    # 有没有 gh 客户端并已登录
```

**PowerShell**

```powershell
git config --global --get credential.helper
Test-Path "$env:USERPROFILE\.git-credentials"
Get-ChildItem "$env:USERPROFILE\.ssh" -File -ErrorAction SilentlyContinue
(Get-Command gh -ErrorAction SilentlyContinue).Source
```

- **有凭据**（凭据助手 / ssh 密钥 / gh 已登录）→ 走路线 A。
- **都没有** → 走路线 B（GitHub 接口，需要 AI 或脚本持有 API 访问能力）。

## 路线 A：有凭据就 git 推（推荐，配一次长期省事）

```bash
cd /path/to/package
git init -b main
git add -A
git commit -m "feat: 首次上传"
git remote add origin https://github.com/<owner>/<repo>.git
git push -u origin main
```

凭据不要写进命令或文件：

- Windows：`git config --global credential.helper manager`（凭据管理器）
- macOS：`git config --global credential.helper osxkeychain`
- Linux：`git config --global credential.helper libsecret` 或 ssh 密钥
- 临时令牌：`export GITHUB_TOKEN=...` / `$env:GITHUB_TOKEN="..."`（会话内有效，不落盘）

**明文 PAT 不进仓库、不进脚本、不进日志。**

配好之后，后续更新就是 `git add -A; git commit -m "..."; git push`，不用再走路线 B。

## 路线 B：没有凭据，走 GitHub 接口

命令行 `git push` 会卡在登录，改走四步，脚本负责前后两头：

**1. 打包（本地）**

```bash
python scripts/repopush.py pack "/path/to/package" -o /tmp/push-pack.json
```

输出每个文件的 `path / size / sha / content`，`sha` 是 git blob 哈希（与 `git hash-object` 一致）。
自动跳过 `.git`、`node_modules`、`__pycache__`、`.venv`、`.idea`、`.vscode`、`dist`、`build`、`.DS_Store`、`.env`、`*.log`、`*.bak` 等，以及非 UTF-8 二进制；`*.zip` 默认放行（技能包要推），单文件默认上限 2 MB。

**2. 建仓库（若还没有）**

用 GitHub 的建仓接口，**要开启初始化 README**（否则仓库没有默认分支，推送会失败）。已有仓库跳过这步。

**3. 推送**

用 GitHub 的批量推文件接口，分支写 `main`，文件内容**从 `push-pack.json` 里读**，不要凭记忆重打一遍——手抄中文和路径是这类任务最主要的出错源。

**4. 核验（必须做）**

取线上目录清单（路径 + blob sha 即可，不必下载内容），存成 json，然后：

```bash
python scripts/repopush.py verify /tmp/push-pack.json --remote-file remote-list.json
# 或逐个给
python scripts/repopush.py verify /tmp/push-pack.json --remote "README.md=<sha>" --remote "SKILL.md=<sha>"
```

退出码 `0` = 0 差异（推完）；`1` = 有差异或线上缺文件（没推完）；`2` = 用法问题。
输出分开列：一致 / 哈希不符 / 线上缺 / 线上多。

## 线上 sha 怎么拿（不要下载文件）

`raw.githubusercontent.com` 在国内经常直连被断（实测会报「远程主机强迫关闭了一个现有的连接」）。
**别下载文件来比对**，直接取仓库接口返回的 blob `sha`，与 `repopush.py pack` 算出的 sha 比——
这就是逐字节一致，比「看起来一样」靠谱。

## 一次核验长什么样

```
pack → 3 个文件 / 11.4 KB（zip 是二进制被跳过）
verify --remote README.md=<sha> SKILL.md=<sha> scripts/tool.py=<sha>
→ 一致 3 / 差异 0 → 推送完成
```

三个 sha 与仓库接口返回的 sha 相同，说明打包口径与 GitHub 一致；任何一个不同，就是内容真的不一样（常见于换行符或编码差异）。

## 常见卡点

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `git push` 卡在登录 | 本机没凭据 | 走路线 B，或先配凭据助手 |
| 推送报找不到默认分支 | 空仓库没分支 | 建仓时勾初始化 README，或先推一个初始文件 |
| 下载 raw 文件失败 | 该域名直连被断 | 改用接口取 blob sha |
| 线上多出文件 | 之前遗留的 README 或旧文件 | 确认后删除或纳入本地，别当没看见 |
| 判定不通过但看着没错 | 换行符 / BOM 不一致 | 比 sha，不要肉眼看；统一 UTF-8 无 BOM、LF |

## 边界

- 只处理文本文件；二进制大文件（安装包、视频）不走这条路。
- `pack` 只读，不动原目录；`push-pack.json` 建议 `-o` 指到临时目录，免得把自己也打包进去。
- 仓库归属、公开 / 私有的选择在建仓时定，推错仓库无法靠脚本纠正。
