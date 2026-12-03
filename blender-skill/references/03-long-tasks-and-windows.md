# 坑 §D–§F：长任务与环境 —— 渲染 / 断线 / Windows 命令与代理

> `SKILL.md` 的按需分册。§编号全局唯一，主文件里的急救索引直接按编号跳过来。
> 什么时候读：要渲染、断线重连、要下载或要写 pwsh。主文件：`../SKILL.md`（开工 / 红线 / 建完必须验证 / 急救索引 / 活怎么分）。

## D. 长任务：渲染一定不能通过 MCP 直接驱动

- **D.1 · 直接调渲染必然超时**：渲染阻塞主线程，`execute_blender_code` 的 60 秒上限一到
  就返回失败，而你**拿不到结果、也不知道它跑到哪了**。
- **D.2 · 命令行后台渲染也活不下来**：从一次工具调用里起的后台进程会随那次调用被回收 ——
  实测渲染到 Sample 5 就被 SIGTERM 掉了（调用本身有上限，超时会连整个进程组一起杀）。
- **D.3 · 正解：用定时器把渲染挂到 GUI 进程上**，调用立刻返回，渲染在后台继续：

  ```python
  import bpy, time, os
  def _run():
      t0 = time.time()
      bpy.ops.render.render(write_still=True)
      p = os.path.join(os.environ["TEMP"], "render_progress.txt")   # Windows: %TEMP%
      open(p, "a", encoding="utf-8").write("DONE %.0fs\n" % (time.time()-t0))
      return None                     # 返回 None 即注销定时器
  # ... 设好 filepath / samples / 机位 ...
  bpy.app.timers.register(_run, first_interval=0.5)
  print("scheduled")                  # 这行立刻返回
  ```

  进度写文件，用 pwsh 轮询那个文件（`Get-Content $env:TEMP\render_progress.txt`），
  **别用 MCP 轮询**（全在主线程队列里堵着）。
  **代价**：渲染期间 MCP 调用会排队超时，那段时间别操作 Blender。
  这条路只在 GUI 里成立 —— `-b` 下 `bpy.app.timers` **根本不跑**（§F.4）。
  **所以默认方案是 §D.7（另开 headless 进程），不是这条** —— 定时器只在"渲染必须发生在
  当前这个 GUI 会话里"（改了还没落盘的场景）时才用。

- **D.4 · 动手渲染前先切 GPU（必读）**。Cycles 默认走 CPU 这条（以及"有独显 ≠ 在用独显"）
  见 §L.2，这里只讲**怎么切**：别照抄某个固定后端，**按本机枚举出来的设备挑**：

  ```python
  p = bpy.context.preferences.addons['cycles'].preferences
  p.refresh_devices(); p.get_devices()
  print([(d.name, d.type) for d in p.devices])      # 先看有什么：OPTIX / CUDA / HIP / METAL / ONEAPI / CPU
  for pref in ('OPTIX', 'CUDA', 'HIP', 'METAL', 'ONEAPI'):   # 按优先级挑第一个可用后端
      if any(d.type == pref for d in p.devices):
          p.compute_device_type = pref
          break
  p.refresh_devices(); p.get_devices()
  for d in p.devices:
      d.use = (d.type == p.compute_device_type)
  bpy.context.scene.cycles.device = 'GPU'
  ```

  NVIDIA 卡优先 `OPTIX`（其次 `CUDA`），AMD 用 `HIP`，Intel 用 `ONEAPI`，Apple 用 `METAL`。
  只有一个 CPU 可选时这条就是空操作，照常渲染。

  **每台机器的渲染速度必须自己量，别照抄别人的数字**：设一个已知的 `samples`，
  用秒表夹一次真实渲染（`time.time()` 前后各取一次），用时除以采样数就是每采样成本；
  **至少跑 20+ 采样再算平均**。

  **估算与预算的几条规矩**：
  - **别用 4 个采样去估每采样成本**：首帧的 BVH 构建 / kernel 编译会被摊进每采样，
    实测能把每采样成本高估好几倍。
  - **先量 CPU、再量 GPU，用实测倍率决定要不要切**。同一台机器上 GPU 通常快一个数量级，
    但具体倍数取决于卡型、场景复杂度和是否开降噪 —— 没量过就不要对用户报倍数。
  - **体积雾要单独重量**：开了体积雾之后每采样成本会明显上升，之前量到的数字不能再套用，
    渲一张已知采样数的图重算。
  - 超预算就明确告诉用户"这张要跑 N 分钟"，**不要默默提交一个可能跑一小时的渲染**。

