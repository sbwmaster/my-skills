# 开工准备：环境检查 / 配置在哪 / 安装与环境差异（§G、§L）/ 外部资产

> `SKILL.md` 的按需分册。§编号全局唯一，主文件里的急救索引直接按编号跳过来。
> 什么时候读：新机器、要装 addon 或配 MCP、要下外部资产。主文件：`../SKILL.md`（开工 / 红线 / 建完必须验证 / 急救索引 / 活怎么分）。

这份 skill 给多台机器用，**具体路径、硬件、代理一律不写死**。接手任务时按下面几条**现查**，
查到的值自己记住（`<BLENDER>` / `<SKILL_DIR>` 这类占位符就用查到的值替换）。

## 环境检查（完整版）

基础四条（Blender 在哪 / 在不在跑 / addon 装没装 / 有没有代理）和那段探针都在
`SKILL.md`「开工」第 3 步，**不在这里重复**。这一册只补主文件没写的：

| 要查什么 | 怎么查 |
|---|---|
| 装了几个版本（只读看一眼） | `Get-ChildItem "$env:ProgramFiles\Blender Foundation" -Directory` —— 列出即可，**除本次要用的那个版本之外一律不碰** |
| 本 skill 目录（`<SKILL_DIR>`） | 加载技能时给的 Base directory；也可以按 `**/skills/blender/scripts/bootstrap.py` 反查 |
| 临时 / 进度文件放哪 | `$env:TEMP` |

硬件相关的结论（GPU 后端、每采样成本、该不该降采样）**一律以现查到的为准**，
取舍方法见 §L.2 / §D.4。

**只读文件策略下这些探针会"假失败"，别误判成环境坏了**（实测踩过两种）：
`uv tool list` 要写 uv cache，被拒后报 `Failed to initialize cache ... (os error 5)`；
PowerShell 会落到 ConstrainedLanguage，`[System.Text.UTF8Encoding]::new()` 一类构造直接抛错，
于是中文输出全变乱码。**判据是"换个不写盘的等价做法再试"**（读目录 / `Test-Path` /
`Get-ChildItem`），而不是就此宣布 skill 装坏了。

## 配置在哪（本机位置；4.5 优先，理由见主文件「红线」）

主文件「开工」第 3 步已经给了 addon 的位置与探针，这里只列它没写的
（`userpref.blend` 的路径在 §E.4）：

