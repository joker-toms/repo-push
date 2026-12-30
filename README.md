# 仓库推送（repo-push）

把本地目录推到 GitHub，并且**证明**线上跟本地一样：推之前打包，推之后比哈希，0 差异才算完成。

起因很具体：手工往 GitHub 传文件时，中文内容要逐个打进工具参数，容易错；上传完又只能下载回来比对，而 `raw.githubusercontent.com` 经常直连被断。于是把两头做成脚本——打包算 sha、核验比 sha，中间推送走平台接口。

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
