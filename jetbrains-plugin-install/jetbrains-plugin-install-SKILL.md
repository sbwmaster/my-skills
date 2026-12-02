---
name: jetbrains-plugin-install
description: 用于在 JetBrains IDE（PyCharm / IDEA / WebStorm / GoLand / PhpStorm 等）中安装或升级 plugins.jetbrains.com 上的插件。适用于这些场景：IDE 内置 Marketplace 卡住或转圈、插件下载特别慢、报 SSLHandshakeException / "Remote host terminated the handshake"、需要离线安装指定版本、要校验插件与当前 build 是否兼容、怀疑代理或 DNS 导致下载失败。包含 Windows 上实测可用的完整命令与根因判定方法。
---

# 安装 JetBrains 插件（Windows + PyCharm 2026.3 实测）

思路：**不依赖 IDE 内置市场**。先从 build 号选对版本 → 下载 zip 并校验 → 解压进配置目录的 `plugins` → 重启 IDE 看日志确认。下载慢时不要盲目重试，按「线路 / DNS / 代理规则」三层定位。

## TL;DR

1. 从 `build.txt` 取 build 号（如 `PY-263.7307.351`）。
2. `https://plugins.jetbrains.com/api/plugins/<pluginId>/updates?size=8` 选兼容版本。
3. 下载 `https://downloads.marketplace.jetbrains.com/files/<pluginId>/<updateId>/<file>`。
4. 解压后把 zip 的**根目录**整体拷到 `%APPDATA%\JetBrains\<dataDirectoryName>\plugins\`。
5. 优雅重启 IDE，`idea.log` 里确认 `Loaded custom plugins: ...`。

## 1. 定位 IDE 与目录

```powershell
# 运行中的 IDE（进程名随产品变化：pycharm64 / idea64 / webstorm64 / goland64）
Get-Process | Where-Object { $_.Path -match '\\(PyCharm|IntelliJ IDEA|WebStorm|GoLand|PhpStorm)[^\\]*\\bin\\' } |
  Select-Object ProcessName, Id, Path

# build 号与产品信息
Get-Content "<IDE>\build.txt"                # 例：PY-263.7307.351
Get-Content "<IDE>\product-info.json" | ConvertFrom-Json | Select-Object version,buildNumber,dataDirectoryName,productCode
```

目录约定：

| 用途 | 路径 |
|---|---|
| 安装目录（只读） | `<IDE>`，如 `D:\...\PyCharm 2026.3.0.2` |
| 配置目录（设置、自装插件） | `%APPDATA%\JetBrains\<dataDirectoryName>`，如 `PyCharm2026.3` |
| 系统目录（缓存、日志） | `%LOCALAPPDATA%\JetBrains\<dataDirectoryName>` |
| **自装插件** | `<配置目录>\plugins\<插件根目录>` |
| 日志 | `<系统目录>\log\idea.log` |
| 禁用名单 | `<配置目录>\disabled_plugins.txt` |

注意：`%LOCALAPPDATA%\...\plugins` 不是自装插件目录（那里是 imageCache 等缓存）。往 `<配置目录>\plugins` 放目录，等价于 IDE 的 "Install Plugin from Disk"。

## 2. 选兼容版本

插件 URL `https://plugins.jetbrains.com/plugin/7499-gittoolbox` 里的数字就是 pluginId（7499）。

```powershell
curl.exe -s "https://plugins.jetbrains.com/api/plugins/7499/updates?size=8" -o "$env:TEMP\p.json"
$j = Get-Content "$env:TEMP\p.json" -Raw | ConvertFrom-Json
$j | Select-Object -First 5 version,id,since,until,@{n='MB';e={[math]::Round($_.size/1MB,2)}},file
```

判定规则：

- 兼容条件：`since <= 当前build` 且（`until` 为空 **或** 当前 build 匹配 `until` 的通配，如 `263.*`）。
- `until` 为空表示没有上限，通常可以装到更新的大版本上。
- 再对照 `compatibleVersions` 字段里对应产品的区间做人工复核（如 `"PYCHARM":"2026.3 – 2026.3.1"`）。
- 选**最新的兼容版本**；字段 `size` 用于下载后校验字节数。
- 这个 API 走 `plugins.jetbrains.com`，通常即使 CDN 下载坏了也能访问，可用来先定版本。

