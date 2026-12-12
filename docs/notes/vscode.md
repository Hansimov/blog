# VSCode 常见问题

## Windows 更新缓慢或出现 `ERR_CONTENT_LENGTH_MISMATCH`

在命令面板运行 `Developer: Open Logs Folder`，打开本次启动的日志目录。在有 Remote-SSH 窗口时，查看 Windows 本机的日志和扩展视图里的“本地 - 已安装”。

| 更新对象 | 查看日志 | 如何确认进度 |
| --- | --- | --- |
| VS Code 本体 | `main.log` | 查找 `update#setState`。安装包写入期间的 `ERR_CONTENT_LENGTH_MISMATCH` 表示实际收到的响应体长度与声明不符。记录当次下载的主机和时间。 |
| Codex 扩展 `openai.chatgpt` | `sharedprocess.log`，必要时查 `network-shared.log` | 核对 `Getting Manifest`、`Installing extension`、`Extension signature verification result` 和 `Extension installed successfully` 的时间差。版本清单很快返回，而签名校验迟迟未开始时，优先测 VSIX 下载。 |

### 用同一份文件比较线路

从官方更新 feed 的 `url` 或 Marketplace 的当前 Windows 平台包取得下载地址。在 PowerShell 为直连和候选代理各取同一段数据。本体与扩展可能使用不同的 CDN，需要各测一次。

```powershell
$assetUrl = Read-Host '官方安装包或 VSIX 的下载 URL'
$proxyUrl = Read-Host '候选 HTTP 代理 URL'
$sample = @('--silent', '--show-error', '--location', '--range', '0-4194303',
            '--max-time', '20', '--max-filesize', '4194304', '--output', 'NUL',
            '--write-out', "HTTP %{http_code}  %{size_download} bytes  %{speed_download} B/s  %{time_total}s\n")
curl.exe @sample --noproxy '*' $assetUrl
curl.exe @sample --proxy $proxyUrl --noproxy '_' $assetUrl
```