- **D.5 · 削减有顺序**：`samples` 是上限，配合 `use_adaptive_sampling` +
  `adaptive_threshold≈0.02` + 降噪，平滑区域会提前退出。超预算按这个顺序砍：
  **体积雾密度 / 范围 → samples → 分辨率**；分辨率成本按**面积**放大，不是边长。
  **先切 GPU 再谈削减**（§D.4）—— 那是数量级的差别，砍参数最多几倍。
- **D.6 · 渲染完再保存场景**：渲染中途 `save_as_mainfile` 有风险。要副本用
  `save_as_mainfile(copy=True)`（§H.2），最后再显式保存到用户文件。
- **D.7 · 渲染的默认去处：另开一个 headless 进程（比 §D.3 的定时器更省心）**。
  §D.3 的定时器挂在 GUI 会话上，**渲染那几分钟 MCP 全废**（写文件轮询也救不了"想边渲边改"）；
  而 `-b` 进程是一个独立会话，只要它是**从 pwsh 线程起的、不是从某次工具调用里起的**，
  §D.2 的"SIGTERM 回收"就不会发生（回收的是随调用一起被收掉的那一类进程）。本机实测这个姿势跑完
  220 采样 / 1280×536 / OPTIX：GUI 侧 MCP 全程可用，渲染 2.5 分钟正常出图。

  ```powershell
  # 用工具的 run_in_background 起（拿到 job id），别在 execute_blender_code 里起
  & "<BLENDER>" -b --factory-startup "<PROJ>\main.blend" --python "<PROJ>\scripts\render_final.py"
  Write-Output "[exit] $LASTEXITCODE"
  ```

  要点：
  - **`--factory-startup` 照 §F.4**（不加载 `startup.blend`，也不碰用户偏好）；
    **不加 `--python` 之外的东西、不传 `--userpref`**（§E.4）。
  - 渲染脚本**用环境变量参数化**（`RENDER_SAMPLES` / `RENDER_RES_W` / `RENDER_RES_H` / `RENDER_OUT`），
    试渲和终渲共用同一份脚本，不用改代码来回切。
  - **进度看 Blender 自己的 stdout**（`Fra:1 ... Sample 80/220 ... Remaining:01:28`），
    它就在后台 job 的输出里；再看一眼**目标 png 的大小**就够判断成不成。
  - 跑完按 §F.7 **grep `Traceback`** —— headless 渲染失败也常常给 0 退出码。
  - **新机器先量每采样成本再定采样数**（§D.4）：先用 `RENDER_SAMPLES=24` + 1/4 分辨率探一次，
    外推出整张的耗时（超预算的削减顺序见 §D.5）。

## E. Blender 重启 / 断线

- **E.1 · 重启后第一条调用必失败，原样重试一次就好**（复现过两次）。杀掉或重启 Blender
  之后的第一条 MCP 调用会报：

  ```
  Addon handshake failed: Connection to Blender lost:
  [WinError 10053] 你的主机中的软件中止了一个已建立的连接。
  ```

  原因：常驻的 `blender-mcp.exe` 手里是**指向上一个 Blender 进程的旧 socket**；新进程虽然在
  同一个 9876 端口上监听，第一条请求还是打在旧连接上（`10053` = WSAECONNABORTED，
  "软件中止了一个已建立的连接"）。
  **实测：失败那次脚本一行都没执行**（在 Blender 里查过，没有留下任何副作用），紧接着
  **原样重试即成功**。所以这时**绝不要重发破坏性脚本**（等于翻倍），先重试一次探活。
- **E.2 · 一条命令超时后，后续命令会连环超时**：服务端卡在等旧响应上，socket 要等到
  180 秒超时才会恢复同步。这种情况通常得重启 Blender 才能恢复。
- **E.3 · 关掉 Blender 可以走 MCP**：`bpy.ops.wm.quit_blender()` 能正常执行（实测干净退出、
  端口释放）。但**只在 `bpy.data.is_dirty` 为假时才不弹确认框** —— 而脚本建的东西
  **不会**把它变成真（§H.5），所以别把"退出成功"当成"用户的活没丢"。