## 3. 下载

```powershell
$u = "https://downloads.marketplace.jetbrains.com/files/7499/1224697/gittoolbox-600.3.9_263-signed.zip"
curl.exe -L -x http://127.0.0.1:7897 --max-time 120 -o "$env:TEMP\p.zip" `
  -w "http=%{http_code} time=%{time_total}s avg=%{speed_download}B/s size=%{size_download}`n" $u
(Get-Item "$env:TEMP\p.zip").Length   # 应等于 API 的 size
```

也可用带重定向的入口：`https://plugins.jetbrains.com/plugin/download?pluginId=7499&version=600.3.9%2B263`（301 到上面那个 CDN 文件）。

## 4. 下载慢 / 失败的诊断（重点）

典型症状：

- IDE 市场页一直转圈、图标缺失；`idea.log` 反复出现
  `javax.net.ssl.SSLHandshakeException: Remote host terminated the handshake (URL=https://plugins.jetbrains.com/api/icon?...)`
- 下载进度不动，或 curl 报 `schannel: failed to receive handshake / curl (35)`。
- 直连能下但只有 0.3–1.4 MB/s。

### 4.1 三步测量，先分清是哪一层

```powershell
$u = "<plugin zip url>"
# ① 走 HTTP 代理（IDE 默认路径）
curl.exe -s -o NUL -w "http-proxy  %{http_code} %{time_total}s %{speed_download}B/s`n" -x http://127.0.0.1:7897 --max-time 60 $u
# ② 直连
curl.exe -s -o NUL -w "direct      %{http_code} %{time_total}s %{speed_download}B/s`n" --max-time 60 $u
# ③ SOCKS + 本地 DNS（curl 自己解析后把 IP 交给代理）
curl.exe -s -o NUL -w "socks5      %{http_code} %{time_total}s %{speed_download}B/s`n" -x socks5://127.0.0.1:7897 --max-time 60 $u
# ④ SOCKS + 代理解析（socks5h：把域名交给代理）
curl.exe -s -o NUL -w "socks5h     %{http_code} %{time_total}s %{speed_download}B/s`n" -x socks5h://127.0.0.1:7897 --max-time 60 $u
```

判读：

| 结果组合 | 结论 |
|---|---|
| ①② 都慢、③ 快 | 代理线路没问题，是**代理解析/分流规则**的问题（最常见） |
| ③④ 都失败、② 正常 | 代理节点对该域名不可达，换节点 |
| ③ 快、④ 失败 | 代理侧 DNS 返回了错误 IP |
| ② 快 | 代理是累赘，直接让 IDE 直连 |

前置信息：系统代理在注册表 `HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings` 的 `ProxyEnable` / `ProxyServer`；还要看环境变量 `HTTP_PROXY`、`HTTPS_PROXY`，`netsh winhttp show proxy` 通常与它们无关。

### 4.2 看代理核心日志（真正的根因）

Clash/mihomo 系客户端（含套壳客户端，配置目录一般在 `%USERPROFILE%\.config\<client>`，日志在 `log\core-*.log`）：

```text
[TCP] dial DIRECT (match GeoIP/cn) pycharm64.exe --> downloads.marketplace.jetbrains.com:443
      error: dial tcp 180.109.0.221:443: i/o timeout
```

含义：代理把 CDN 域名解析成了**国内 IP** → 命中 `GEOIP,CN,DIRECT` → 绕过代理直连一个不可用地址 → 客户端只看到 TLS 握手被终止。实测同一个 12 MB 文件：这条死路 0 字节；直连 0.3–1.4 MB/s；走对的节点 11–17 MB/s。

### 4.3 修复：给 JetBrains CDN 单独分流（mihomo/Clash 系）

先备份配置，再在 `proxy-groups` 末尾加一个专用组、在 `rules` **最前面**加域名规则（顺序即优先级）：

```yaml
# ① 追加到已有 proxy-groups: 列表的末尾（保持缩进与同级条目一致）
  - name: JetBrains
    type: select
    proxies:
      - 🇭🇰|香港家宽-IEPL 02     # 实测最快的节点放在第一位
      - 🇭🇰|香港家宽-IEPL 01
      - 节点选择                # 兜底