对照返回 `206` 且接收字节数相同的结果。若得到 `200`，该地址可能忽略 Range，可改测其重定向后的官方 CDN 地址。一次实测中，同一份 Codex VSIX 在原代理上约 50 kB/s，另一条线路完整下载约 8.7 MB/s。将更新域名按实测分流后，Codex 登录与模型请求仍可沿用原出口。[VS Code 官方网络域名说明](https://code.visualstudio.com/docs/setup/network)

### 校验下载并应用更新

- **本体。** 先用 `code --version` 查看已安装的 commit 和架构。稳定版 Windows x64 系统安装的 feed 为 `https://update.code.visualstudio.com/api/update/win32-x64/stable/<installed-commit>`，x64 用户安装使用 `win32-x64-user`。如需手动下载，使用 feed 返回的 `url`，将完整包保存到单独文件，避开后台更新器正在写入的 `.tmp`。用 `Get-FileHash -Algorithm SHA256` 与同一次返回的 `sha256hash` 比对，再用 `Get-AuthenticodeSignature` 确认状态为 `Valid`、签名者为 `Microsoft Corporation`。待各窗口任务结束，再通过更新菜单重启或运行匹配的安装程序。[微软 Windows 安装说明](https://code.visualstudio.com/docs/setup/windows)
- **扩展。** 通过本地扩展视图更新，再在 `sharedprocess.log` 确认 `openai.chatgpt` 的签名结果为 `Success` 且安装成功。离线安装时从 Marketplace 取同一版本、同一平台的 `VSIXPackage` 和 `VsixSignature`，用 VS Code 随附的 `vsce-sign.exe verify --package <包.vsix> --signaturearchive <签名归档>` 校验。退出码为 0 且包内 `extension.vsixmanifest` 的发布者、版本和平台匹配后，可在本地 Windows 终端运行 `code --install-extension <包.vsix>`。工作中的窗口可能继续运行旧版，待任务完成后执行 `Developer: Reload Window` 加载新版。[微软扩展管理说明](https://code.visualstudio.com/docs/configure/extensions/extension-marketplace)

### Windows V2Ray 的域名分流

仓库脚本适用于 Windows V2Ray 5 的双代理配置。VS Code 继续连接本机 HTTP 入口 `11119`，本体更新服务及其下载域名走直连，Marketplace 和 Codex 扩展的两个资源域名走本机 HTTP 代理 `11111`。Codex 登录和模型请求按原有规则转发。若 `11119` 入站配置了 tag，规则仅匹配该入口。若未配置 tag，同一实例的其他入站也会对这五个域名分流。SSH 服务器使用自身的代理配置。[Windows V2Ray 更新分流脚本](https://github.com/Hansimov/blog/blob/main/docs/notes/scripts/v2ray_vscode_updates_windows.ps1)

```powershell
$config = Read-Host 'Windows V2Ray 实例正在使用的配置文件路径'
$script = '.\docs\notes\scripts\v2ray_vscode_updates_windows.ps1'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $script status -ConfigPath $config
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $script test -ConfigPath $config
```

确认候选配置通过后，用 `stage` 备份并写入规则。`status` 中的 `On-disk update routing: enabled` 表示文件已写好。如果监听进程的启动命令明确指定该配置，脚本还会对照进程启动和配置写入时间。看到 `Reload pending` 时，先让运行实例加载配置。使用本站双服务安装方式的 Windows 主机，可在现有连接允许短暂重连时，用管理员 PowerShell 执行 `Restart-Service -Name V2Ray11119`。单独重启 VS Code 只会让编辑器重新连接当前代理。要撤回分流，使用 `unstage` 后再重载对应实例。

验证时，仍从 VS Code 使用的 `11119` 入口下载同一个 Marketplace 包的一个区间，确认返回 `206` 和请求的字节数。查两端 V2Ray 访问日志：`11119` 上该 CDN 请求应命中 `vscode-marketplace-http-11111`，`11111` 随后应出现相同 CDN 主机的连接。最后在 VS Code 的 `sharedprocess.log` 核对扩展签名校验成功和安装完成两条记录。

一次实际故障中，之前保存的分流一直等着代理重载。原生更新器平均约 29 KiB/s；完整 443 MiB 的 Windows 扩展包经快线用时约 44 秒。确认分流生效后，从原入口读取同一文件的 16 MiB 用时 5.8 秒。更新完成后，正在工作的旧扩展进程可以等本轮任务结束，再通过 `Developer: Reload Window` 加载已安装的新版。

## Remote-SSH 窗口更新 Codex 扩展很慢

打开扩展视图，确认显示「正在安装」的是 SSH 主机下的 Codex。在远端终端检查 `~/.vscode-server/data/logs/<启动时间>/remoteagent.log`，搜索 `openai.chatgpt`。如果日志出现 `Extension is already requested to install`，说明已有同一扩展的安装任务。间隔十几秒查看远端 `~/.vscode-server/data/CachedExtensionVSIXs/` 中正在写入的临时文件，两次大小之差除以秒数即为更新器的实际下载速度。[VS Code 的远端扩展管理说明](https://code.visualstudio.com/docs/remote/ssh#_managing-extensions)

在同一台 SSH 主机上，通过各个候选代理测同一版本、同一平台的官方 VSIX。Linux x64 和 Windows x64 的包不同。一次实测中，远端更新器只收到约 28 KiB/s，而该主机的 `11111` 用 72 秒取回了 452,044,541 字节的 Linux x64 包。判断时要看收到的数据量和传输时间，首字节很快的连接也可能在下载大包时很慢。

### 在远端 V2Ray 4 上给 Marketplace 分流

以下配置适用于远端 VS Code Server 使用 HTTP `11119`，且同一台 Linux 主机的 HTTP `11111` 已实测能更快下载扩展的情形。规则只匹配 `marketplace.visualstudio.com`、`openai.gallery.vsassets.io` 和 `openai.gallerycdn.vsassets.io`，它们通过独立的 HTTP 出站访问 `127.0.0.1:11111`。若 `11119` 有独立入站标签，规则仅对该标签生效。若无标签，同一 V2Ray 实例的其他入站对这三个域名也会分流。[Linux Marketplace 分流脚本](https://github.com/Hansimov/blog/blob/main/docs/notes/scripts/pve-vm/v2ray_vscode_marketplace.py)

先以 `ss -lntp` 找出监听远端 `11119` 的 PID，再用 `systemctl show <服务名> -p MainPID -p ExecStart` 核对服务、二进制和实际配置路径。下例适用于 Ubuntu、GNU coreutils 和单一 JSON 配置文件。将已审阅的脚本放到只有管理员可写的位置。按查到的值修改变量，在远端 root Bash 执行。重启此实例会使经它建立的连接短暂重连。

```bash
(
  set -eu
  unit=v2ray@new.service
  cfg=/usr/local/etc/v2ray/new.json
  bin=/usr/local/bin/v2ray
  helper=/usr/local/sbin/v2ray_vscode_marketplace.py
  wait_ready() {
    local pid attempt
    for attempt in {1..50}; do
      pid=$(systemctl show --property=MainPID --value "$unit")
      if [[ $pid =~ ^[1-9][0-9]*$ ]] && ss -H -lntp 'sport = :11119' | grep -Fq "pid=$pid,"; then
        return 0
      fi
      sleep 0.2
    done
    return 1
  }
  exec 9>/run/lock/v2ray-11119-route.lock
  flock -n 9
  test -f "$cfg"
  test ! -L "$cfg"
  systemctl is-active --quiet "$unit"
  wait_ready
  python3 "$helper" status --config "$cfg"
  work=$(mktemp -d -- "$(dirname "$cfg")/.vscode-marketplace.XXXXXXXX")
  cp --preserve=all -- "$cfg" "$work/original.json"
  printf 'Private backup: %s\n' "$work/original.json"
  python3 "$helper" enable --config "$work/original.json" --output "$work/candidate.json"
  if cmp -s -- "$cfg" "$work/candidate.json"; then exit 0; fi
  "$bin" -test -config "$work/candidate.json"
  cp --attributes-only --preserve=mode,ownership,xattr -- "$cfg" "$work/candidate.json"
  cmp -s -- "$cfg" "$work/original.json"
  mv -T -- "$work/candidate.json" "$cfg"
  if ! systemctl restart "$unit" || ! wait_ready; then
    cp --preserve=all -- "$work/original.json" "$work/restore.json"
    mv -T -- "$work/restore.json" "$cfg"
    systemctl restart "$unit"
    wait_ready
    exit 1
  fi
)
```

部署后，用 `ss -lntp` 确认原入口已恢复监听，再从远端的 `11119` 读取同一份 VSIX 的前几个 MiB，按实际读取字节数计时。开启访问日志时，可在 `11119` 所属服务的日志中确认 CDN 请求命中 `vscode-marketplace-http-11111`，并在 `11111` 的日志中找到同一时刻的 CDN 连接。需要撤销规则时，将上述 `enable` 改成 `disable` 后重新执行，后续独立修改的配置也会保留。

上述故障修复后，远端 `11119` 返回 HTTP `206`，5.73 秒读完 8 MiB，逐字节核对与已验签安装包一致。两个代理服务的日志均记录了该次 CDN 请求。远端 VS Code 日志也确认了原窗口发起的更新通过验签并安装成功。

在远端扩展视图继续更新，核对 `remoteagent.log` 中该版本的签名校验结果 `Success` 和 `Extension installed successfully`。手工下载时，从 Marketplace 取匹配版本和平台的 `VSIXPackage`、`VsixSignature`，先用当前运行的 VS Code Server 随附的 Linux 工具验签。下例中的 `server_dir` 指当前 commit 的 Server 安装目录。验签退出码应为 0，同时核对包内 `extension.vsixmanifest` 的发布者、版本和目标平台。若活动窗口仍在使用旧版，等任务结束后，在那个 SSH 窗口执行一次 `Developer: Reload Window` 加载新版。

```sh
"$server_dir/node_modules/@vscode/vsce-sign/bin/vsce-sign" verify \
  --package ./codex.vsix --signaturearchive ./signature.zip
```

## Remote SSH - 卡在 Download VSCode Server

```sh
ls ~/.vscode-server/bin
```

会列出安装包的哈希值，形如：

```sh
8b3775030ed1a69b13e4f4c628c612102e30a681
```

删除这些已有的安装包：

```sh
rm -rf ~/.vscode-server/bin
```

将对应的哈希填入，下载安装：
- https://update.code.visualstudio.com/commit:{COMMIT_HASH}/server-linux-x64/stable

或者直接在命令行下载：

```sh
wget --content-disposition https://update.code.visualstudio.com/commit:8b3775030ed1a69b13e4f4c628c612102e30a681/server-linux-x64/stable
```

拷贝并解压压缩包，重命名为哈希值：

```sh
cp vscode-server-linux-x64.tar.gz ~/.vscode-server/bin/
cd ~/.vscode-server/bin/
tar -zxf vscode-server-linux-x64.tar.gz
mv vscode-server-linux-x64 8b3775030ed1a69b13e4f4c628c612102e30a681
```

最后在本地 VSCode 重新运行 `Remote SSH: Connect to Host` 即可。

::: tip vs code连接服务器卡在Downloading VS Code Server - MissSimple - 博客园
* https://www.cnblogs.com/c-rex/p/16265570.html
:::

如果 Windows 本机的 Codex 正常，但 Remote-SSH 窗口提示无法加载账号，可先核对远端扩展启动的后端路径。[Codex 远程账号加载排查](./codex.md#远程窗口提示无法加载账号)

## Remote SSH - Chrome DevTools MCP 仍然使用本地 Node.js

现象：

- 远程服务器上的 Node.js 已升级，但 VS Code 里 `chrome-devtools-mcp` 仍报错：`does not support Node v18.x`
- MCP 日志里出现：`Starting server from LocalProcess extension host`

根因：

- VS Code 里的用户级 MCP 配置默认运行在本地机器。
- 通过 Remote SSH 连接服务器后，只有工作区级 `.vscode/mcp.json` 或远端用户级 MCP 配置，才会运行在远程服务器。
- 所以即使远程服务器已经升级到 Node.js 24，本地 Windows 机器上的旧 Node.js 仍可能被用户级 MCP server 使用。

快速判断：

- 日志中出现 `Starting server from LocalProcess extension host`，说明当前启动的是本地 MCP server。
- 日志中如果显示的是本地旧版本 Node.js，例如 `Node v18.15.0`，也说明实际使用的是本地 Node.js，而不是远程服务器上的 Node.js。

### 推荐做法：改成远端用户级 MCP 配置

如果希望 `chrome-devtools-mcp` 跑在 Remote SSH 连接的服务器上，优先使用远端用户级配置。

在命令面板中执行：

- `MCP: Open Remote User Configuration`

或者直接编辑远端文件：

```sh
~/.vscode-server/data/User/mcp.json
```

内容示例：

```json
{
    "servers": {
        "chromeDevTools": {
            "type": "stdio",
            "command": "/home/<user>/.local/bin/node",
            "args": [
                "/home/<user>/.local/bin/npx",
                "-y",
                "chrome-devtools-mcp@latest",
                "--headless=true",
                "--isolated=true",
                "--executablePath=/usr/bin/google-chrome-stable"
            ]
        }
    }
}
```

说明：

- `command` 和 `args` 里显式指定远端 Node.js / npx 的路径，避免再次回退到旧版本。
- `--executablePath` 显式指定远端 Chrome 的路径。
- `--headless=true` 适合服务器环境。
- `--isolated=true` 会使用独立 profile，减少和日常浏览 profile 的互相影响。

### 可选：强制扩展优先跑在远端

在远端设置中添加：

```json
{
    "remote.extensionKind": {
        "io.github.ChromeDevTools/chrome-devtools-mcp": [
            "workspace"
        ]
    }
}
```

Remote SSH 场景下，这个配置通常可以写到：

```sh
~/.vscode-server/data/Machine/settings.json
```

### 远端环境要求

远端服务器至少需要：

- Node.js `>= 20.19`
- 可用的 Chrome 浏览器

可以先在远端手动验证：

```sh
/home/<user>/.local/bin/node /home/<user>/.local/bin/npx -y chrome-devtools-mcp@latest --headless=true --isolated=true --executablePath=/usr/bin/google-chrome-stable
```

如果启动后不再出现 `Node v18.x` 之类的报错，说明远端运行链路是正常的。

### 本地用户级 MCP 配置没有关掉

即使已经配置好了远端 MCP，如果本地用户级配置里原来还有 `chrome-devtools-mcp`，VS Code 仍可能继续把本地那条 server 启动起来。

处理方法：

1. 在本地 VS Code 执行 `MCP: Open User Configuration`
2. 删除或禁用本地用户配置里的 `chrome-devtools-mcp`
3. 执行 `Developer: Reload Window`
4. 执行 `MCP: List Servers`，确认本地那条 server 已被禁用

如果 reload 之后日志里仍然出现：

```text
Starting server from LocalProcess extension host
```

那就说明本地配置还在生效。

### 远端 `mcp.json` 里出现两条 Chrome DevTools server

有时在 Remote SSH 环境里，手动添加了远端用户级 `chromeDevTools` 配置之后，又通过 MCP Server Gallery 安装过 Chrome DevTools MCP，结果会在远端 `mcp.json` 里同时出现两条 server：

- 一条是手动写的 `chromeDevTools`
- 一条是自动生成的 `io.github.ChromeDevTools/chrome-devtools-mcp`

这样在 `MCP: List Servers` 里就会看到两个 Chrome DevTools 相关条目。

建议：

- 只保留一条明确可控的远端配置
- 优先保留显式指定远端 Node.js 路径的那条
- 删除自动生成、只写了 `npx` 的那条，避免再次走到错误的 Node.js 版本

例如，远端 `mcp.json` 最终保留成这样即可：

```json
{
    "servers": {
        "chromeDevTools": {
            "type": "stdio",
            "command": "/home/<user>/.local/bin/node",
            "args": [
                "/home/<user>/.local/bin/npx",
                "-y",
                "chrome-devtools-mcp@latest",
                "--headless=true",
                "--isolated=true",
                "--executablePath=/usr/bin/google-chrome-stable"
            ]
        }
    }
}
```

### 如果你就是想让它跑在本地

那就不要依赖远程服务器上的 Node.js，而是直接升级本地 Windows 机器上的 Node.js 到 `>= 20.19`，最好升级到 22 或 24。

## .yml 被强制缩进 4 个空格

删掉 `.vscode/settings.json` 中的这行：

```json
"prettier.tabWidth": 4
```

## 在项目中使用网络代理

在项目根目录创建 `.vscode/settings.json`：

```json
{
    "http.proxy": "http://<proxy-server>:<port>",
    "http.proxyStrictSSL": false
}
```

## 通过命令行启动多个窗口

常用参数：

- `--new-window`：打开新窗口（同路径不会重复打开）
- `--reuse-window`：复用已有窗口
- `--folder-uri`：打开文件夹
- `--file-uri`：打开文件

打开本地文件目录：

```sh
code --new-window --folder-uri "file:///E:\********\keys.txt"
code --reuse-window --folder-uri "file:///E:\*****\todos.txt"
```

打开远程文件 ：

```sh
code --new-window --folder-uri "vscode-remote://ssh-remote+asimov@xeon/home/asimov/repos/blog/"
```

## 修改 Windows 下的默认终端为 Cmder

在 `settings.json` 中添加：

```json
{
    // "terminal.integrated.inheritEnv": false,
    // "terminal.integrated.shellIntegration.enabled": false,
    "terminal.integrated.profiles.windows": {
        "Cmder": {
            "path": "C:\\Windows\\System32\\cmd.exe",
            "args": [
                "/K",
                "D:\\cmder\\vendor\\bin\\vscode_init.cmd"
            ]
        }
    },
    "chat.tools.terminal.terminalProfile.windows": {
        "path": "C:\\Windows\\System32\\cmd.exe",
        "args": [
            "/K",
            "D:\\cmder\\vendor\\bin\\vscode_init.cmd"
        ]
    },
    "terminal.integrated.defaultProfile.windows": "Cmder"
}
```

## 新的系统环境变量无法在 cmd 中生效

关闭所有 VSCode 进程，重新打开即可。

## 为 Continue 插件配置 API

在 `C:\Users\<user>\.continue\config.yaml` 中写入下面的内容：

- `prefixPercentage: 0.3`: 在可用 prompt token 预算里，给“光标前内容”分配一部分比例。它不是“只看当前文件前 30%”，而是控制 autocomplete prompt 里 prefix 上下文占比。
- `maxSuffixPercentage: 0.2`: autocomplete prompt 里最多拿 20% 的 token 预算给光标后的内容。
- `onlyMyCode: true`: 构造 autocomplete prompt 时，尽量只用当前 workspace / repo 里的代码上下文，不混入外部依赖、库源码、非项目代码等。

<<< @/notes/configs/continue-config.yaml

如果卡顿（尤其是在按下 Backspace 时非常明显），则在 `ctrl`+`shift`+`p` 打开 `settins.json` ，添加：

```json
{
    "editor.inlineSuggest.enabled": false,
    "continue.enableNextEdit": false,
    "continue.showInlineTip": false
}
```

并打开 `Keyboard Shortcuts`，将 `continue.forceautocomplete` 设为 `alt`+`c`，手动触发补全。