- **E.4 · 用命令行重开 Blender：**不要给 `--userpref` 传路径**（实测踩过，进程十几秒就自己退了）。
  看起来像"指定偏好文件"的写法：

  ```powershell
  # ✗ 错的：Blender 把 --userpref 后面的东西当成"要打开的文件"
  & "<BLENDER>" --userpref "$env:APPDATA\Blender Foundation\Blender\4.5\config\userpref.blend"
  #   -> unknown argument, loading as file: --userpref
  #   -> Error: argument has no '.blend' file extension, not using as new file, exiting!
  ```

  `--userpref` 确实出现在 `--help` 里，**但那是"用默认偏好目录"的开关，不吃路径**（后面跟的
  参数会被当成文件名）。**要带路径得另走 `--env-system-prefs` 或干脆不给参数** ——
  直接 `Start-Process "<BLENDER>"` 时它自动读自己的版本目录
  （`%APPDATA%\Blender Foundation\Blender\<ver>\config\userpref.blend`），
  所以 addon 照旧在 `register()` 里自动起服务（默认端口 9876），**一条命令就把它救回来了**：

  ```powershell
  $p = Start-Process "<BLENDER>" -PassThru      # 不加任何参数
  Start-Sleep 18
  netstat -ano | Select-String "9876"           # 看到 LISTENING <pid> 才算起来
  ```

  起来后**先 `get_addon_status` 重查一遍 `telemetry_consent`**（§主文件「开工」第 1 步：
  它从不写盘，重启就翻回默认值）。
- **E.5 · 连不上的时候先确认进程还在不在，别连着重试**：上一轮渲染调用超时之后，
  我随后每条调用都是 `MCP error -32001`，最后一条变成
  `Could not connect to Blender. Make sure the Blender addon is running.` ——
  **这条其实是"Blender 已经没了"**，不是"再试一次就好"（那才是 §E.1）。
  一条 pwsh 就能分辨：

  ```powershell
  Get-Process blender -ErrorAction SilentlyContinue | Select-Object Id,Path
  netstat -ano | Select-String "9876"
  ```

  **进程不在 = 会话已经结束**（用户手动关了 / 崩了 / 被 §D.2 那类回收带走），
  这时按 §E.4 重开 + 从构建脚本重建，**别对着空气重试**（§C.1 的判据表也是这个顺序）。

## F. Windows：进程探针、恢复与代理

Windows 上 PowerShell 5.1 和 7 都可能碰上，**下面全是 pwsh 命令，没有 bash**。

- **F.1 · PowerShell 不是 bash，这几个坑先记住**：
  - **`timeout` 在 Windows 上是"睡 N 秒"的 `Timeout.exe`，不是命令超时包装器** ——
    `timeout 30 blender ...` 是错的。要限时就用工具的 `timeoutMs`，或
    `Start-Process` + `Wait-Process -Timeout`。
  - 没有 `pgrep` / `pkill` / `ps` → 用 `Get-Process` / `Stop-Process`（§F.2、§F.3）。
  - 没有 `&>>` → 用 `*>>` 或 `2>&1 | Add-Content`。
  - 路径带空格必须引号 + `&` 调用运算符（`<BLENDER>` = 你的 blender.exe 全路径，见 `01-setup-and-environment.md`「环境检查」）：
    `& "<BLENDER>" -b ...`
  - **原生程序往 stderr 写东西时，PowerShell 会把它当错误**，看起来像失败：实测 `git clone`
    进度写在 stderr，命令明明成功（检出干净、`git status` 无输出），外层却报 `[exit code: 1]`。
    **判据是 `$LASTEXITCODE` 和实际产物，不是有没有红字。**
- **F.2 · 探"在算"还是"卡死"**：`CPU` 是**累计 CPU 秒数，不是百分比**，单看没意义，
  要隔几秒采两次看增量：

  ```powershell
  Get-Process blender | Select-Object Id,Responding,CPU,MainWindowTitle
  $a = (Get-Process blender).CPU; Start-Sleep 5
  "5 秒 CPU 增量 = $([math]::Round((Get-Process blender).CPU - $a, 2)) 秒"
  ```

  实测**空闲基线**：`Responding=True`、CPU 增量 0，标题栏显示 Blender 版本号
  （版本随安装而不同，别当常量比对）。判据表见 §C.1。**`Responding` 不是卡死判据** ——
  模态操作挂起时它照样是 `True`（§B.2）。
- **F.3 · 强杀**（已排除渲染与弹窗之后）：

  ```powershell
  Get-Process blender | Stop-Process -Force     # 等价 kill -9
  ```

  或 `taskkill /F /PID <pid>`（要连子进程：加 `/T`）。重开用 `Start-Process "<BLENDER>"`
  （或开始菜单）。强杀前先看 §H.5：脚本建的东西不在"未保存修改"里，杀了就是没了。