# ② 插入到已有 rules: 列表的【第一行】（规则自上而下匹配，必须排在 GEOIP,CN 之前）
  - DOMAIN-SUFFIX,marketplace.jetbrains.com,JetBrains
```

注意：`proxy-groups:` 和 `rules:` 这两个键在原文件里已经有了，**不要重复写**，只插入上面的列表项。

热重载（mihomo 外部控制器地址见启动参数 `-ext-ctl`，常见 127.0.0.1:9090 或客户端自定义端口）：

```powershell
$body = @{ path = "$env:USERPROFILE\.config\<client>\config.yaml" } | ConvertTo-Json -Compress
$bf = Join-Path $env:TEMP "reload.json"
[IO.File]::WriteAllText($bf, $body, (New-Object Text.UTF8Encoding($false)))
curl.exe -s -w "http=%{http_code}`n" -X PUT -H "Content-Type: application/json" `
  --data-binary "@$bf" "http://127.0.0.1:39797/configs?force=true"   # 期望 204
```

验证：

```powershell
curl.exe -s "http://127.0.0.1:39797/rules"            # 规则数 +1，且排在 GEOIP,CN 之前
curl.exe -s "http://127.0.0.1:39797/proxies/JetBrains" # {"now":"..."} 当前选中节点
curl.exe -s "http://127.0.0.1:39797/connections"       # 下载时的链路应为 <节点> > JetBrains
```

**节点决定速度，不要只看延迟。** 同一文件实测：香港家宽节点 0.7 s（17 MB/s），"进阶 IEPL" 节点 31 s（0.4 MB/s）。挑节点的方法（会临时改动当前选择，测完记得还原）：

```powershell
curl.exe -s -X PUT -H "Content-Type: application/json" -d '{"name":"<节点名>"}' "http://127.0.0.1:39797/proxies/<组名>"
# 计时下载后，再 PUT 回原节点
```

### 4.4 不方便改代理时

在 IDE 里 `Settings → Appearance & Behavior → System Settings → HTTP Proxy` 用 "Manual proxy configuration" 并把它加进 "No proxy for"（直连），或干脆选 "No proxy"。代价是速度回落到 0.3–1.4 MB/s，但不会再卡死。

另注意：Windows 的系统代理只能填 HTTP 代理，IDE 的 "Auto-detect proxy settings" 就是读它；IDE 的 HTTP 客户端用 CONNECT 把**域名**交给代理，所以代理侧 DNS 出错时 IDE 一定跟着出错。

## 5. 安装

```powershell
$zip = "$env:TEMP\p.zip"; $ex = "$env:TEMP\p"
Expand-Archive -Path $zip -DestinationPath $ex -Force
Get-ChildItem $ex -Recurse -Depth 2 | Select-Object FullName
```

近几年的插件包结构是 `<插件名>\lib\*.jar`，`META-INF/plugin.xml` **在主 jar 里**，不在 zip 根目录。先校验再拷：

```powershell
Add-Type -AssemblyName System.IO.Compression.FileSystem
$jar = [IO.Compression.ZipFile]::OpenRead("$ex\<插件名>\lib\<主jar>.jar")
$e = $jar.Entries | Where-Object { $_.FullName -eq 'META-INF/plugin.xml' }
$sr = New-Object IO.StreamReader($e.Open()); $t = $sr.ReadToEnd(); $sr.Close(); $jar.Dispose()
[regex]::Matches($t,'<id>.*?</id>|<version>.*?</version>|<idea-version[^/]*/>|<depends[^>]*>.*?</depends>') |
  ForEach-Object { $_.Value }
```

检查项：