| 项 | 位置 |
|---|---|
| MCP 接入 | DSH profile 的补丁文件里，条目 `mcp-blender`（`<profile>/cordis.patch.yml`） |
| MCP 服务可执行文件 | uv tool 安装的 `blender-mcp`，通常在 `~\.local\bin\`（`%APPDATA%\uv\tools\blender-mcp`） |
| dsh MCP 客户端依赖 | `~\.dsh\profiles\node_modules` 下的 `@deepseek-ai/dsh-mcp-client`（用 `next` 标签，§G.1） |
| Blender 本体 | 见上面「环境检查」；**默认不在 PATH 里**，用全路径调 |
| 本 skill | skill 目录本身（git 检出的话 `git pull` 即更新） |

依赖版本会随安装时间变，**现查**：`uv tool list`（它给的是安装版本），或看
`get_addon_status`（会把 addon 过旧的情况报出来，并给出升级指引）。
**别用 `blender-mcp --version` 查版本** —— 实测它没有版本输出，而是**直接按 stdio 起一个
常驻 server 并等客户端**（只在日志里说一句 `Blender addon on disk is current (protocol 5)`）。
照那个直觉敲下去，等于在你不想连 Blender 的时候多起一个 server，正好撞上"两个客户端抢
同一个 addon 连接 → 响应错配"。

### 装 addon 为什么必须显式给目录

命令本体（带 `--addons-dir` 的那条）与"别照抄裸命令、别设环境变量"已经写在主文件
「红线」里。这里只补**它为什么是硬红线**（看过 `addon_manager.py` 源码 + 本机实况，不是推测）：
`install_addon()` 在没给目录时，先 `discover_blender_addon_dirs()` 扫
`%APPDATA%\Blender Foundation\Blender\` 下**每一个**版本目录（按名字**倒序**，本机 `5.0` 排在 `4.5` 前），
然后**优先挑"已经装了 MCP addon 的那个目录"**（`existing[0].parent`，找不到才取 `dirs[0]`），
最后 `shutil.copy2` **覆盖**该目录下所有 `bl_info` 名字匹配的 addon 文件，**只留一份 `.bak`** ——
它没有版本参数，也不认"我只想装 4.5"。本机 4.5 与 5.0 的
`scripts\addons\blender_mcp.py` **两份都在**，所以裸装 `install-addon` 会打到 5.0：
而 5.0 是用户自己的主力环境（`extensions\user_default\` 下装着 BoxCutter / HardOps / MagicUV 等），
把面向 4.5 的 addon 塞进去、还只留一个 `.bak`，代价很高。

## G. 安装配置（一次性踩完的）

- **G.1 · npm 的 `latest` 标签是陷阱**：`@deepseek-ai/dsh-mcp-client` 的 `latest` 是旧的
  `0.0.1-rc.1`（peer 依赖对不上）。要用 **`next` 标签**下的版本。
- **G.2 · uv 安装要指定官方源**：`$env:UV_DEFAULT_INDEX = "https://pypi.org/simple"`
  （某些配置里默认指向国内镜像，装出来的东西可能不是你要的版本）。
- **G.3 · addon 自己的 socket 必须开着**（默认端口 `9876`）—— MCP 也是通过它连 Blender 的。
  删掉自写的 socket 客户端没问题，但**不能禁用 addon 的服务**。
- **G.4 · 代码被 "Rejected by safe mode" 拒了**：服务端有个可选的 AST 白名单
  （环境变量 `BLENDER_MCP_SAFE_MODE`，默认关闭）。一旦用户打开，`exec` / `open` / `os` /
  `subprocess` / 网络 / 定时器 / 驱动 / 注册类全被拦，报错会写明原因。这是用户侧开关，
  **你改不了，也不要试图绕过** —— 照它的限制重写脚本（`bpy` / `bmesh` / `mathutils` /
  纯 Python 标准库，以及渲染、保存、导入导出操作是允许的），或者请用户关掉它。

## L. Blender 构建与环境差异（不同机器表现不一样）

- **L.1 · 引擎枚举里找不到 CYCLES，不代表不能用**：

  ```python
  [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
  # 枚举里可能只有 EEVEE —— 别据此下结论
  import addon_utils
  is_enabled, is_loaded = addon_utils.check("cycles")     # check() 纯读，不碰偏好
  if not is_loaded:
      # 只有真的没加载才启用；default_set=False 是硬要求（见下）
      addon_utils.enable("cycles", default_set=False, persistent=True)
  bpy.context.scene.render.engine = "CYCLES"     # 仍可赋值，且真能渲出图
  ```

  **别信 `enum_items`，别因为枚举里没有就放弃 Cycles** —— 先试着启用 + 赋值，
  再渲一张小图（64×64 / 4 采样就够）验证，而不是提前放弃。
  启动时还可能看到后端初始化警告，例如
  `cycles | WARNING HIPEW initialization failed: Error opening HIP dynamic library` ——
  `HIP` 是 AMD 的后端，机器上没有对应硬件就会报这句，**无害，别去追**。

  - **先查后启 + `default_set=False` 是硬要求，不是风格问题**：`addon_utils.enable()` 的
    `default_set=True` 会走 `_addon_ensure()` 去改 `preferences.addons`，**直接置脏用户偏好**；
    而 Blender 退出时只要 `U.runtime.is_dirty` 为真就会自己写 `userpref.blend`
    （现行 `wm_init_exit.cc` 的 `WM_exit_ex()`，条件是
    `U.pref_flag & USER_PREF_FLAG_SAVE` 且 `G_FLAG_USERPREF_NO_SAVE_ON_EXIT` 未置位）——
    **你根本不用调 `save_userpref()`，盘照样被写**。
  - **`check()` 是纯读的**，返回 `(loaded_default, loaded_state)`：前者是"偏好里记着启用"，
    后者是"这个会话里已加载"。**判据用后者** —— Cycles 是核心 addon（出厂即启用），
    正常机器上 `is_loaded` 为真，这段就是彻底的空操作；**只有用户手动禁用过 Cycles 时
    才会真去启用**，而且 `default_set=False` 保证这次启用**不写进他的偏好设置**，
    出这个会话就消失（要让渲染器配置本身持久生效，那是改配置，按主文件红线**先问用户**）。
  - **顺手删掉 `default_set=True` 的写法**（旧版本文里就是它）：那正是"改用户偏好"的路径，
    和主文件红线、§R.1 是同一个约束。
  - **`persistent=True` 只影响本会话**：它设的是内存里的 `mod.__addon_persistent__`
    （让 cycles 在加载新文件后仍保持启用），**不落盘、不碰偏好**，可以留。
- **L.2 · 有独显不等于在用独显**：设备枚举里通常同时列出 GPU（`CUDA` / `OPTIX` / `HIP` /
  `METAL` / `ONEAPI`）和 CPU，而 `compute_device_type` 默认是 `NONE`，也就是**照 CPU 渲**。
  **具体有哪些设备、差多少倍，逐台机器都不一样** —— 先枚举（§D.4），再实测比一比，
  然后才决定切不切、切哪个后端。
- **L.3 · 三个资产集成默认全关**（`blendermcp_use_polyhaven` / `use_sketchfab` /
  `use_polypizza` 通常为 `False`），开关只在 Blender 的 N 面板里，MCP 改不了。
  替代路线见下面「外部资产与 AI 生成」。

## 外部资产与 AI 生成

这些是独立的 MCP 工具，不用自己写下载逻辑：

| 来源 | 工具 |
|---|---|
| Poly Haven（HDRI / 贴图 / 模型，CC0） | `search_polyhaven_assets` → `download_polyhaven_asset`，贴图用 `set_texture` |
| Sketchfab | `search_sketchfab_models` → `get_sketchfab_model_preview` 看图 → `download_sketchfab_model` |
| Poly Pizza（低模） | `search_polypizza_models` → `download_polypizza_model` |
| AI 生成 | `generate_hyper3d_model_via_text/images`、`generate_hunyuan3d_model` |

用之前先查 `get_*_status`。**集成关着不必打断用户**（§L.3）：Poly Haven 有公开 API，自己下更可控：

- 目录：`GET https://api.polyhaven.com/assets?t=textures`
- 文件：`GET https://api.polyhaven.com/files/{asset_id}`
  → 结构是 `{贴图名: {分辨率: {格式: {url, size, md5}}}}`（**三层**，
  分辨率在贴图名下面，别按两层解析）
- 必须带 `User-Agent`，否则 **403**；2K jpg 一套 6 张，约 10-25 MB；下载走代理（§F.5）

接线：`Diffuse → Base Color`、`nor_gl → Normal Map`、`Rough → Roughness`、
`arm` 用 Separate Color 拆（**R=AO, G=Roughness, B=Metallic**），并给所有贴图设
`projection='BOX'` —— 这样**不用展 UV** 也有正确尺度。
（`bmat` 的贴图集路径与 `manifest.json` 格式见主文件「技能自带 5 个库」。）

## 参考实现（别人机器上的东西）

**通用库就在本 skill 的 `scripts/` 下**（`bkit` / `bterrain` / `bmat` / `batmo` / `bcamera`），
它们已经和具体场景解耦，换项目直接 import。

别人机器上可能存在一份用这些库搭出来的完整场景（资产布局、刚性分组、`audit()` 自检、
定时器异步渲染那一套）。**它在这台机器上不一定有**，别去找、也别指望它：

- 用户自己的 `startup.blend` 里可能就有大场景 —— 那是**开机启动文件**，不是普通工程文件
  （别碰它的理由与后果见主文件「不碰用户的任何既有配置」）。要拿它试验，
  先 `save_as_mainfile(copy=True)` 存副本，或者干脆 `-b --factory-startup` 另起干净会话（§F.4）。
- 如果场景确实在，它当初的设计（刚性分组、世界坐标碎片场、`K.audit()` 自检、定时器异步渲染）
  就是 §H–§N 那些教训的来源；**要照着重做，就照 §O 的顺序来**，别直接在 startup 场景上动刀。
- 想统计现有场景结构，自己在 `execute_blender_code` 里遍历（判据与写法见主文件「建完必须验证」）。

**不要另写一套 socket 直连客户端**（某些机器上曾经有过，已按要求删除）—— 那是 MCP 的
真子集，而它绕不过的死结是：`--background` 下 `bpy.app.timers` **根本不跑**（§F.4），
addon 的"队列 + 定时器"分发会永久卡死，得自己写单线程 TCPServer 绕过分发。这个坑不必再踩。