- **F.4 · headless 重跑脚本**（改完库做回归验证就靠它）：

  ```powershell
  & "<BLENDER>" -b --factory-startup --python your_build_script.py
  ```

  - `-b` 下**纯 bpy 脚本跑得动**（实测整场重建没问题）。至于 addon 拒绝起服务、
    `bpy.app.timers` 一次都不触发这两条限制，主文件「Blender 必须以 GUI 模式运行」已经写了
    （那是"为什么 headless 只能跑同步脚本"）。
  - **`-b` 不加 `--factory-startup` 会加载用户的 startup.blend**（有些人把大场景存在里面，
    启动慢、文件还大），而且脚本一不小心就改到用户的开机场景 —— 所以回归验证一律加它。
- **F.5 · 代理（联网必看）**：**先查本机有没有代理，别猜端口**。Windows 上常见的
  Clash / v2rayN 等会把端口写进系统设置，一条命令就能读出来：

  ```powershell
  (Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings').ProxyServer
  python -c "import urllib.request as u; print(u.getproxies())"     # 或看环境变量有没有现成的
  ```

  读到的 `host:port` 就是代理（HTTP/HTTPS/SOCKS 常共用同一端口）。设好再用 `curl.exe` 下东西：

  ```powershell
  $p = "http://<host:port>"                    # 换成上面读到的值
  $env:HTTPS_PROXY = $p; $env:HTTP_PROXY = $p
  $env:NO_PROXY    = "127.0.0.1,localhost"      # 必须设，否则连本地 addon 端口都被塞进代理
  curl.exe -x $p -L -o out.zip "<url>"
  ```

  **没读到代理就直连**，不要凭空编一个端口 —— 本机有没有代理、走不走代理，逐台机器都不一样。
  实测经验：国内直连 GitHub 常常只有几十 KB/s，挂上代理能到 MB/s 级；同一个 URL 直连很慢时，
  先怀疑代理没走对，而不是目标站挂了。

  **下载慢是"要解决的问题"，不是"只能忍受的环境"，阈值按 200 KB/s 掌握**：
  持续低于这个数（实测踩过 18 KB/s）**就不要接着等**，按上面三步走一遍 ——
  查代理 → 设好 `HTTP_PROXY` / `HTTPS_PROXY` / `NO_PROXY` → 用 `curl.exe -x "$p"` 重下。
  本机挂好代理时访问外网是**很快**的，慢就说明代理没生效（或没被用上）。
  实测同一文件：18 KB/s → 8.5 MB/s（**约 470 倍**，同一台机器、同一个 URL，差别只在走没走代理）。
  - **已经在下的大文件**：先按上面的判据量一下速度，确认慢就停掉重来，别等一个要跑几小时的下载。
  - **慢的原因不止代理**：若是国内镜像 / 源本身慢，见 §G.2（指定官方源）；下载还是慢就换镜像，
    别把"慢"当成接受现状的理由。

  两个细节：`curl.exe` 是 Windows 自带的（**不是** PowerShell 的 `curl` 别名）；
  **必须加 `-L`** —— GitHub release 先回 302，不加会拿到 0 字节（实测踩过）。
  **DSH 的 `web_fetch` 不走代理**：实测抓 raw.githubusercontent.com **30 秒超时失败** ——
  要联网抓东西就用 `curl.exe -x`。
- **F.6 · 别钉 `cryptography` 版本**。网上流传的 `42.0.8` 钉法是 macOS x86_64 的特例
  （那之后没有 CPython wheel，会去源码编译 Rust）。Windows 有现成 wheel，
  **让 uv / pip 自己解析最新版即可**，钉版本反而容易钉到没有 wheel 的坑里。
- **F.7 · 自己写的 `.ps1` 运行器会「静默成功」—— 判据是日志，不是退出码**。
  实测一个 headless 运行器把 Blender 输出重定向进日志、结尾 `exit $LASTEXITCODE`，
  而 **Blender 在构建脚本抛 `AssertionError` 时照样返回 0** —— 外层打印 `exit=0`、
  一路绿到底，实际上那一批资产**一个都没建出来**。所以：

  - **跑完必须 grep 日志里的 `Traceback` / `Error`**，退出码只能当参考（这一点和
    §F.1 恰好相反，F.1 是"看着失败其实成功"，这条是"看着成功其实失败"，两头都要防）。
  - 顺带两个连带坑：`.ps1` 必须**纯 ASCII**（系统 ANSI 代码页 936 会把 UTF-8 中文读坏，
    中文注释和中文路径全变乱码）；给运行器传参数时**要传数组本身**
    （`-ExtraArgs @("a","b")`），拼成一个字符串会被当成单个参数。