- `<idea-version since-build="263.7307" until-build="263.*"/>` 覆盖当前 build。
- `<depends>` 里的 `com.intellij.modules.*` 是平台模块，文件名带 `com.intellij.marketplace` 这种**不是独立插件**，去 `<IDE>\modules\module-descriptors.dat` 里查存在性：
  ```powershell
  $t=[IO.File]::ReadAllText("<IDE>\modules\module-descriptors.dat"); $t.Contains('com.intellij.marketplace')
  ```

拷贝（目录名用 zip 根目录名即可）：

```powershell
Copy-Item -Path "$ex\<插件名>" -Destination "$env:APPDATA\JetBrains\<dataDirectoryName>\plugins" -Recurse -Force
Get-Content "$env:APPDATA\JetBrains\<dataDirectoryName>\disabled_plugins.txt"   # 不该包含该插件 id
```

## 6. 重启与验证

插件只能在启动时加载，装完必须重启（不要直接 kill 进程，会丢未保存内容）：

```powershell
$p = Get-Process pycharm64; $p.CloseMainWindow() | Out-Null; $p.WaitForExit(45000) | Out-Null
Start-Process "D:\...\bin\pycharm64.exe" -WorkingDirectory "D:\...\bin"
```

等 30–60 s 后查日志：

```powershell
$log = "$env:LOCALAPPDATA\JetBrains\<dataDirectoryName>\log\idea.log"
Select-String -Path $log -Pattern 'Loaded custom plugins' | Select-Object -Last 2   # 应列出新插件
Select-String -Path $log -Pattern 'PluginException|Missing dependency|disabled' | Select-Object -Last 5
```

成功标志示例：

```text
16:12:38 INFO - AppStarter - Loaded custom plugins: GitToolBox (zielu.gittoolbox, 600.3.9+263), Rainbow Brackets (izhangzhihao.rainbow.brackets, 2026.2.3)
```

有些插件自带 "What's new" 页，重启后 IDE 自动打开该标签页，也是生效的旁证。

## 7. 排障表

| 现象 | 原因 | 处理 |
|---|---|---|
| 市场页一直转圈、图标缺失 | 图标经 `api/icon` 302 到 CDN，CDN 域名被误判为国内 IP 直连失败 | 见 4.3；日志里搜 `SSLHandshakeException` 确认 |
| curl 走代理 5 s 后 `SSL/TLS handshake failed` | 代理侧 DNS 解析错误 → `GEOIP,CN,DIRECT` 打到死 IP | 见 4.3 |
| 下载能完成但只有几百 KB/s | 节点对该 CDN 线路差；或走了直连 | 换节点实测（4.3 末），挑 10 MB/s 级别的 |
| 插件装好但 IDE 里没有 | 放错目录（放进了 `%LOCALAPPDATA%`）、目录多套了一层、`disabled_plugins.txt` 里有它 | 对照第 5 节路径；日志搜 `Loaded custom plugins` |
| 启动报缺依赖 | 插件依赖产品没有的模块（如某些 IDEA 专有模块） | `module-descriptors.dat` 查证；换插件版本或放弃 |
| 装完重启后配置/代理设置回到旧值 | 运行中改过 `options\*.xml` | 只在 IDE 关闭时改配置，或在 UI 里改 |

## 8. 注意事项

- 订阅生成的代理配置（`config.yaml`）会在客户端更新订阅/重装时被覆盖，加的分流规则随之丢失，保留备份并记下第 4.3 节的两段 YAML。
- 建议保留 `config.yaml.bak-<日期>` 备份；热重载用 `?force=true`，配置有错时旧配置继续生效，不会断网。
- 商业插件（如 GitToolBox 的付费功能）装完仍需在 IDE 内登录/授权，安装本身不涉及。
- IDE 自带的 `pycharm64.exe installPlugins <id>` 要求 IDE 已关闭且网络正常；离线场景下不如本文的手动安装可控。
- Linux/macOS 只是配置目录不同（`~/.config/JetBrains/<ver>`、`~/Library/Application Support/JetBrains/<ver>`），其余流程一致。
