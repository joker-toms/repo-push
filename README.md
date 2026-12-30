# 仓库推送（repo-push）

把本地目录推到 GitHub，并且**证明**线上跟本地一样：推之前打包，推之后比哈希，0 差异才算完成。

## In English

**repo-push** — push a local folder to GitHub and prove the remote matches byte for byte. `pack` prints every file's path, size and git blob SHA; after pushing (plain `git push`, or the platform API when the machine has no git credentials) `verify` compares the remote SHAs against the local ones.

```bash
python repopush.py pack /path/to/package -o /tmp/pack.json
python repopush.py verify /tmp/pack.json --remote "README.md=<remote sha>"
```

Only `0 differences` counts as done — "I uploaded it" is not a result. The SHA is `sha1("blob <size>\0" + content)`, identical to `git hash-object`, so nothing needs to be downloaded for the comparison (the raw file host is unreliable anyway).

One file, Python 3.8+, no dependencies. `.git`, `node_modules`, venvs, caches, logs, backups and `.env` are skipped automatically; `*.zip` passes through.

起因很具体：手工往 GitHub 传文件时，中文内容要逐个打进工具参数，容易错；上传完又只能下载回来比对，而 `raw.githubusercontent.com` 经常直连被断。于是把两头做成脚本——打包算 sha、核验比 sha，中间推送走平台接口。

## 别人怎么用（四步）

只要一个文件 `scripts/repopush.py`：纯 Python 3.8+，不用装任何库，放哪个目录都行。

1. **拿到手**：点上面的 `scripts/repopush.py` → Raw → 右键另存；或者 `git clone` 整个仓库。
2. **打包**（先看清这次要推哪些文件）：

   ```bash
   python repopush.py pack /你的/目录 -o /tmp/pack.json
   ```

   输出每个文件的路径、大小、git blob sha；`node_modules`、`.env`、日志、备份这类自动挡掉，`*.zip` 默认放行。
3. **推送**（看你这台机器有没有 git 凭据，任选其一）：
   - 有凭据：`git add -A` → `git commit -m "..."` → `git push`，最省事
   - 没凭据：用平台的批量推文件接口，**内容从 `pack.json` 里取，不要手抄**——手抄中文和路径是这类事情最大的出错来源
4. **核验**（这步别省）：

   ```bash
   python repopush.py verify /tmp/pack.json --remote "README.md=<线上 sha>" --remote "SKILL.md=<线上 sha>"
   ```

   看到 `结论：0 差异，推送完成` 才算推完。线上 sha 在仓库文件列表里，或看接口返回的 blob sha。

几个常见情况：

- 只想弄清「我要推哪些文件」：光跑 `pack` 就够，它本身就是清单工具。
- 提示「线上多 N 个」：多半是建仓时自带的 README 之类，确认后删掉或纳入本地，别当没看见。
- 判定不一致但肉眼看一样：换行符 / BOM 差异，统一 UTF-8 无 BOM、LF，比 sha 不要靠眼睛。
- 想先确认脚本没坏：`python repopush.py selftest`，10 条全 ✓ 说明正常。

## 用起来

```bash
# 1. 打包：列出可推文件、每个的 git blob 哈希与内容
python scripts/repopush.py pack "/path/to/package" -o /tmp/push-pack.json

# 2. 推送：走 GitHub 批量推文件接口，内容从 push-pack.json 读

# 3. 核验：拿线上 sha 清单比对
python scripts/repopush.py verify /tmp/push-pack.json --remote-file remote-list.json

# 自检
python scripts/repopush.py selftest
```

结论只有两种：`0 差异，推送完成`（退出码 0）或`有差异，不算推送完成`（退出码 1）。输出把一致 / 哈希不符 / 线上缺 / 线上多 分开列，不用自己数。

## 哈希口径

`sha` = git blob 哈希 = `sha1("blob <字节数>\0" + 内容)`，与 `git hash-object` 逐字节一致，也与 GitHub 返回的 blob `sha` 同口径——所以不用下载文件就能比对。

## 跳过什么

`.git`、`.hg`、`.svn`、`node_modules`、`__pycache__`、`.pytest_cache`、`.mypy_cache`、`.venv`、`venv`、`.idea`、`.vscode`、`.gradle`、`dist`、`build`、`target`、`.DS_Store`、`Thumbs.db`、`desktop.ini`、`.env`、`*.pyc`、`*.log`、`*.bak`、`*.lock`，以及非 UTF-8 的二进制文件；`*.zip` 默认放行（技能包要推）。单文件默认上限 2 MB（`--max-mb` 可调，`--with "*.tar.gz"` 可加放行类型）。

## 有 git 凭据时更省事

配好凭据助手（Windows `manager` / macOS `osxkeychain` / Linux `libsecret`）或用 ssh 密钥、或用会话内 `GITHUB_TOKEN`，直接 `git add -A; git commit; git push` 一次推完，不必走接口。凭据不落盘、不进脚本、不进日志。

## 自检覆盖

10 条：文本收集、`node_modules` 不收、日志不收、zip 放行、二进制跳过、blob 哈希口径，以及 verify 的一致 / 哈希不符 / 缺文件 / 线上多文件四种判定。

依赖：Python 3.8+，零第三方库，Windows / Linux / macOS 通用。
