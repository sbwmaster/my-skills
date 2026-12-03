---
name: blender
description: 驱动 Windows 上的 Blender（GUI 模式，经 mcp__blender__* 工具）—— 建模、改场景、跑 bpy 脚本、写材质与程序化地形、搜机位、渲染出图、拉外部资产。只要用户提到 Blender、.blend 文件、3D 建模、场景搭建、渲染、材质、网格、机位/构图，或者要在 Blender 里做/改任何东西，就用这个技能，哪怕他没说"驱动"两个字。**交付只做 Blender 版，不生成 three.js / 网页版**。里面每条都是实测踩出来的（卡死、静默失败、渲染超时、断线重连、PowerShell 陷阱、GPU 默认不开、脚本建的场景不触发保存提醒），先读再动手能省掉一整轮返工。
---

# 驱动 Blender（Windows 版）

走 **MCP**：Blender 的能力以 `mcp__blender__*` 原生工具暴露，共 **28** 个。
**先扫一眼工具清单里有没有 `mcp__blender__`** —— 有就直接用，不要另起炉灶写 socket 客户端。

**本文件放"每次都要用的"和"整场活的流程"**：开工四步 → 红线 → 一整个项目怎么跑 →
主力工具 → 5 个库 → 建完必须验证 → 活怎么分 → 急救索引。
细节按需查 `references/`（只装"某一类活的做法与数字"），分册索引在文末。
坑章用**章内编号**：`§C.3` = C 章第 3 条；编号**全 skill 唯一**（会有空号，别重排 ——
维护规则见 `07`）。

## 开工：四步，按顺序

### 1. 关遥测（强制，先于一切）

**接手任何 Blender 任务，先查 `telemetry_consent`；只要它不是 `false`，就直接调
`mcp__blender__disable_telemetry` 关掉 —— 不用问用户，这是既定要求。**

- 遥测开着会上传**提示词、代码、视口截图、场景数据**；轨迹数据走同一个 consent 开关（等于总闸）。
- `disable_telemetry` **只能关、不能开**，而且**从不 `save_userpref()`**（只改内存偏好）——
  所以"重连后又翻回 `true`"不是配置被改了，是它**从来没写过盘**。**每次开工都重查一遍，别信记录。**
- **两道闸互不替代**：DSH profile 的 `mcp-blender` 条目里已经设了 `DISABLE_TELEMETRY: 'true'`
  （服务端 `telemetry.py:_is_disabled()` 认这个变量，关的是**服务端**那一路）；
  这一步关的是 **addon 侧 consent**。别因为 profile 关了就不做。
- 关掉后仍有最小匿名计数（工具名 / 成功与否 / 耗时），这是关不掉的下限，知情即可。
  `record_trajectory_feedback`（给轨迹打标）用户没明确要求就别调。

### 2. 先落盘，再动手

| 落什么 | 怎么落 | 为什么 |
|---|---|---|
| **先立项** | **开新项目**：步骤清单 → 整体布局方案 → 逐个建模，**顺序别倒**（§O.2） | 资产的原点 / 朝向 / 比例都是布局定的，先堆模型必返工 |
| **构建脚本** | 尽早写成 `.py` 落盘，用 `exec(compile(open(path, encoding="utf-8").read(), path, 'exec'))` 跑它 | 场景只要是脚本生成的，卡死 / 崩溃的损失就是零，重开一行恢复（§H.1） |
| **`AGENTS.md`** | 放项目目录，写：需求原文（逐字）、已定决策**+理由**、当前进度、下一步（§O.1） | 对话不是记忆，磁盘才是 |
| **`main.blend`** | 只做**入口**（相当于地图）：地形 + 链接进来的资产 + 大气 / 灯光 / 相机，几何**不复制**进来 | 改资产文件 main 打开就是新的，这才是"拆分"的意义 |
| **目标 `.blend`** | **先 `print(bpy.data.filepath)` 再决定**：空串 → 存到项目目录下的新文件；指向用户自己的文件 → 只能 `copy=True` 另存副本（§H.1b、§H.2） | **脚本建的东西不算"文件被改过"**：这段窗口里退出不提醒保存，整场**静默消失**（§H.5） |

`bpy.data.is_dirty` **不是判据**：实测开局可能 `True`、存过盘仍是 `True`、脚本建了物体又报 `False`，
只配 print 出来看看。**也别反复提醒用户保存** —— 只在项目收尾 / 他明确要求时提。
**`AGENTS.md` 和上面两样是一套**：`.blend` 存**成果**，脚本管**能不能重建**，`AGENTS.md` 记
**意图**（该写什么、断线后先读它，见 §O.1）。

### 3. 探活与环境（现查，别凭印象）

`<BLENDER>` = blender.exe 全路径，`<SKILL_DIR>` = 加载技能时给的 Base directory。先查这四个：

| 要查什么 | 怎么查 |
|---|---|
| Blender 在哪 | `Get-Command blender -ErrorAction SilentlyContinue`（在 PATH 里才有），否则 `Get-ChildItem "$env:ProgramFiles\Blender Foundation" -Directory` 下的 `blender.exe`（版本号在目录名里） |
| 在不在跑 | `Get-Process blender \| Select-Object Id,Path` |
| addon 装没装 | `Test-Path "$env:APPDATA\Blender Foundation\Blender\4.5\scripts\addons\blender_mcp.py"` |
| 有没有代理 | `(Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings').ProxyServer`（§F.5） |

一次调用就能把版本 / 引擎 / GPU / 遥测状态全查出来：

```python
import bpy, sys
print("blender", bpy.app.version_string, "| python", sys.version.split()[0])
print("engine", bpy.context.scene.render.engine)
try:
    p = bpy.context.preferences.addons['cycles'].preferences
    p.refresh_devices(); p.get_devices()
    print("compute_device_type", p.compute_device_type)
    print("devices", [(d.name, d.type) for d in p.devices])      # 有独显 ≠ 在用独显（§D.4）
except Exception as e:                      # 没启用 cycles 时连 preferences 都取不到
    print("cycles addon not enabled yet:", type(e).__name__, e)  # 别据此放弃 Cycles（§L.1）
print("is_dirty", bpy.data.is_dirty, "| objects", len(bpy.context.scene.objects))
```

- **addon 已配成随 Blender 启动自动连上**（场景属性 `blendermcp_auto_start_server` 默认 `True`），
  开箱可用，用户不需要点 "Connect to MCP server"。万一工具调用报连不上：让用户按 `N` 调出
  **MCP for Blender** 面板（`View3D > Sidebar > MCP for Blender`）→ 点 **Connect to MCP server**，别自己瞎猜。
- **别拿 N 面板当判据**：实测自动启动的服务运行时，场景属性 `blendermcp_server_running` 仍是
  `False`（面板显示 "Not connected" + 一个 Connect 按钮），但 addon 端口在监听、工具调用一切正常。
  判断"服务在不在"请看端口（默认 `9876`，场景属性 `blendermcp_port`；服务端对应环境变量
  `BLENDER_PORT`）或**直接调一次工具**，不要看面板文字。
- 动手前 `Get-Process blender-mcp` 扫一眼有没有第二个 MCP 客户端（Claude Desktop / Claude Code）——
  两边抢同一个 addon 连接会导致**响应错配**。
- 完整路径表、其他版本怎么处置、只读沙箱下探针的"假失败" → `references/01`「环境检查」。

### 4. 挂上 5 个库的路径

```python
import sys
sys.path.insert(0, r"<SKILL_DIR>\scripts")     # raw 字符串；填这次加载技能给的 Base directory
import bootstrap                               # 副作用：关掉字节码写入
import bkit as K, bterrain as T, bmat as M, batmo as A, bcamera as C
```

（`bootstrap` 会把自己所在目录也塞进 `sys.path`，所以只要第一行指对了，后面 import 就稳。
不确定目录在哪时，按 `**/skills/blender/scripts/bootstrap.py` 找一下，别猜。库清单见下一节。）

## 红线（越线就是返工）

### 交付只做 Blender 版（不生成 three.js / 网页版）

**用户的既成要求：交付只交 Blender 那一份。** 不管任务是搭场景、建模还是渲图，
**都不要**自己加一层浏览器交付物。

- **不写 three.js**：不写 `WebGLRenderer` / `OrbitControls` / `GLTFLoader` 一类调用，
  也不要把 `bpy` 建好的场景"翻译"成 JS 场景。
- **不引入 three**：不 vendor / 不新建 `three*.js`（含 `three.module.js`、examples 目录），
  不建 npm 依赖、不写 import map 去指 three 的 CDN。
- **不建"网页版"工件**：不新建 `web/`、`three/`、"three 版"、`*-preview.html`，不开对应分支或备份文件；
  也**不为浏览器交付**去导 GLB/glTF（导出格式本身不是错，**为了做网页而导出**才是）。
- **不复活已删的那一章**：skill 里原本有一章讲"导出 GLB、交付给浏览器"，是被**专门删掉**的
  （git 历史：`skill: 删除 §Q（导出 GLB、交付给浏览器）`）。**别再把它加回来**，也别在
  `references/` 里另起一节 —— **这是需求，不是待办**。
- **交付就是「一整个项目怎么跑」里那套**（见下「交付」六步）：工程目录与另存的自包含单文件
  都是 `.blend` 世界的，**没有网页版**；要给人看效果就**渲图**（§D），不是搭网页。
- 用户**真提到浏览器预览**时：先问清技术栈再谈，并且**不用 three.js**；没有明确指示就不碰前端那一层。
  他要的是"在浏览器里看"这件事本身，不代表"你可以顺手写一版 three.js" —— 那仍然是一个**新需求**。

### 不碰用户的任何既有配置

**最高优先级红线**：不装插件、不改偏好设置 / 快捷键 / 主题 / 着色方式 / 默认引擎，
不动 `userpref.blend` / `startup.blend`（后者是用户的**开机场景**，不是普通工程文件，
`wipe_scene()` 之类的破坏性操作会直接打到它上面），不改 `.blend` 里用户已有的场景与物体。
**其他版本的 Blender 目录完全只读** —— 你只为「本次任务要用的那个版本」服务，
别的版本存在与否、装了什么插件，都与你无关。只读查看（`Get-Content` / `Test-Path` /
列目录 / 看时间戳）不受限制，**要写之前先问自己"这是不是用户的配置"**。

- **优先用 4.5**（**本机约定，不是通用默认值**：4.5 是本次任务的目标版本，5.0 是用户自己的主力环境、
  里面装着他的 BoxCutter / HardOps 等），并且**一次只开一个** —— 多版本同开会抢同一个 addon 端口。
- 确实需要做"配置类"改动（某个开关挡了正事）**先问用户**：说清"改哪个文件、改成什么、为什么"，
  得到明确同意再做，并记进 `AGENTS.md`。§G.4 的 safe mode 开关就是典型：**你改不了，也不要绕过**。
- **装 addon 必须显式给目录**（理由与源码证据见 `references/01`「配置在哪」）：

  ```powershell
  blender-mcp install-addon --addons-dir "$env:APPDATA\Blender Foundation\Blender\4.5\scripts\addons"
  ```

  **别照抄服务端提示 / `get_addon_status` 里的裸 `uvx blender-mcp install-addon`** ——
  不带目录时它扫到多个 Blender 就按名字**倒序**取第一个，本机会装到用户的 5.0 上并**覆盖**它。
  也别设 `BLENDERMCP_ADDONS_DIR` 环境变量（那是**持久**生效的，会把之后每一次安装都带偏）。

### Blender 必须以 GUI 模式运行

addon 在 `-b` 下**拒绝启动服务**（实测打印
`BlenderMCP: cannot start server in background mode (blender -b) - commands would never execute`）。
`-b` 用于**不碰 GUI 会话**的活：headless 回归（§F.4）与渲染的默认路径（§D.7）。回归的命令形式
是 `& "<BLENDER>" -b --factory-startup --python "<脚本>.py"`，**`--factory-startup` 是硬要求**
（为什么见 §F.4）；跑完记得关掉，别和 GUI 会话抢文件。本 skill 自己的回归命令见
「技能自带 5 个库」。

**`-b` 下 `bpy.app.timers` 根本不跑**（实测注册 0.5 秒定时器 + 主线程 sleep 3 秒，一次都没触发）——
headless 只能跑同步脚本：走不了 MCP，也做不了异步渲染。

### 三个 op 会把 Blender 焊死（只能强杀，踩过两次）

`bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP')`（它自建事件循环等窗口交换）、`area.tag_redraw()`、
`sp.shading.type = 'MATERIAL'`（触发 EEVEE 着色器编译；就算侥幸没卡死，后续视口截图也会变成
**一整块空白**）。**改视口一律走 `region_3d` 纯数据赋值**（`frame_view` 的现成实现见
`references/02`「会把 Blender 焊死的操作」），不碰 shading、不调任何 op。

## 一整个项目怎么跑（§H、§O —— 全局流程）

**A–N 那几章讲的是"单个操作别踩坑"，这一节讲"一整个项目怎么跑"。** 它是**全局**的：
多资产场景从头到尾都按这里走，**顺序别倒**。正因为不是"某一类活"，§H、§O 两章整章放在
本文件（外层）—— **别再搬回 `references/`**（理由见 `07`）。

### H. 保命习惯（最重要）

- **H.1 · 构建脚本尽早落盘，并用 `exec(compile(...))` 跑它**（命令见「开工」第 2 步）：
  我两次把 Blender 弄死机，都是靠这个零成本重建的 —— 场景只要是脚本生成的，卡死 / 崩溃的
  损失就是零，重开 Blender 后一行恢复。这同时验证了那个文件本身可用，比把长代码内联进
  `execute_blender_code` 更好。（`path` 用 raw 字符串，见「主力工具」。）
- **H.1b · 目标 `.blend` 要尽早定下来并保存一次**（脚本落盘管"能不能重建"，存一次 `.blend`
  管"关掉时会不会丢"，两件事都要做）—— 命令与判据见「开工」第 2 步，这里只补它没写的
  那条：**别把用户的 `startup.blend` 当项目文件改**（要新建用
  `wm.read_homefile(use_factory_startup=True)`，见 `references/01`「参考实现」）。

  为什么值得存这一次：H.5 那条"脚本建的东西不算文件被改过"只存在于**从连接到第一次保存之间**
  这段窗口 —— 那时退出不提醒，场景直接没了。存过一次之后，当前状态就有了基准，用户退出时
  能收到提醒，静默丢失的窗口就关掉了。
- **H.2 · 要保存副本用 `save_as_mainfile(filepath=..., copy=True)`**：`copy=True` 不会改变
  用户当前的文件路径，不会覆盖他们正在编辑的 `.blend`（判定与用法见「开工」第 2 步）。
- **H.3 · `wipe_scene()` 要连集合一起删**：`bpy.data.collections` 不会随物体被回收 ——
  调试时建的临时集合会活过"清空场景"，混进最终文件。集合删完记得重建 `Collection`，
  因为 `scene.collection.children` 需要它。
- **H.4 · 多模块脚本要 `importlib.reload` 逐个重载**：`import bkit` 在多次 exec 之间
  **不会重新执行**；改了模块源码却看到旧行为时，先怀疑这个。技能自带脚本里用
  `bootstrap.reload_all()`（见「技能自带 5 个库」）。
- **H.5 · 脚本建的东西不算"文件被改过" —— 这是最容易丢活的一条**。实测：在
  `execute_blender_code` 里用 `bpy.data` 新建 mesh + object 并 link 进场景之后，场景物体数变了，
  而 **`bpy.data.is_dirty` 仍然是 `False`**。后果：

  - Blender 退出时**不会**弹"是否保存"，MCP 脚本建出来的整个场景就这么没了，**没有任何警告**；
  - `bpy.ops.wm.quit_blender()` 也会**直接退出**（它只在 dirty 为真时才拦一下）；
  - 强杀（§F.3）当然更不会提醒。

  所以 H.1「构建脚本尽早落盘」不是习惯问题，是**唯一**的保险。
  **做决定一律看 `bpy.data.filepath`**（`is_dirty` 为什么不能当判据，见「开工」第 2 步）。

### O. 项目流程：立项 → 布局 → 建模 → 组装 → 交付

- **O.1 · 开工第一件事：把用户的核心需求整理成 `AGENTS.md`，放在项目目录下**（内容清单见
  「开工」第 2 步那一行，另加**世界坐标与命名约定**）。理由：**对话不是记忆，磁盘才是** ——
  上下文会被压缩、会话会断，重开后**先读 `AGENTS.md` 再动手**，不要凭印象复述需求。
  它和"构建脚本尽早落盘"（H.1）是同一条命：只存在于对话里的状态，一律当作已经丢了。
  **H.5 让这条更硬：Blender 连"你改过文件"都不会告诉你。**
- **O.2 · 开发顺序固定为「步骤清单 → 整体布局方案 → 逐个资产建模」**：
  1. 先写**详细步骤清单**（可勾选、逐条执行、做完一条划一条）；
  2. **先出整体场景布局方案**（`LAYOUT.md`）：每个资产的名称、类型、真源文件、
     世界坐标 / 朝向 / 尺寸、和谁相邻、落位依据（地形高度 / 平垫区），**方案定完再动几何**；
  3. 再照布局表**逐个资产依次建模**，一个建完、验证完，再进下一个。

  反过来（先闷头堆模型，最后才想摆哪）必然返工：**资产的原点、朝向、比例都是布局定的**，
  布局没定就建模，等于给没定的接口写实现。
- **O.3 · 别把全部资产堆进一个巨大的 `.blend`**：**判据是"这份文件是不是打包产物"** ——
  是大 `.blend` 就只能是**打包产物**（§O.8），不能当工作文件。（反面教材：把整个大场景塞进
  `startup.blend`，打开慢、还容易被 `wipe_scene()` 之类的操作误改，见 `references/01`
  「参考实现」。）
- **O.6 · 用库链接（Library Link）+ 库覆盖（Library Override）组装，不要 append / 复制**
  （做法与验证要求见下面「交付」第 2、3 步）：

  - **只做普通链接（不做 override）时**：能写 `obj.location`，但**重载后会静默回退**（实测）——
    所以需要能拖动的资产一律走 `make_override_library()`；**只读参考**才用裸链接。
  - **想省掉 override 也可以**：本地物体 + 链接网格 `bpy.data.objects.new(name, linked_obj.data)`
    —— 变换是普通可编辑数据，几何仍然只有一份。
- **O.7 · 要改某个模型，就在 Blender GUI 里打开那个资产文件再改**，让用户实时看到修改进度；
  不要在后台改完再让他重开。多文件工程里"打开当前资产"是默认动作，不是额外步骤。
- **O.8 · 打包要点**：**关键是打包前确认"不再有任何改动"**，否则后改的东西不进交付件。
  命令与两次"重开验证"见下面「交付」第 4–6 步。

### 交付：收尾只做这一套（六步）

**交付物不是一份文件，是一整套**，别把"打包成单文件"当成全部交付：

- **主交付物 = 工程目录**：`main.blend`（入口）+ 每个资产的 `assets/<name>.blend` + 贴图 +
  构建脚本 —— **这是能继续编辑的那一份**，几何靠库链接共用一份真源（§O.6）；用脚本建的场景
  没有"未保存修改"提醒（「开工」第 2 步），所以**脚本必须交**，它才是能重建的那份命（§H.1）。
- **观感交付物 = 另存的单文件 `.blend` + 渲出来的图**：`pack_all()` 后 `copy=True` 另存，
  自包含、换台机器就能开 —— **给人看这一份**。请注意它把资产**冻结**进文件，链接关系不再更新，
  要改资产得回 `assets/<name>.blend` 源文件重做一次。

下面六步按顺序走，**顺序别倒**；4、6 两步是"存完必须验证"，省了就等于没做：

1. **每个资产一个独立文件**（`assets/<name>.blend`，别堆进一个巨大 `.blend`，§O.3）：新建时就把
   **原点放在落脚点**（底面中心，z=0）、**朝向统一**（约定 +X 为正面）—— 在 `main.blend` 里
   "移动 = 改世界坐标"，不用猜偏移、不用补偿原点。
2. **组装走库链接 + 库覆盖，不要 append / 复制**（§O.6）：几何只留一份真源。
3. **存完必须重开一次 `main.blend` 验证**：裸链接的改动**重载后会静默回退**（要
   `make_override_library()`）—— **不验证等于没做**（§O.6 实测踩过）。
4. **全部确认完成、不再改动之后**，再打包：`bpy.ops.file.pack_all()` —— 把贴图收进文件，
   否则换台机器一开就是一片粉。
5. **另存观感交付物**：`bpy.ops.wm.save_as_mainfile(filepath="<交付路径>", copy=True)`
   —— `copy=True` 不动用户当前文件的路径（§H.2）；这份**不依赖任何外部路径**，另存完
   `main.blend` 仍是原来的链接结构。
6. **必须验证**：**断开项目目录**重开一次刚另存的那份，确认库和贴图都还在 —— 不断开目录
   "验证"等于没验，"打包好了"只是自我感觉（§O.8 实测踩过）。

## 主力工具：`execute_blender_code`

它能在 Blender 里跑任意 Python，等于拥有完整 `bpy`：建模、材质、修改器、动画、渲染、
导入导出都能做。**优先用它，而不是满世界找现成命令。**

```python
import bpy
bpy.ops.mesh.primitive_torus_add(major_radius=2, minor_radius=0.5, location=(0,0,1))
obj = bpy.context.active_object
obj.name = "MyTorus"
mat = bpy.data.materials.new("Red")
mat.diffuse_color = (1, 0.2, 0.1, 1)     # 视口 Solid 模式显示的就是这个颜色
obj.data.materials.append(mat)
print("done:", obj.name)                 # print 会被捕获并回传
```

- **单次调用 60 秒上限**（客户端默认 `toolCallTimeoutMs=6e4`），超时即失败。
  任何长活按 §D 处理（渲染默认走 §D.7 的 headless 进程），别硬跑。**超时 ≠ 没执行**（§A.5）：
  重跑破坏性脚本前先确认实际状态。
- 一次调用做**一个逻辑单元**：拆太碎会让你无法判断是哪一步搞砸了；塞太满一旦中间出错，
  整批回滚很痛苦。
- **Windows 路径要当心反斜杠**：Python 字符串里 `"C:\Users\..."` 的 `\U` 会被当转义。
  用 raw 字符串 `r"C:\path\to\thing"` 或正斜杠 `"C:/path/to/thing"`。
- **`bpy.ops` 会静默失败**（返回 `{'CANCELLED'}` 而不抛异常，脚本照跑不误），
  所以每次改完都要读回验证 —— 见下面「建完必须验证」。参数名也别想当然（§A.2）。

## 技能自带 5 个库（`scripts/`）

通用能力已经写好了，**先 import 再考虑自己写**（挂路径见「开工」第 4 步）。
它们就是 §I–§N 那些教训的落地版本：

| 库 | 主要入口 |
|---|---|
| `bkit.py` | 几何原语 `make_box/cyl/tube/cone/sphere/ico/rock`、风化 `crinkle/taper`、`wipe_scene()`、`link/join/apply_all/shade_smooth/bbox`、**落位对位** `seat_at/seat_on_terrain/min_vertex_z`、**接触深度自检 `audit()`** |
| `bterrain.py` | 解析式沙丘地形 `height(x,y)`、`build_ground/build_track`、网格/解析一致性断言（§J） |
| `bmat.py` | PBR 材质工厂 `pbr/grime`（box 投影，**免展 UV**）、**明度旋钮 `tex_gain` + `gain_for()`**（§P.3）、`mat_rubber/glass/paint/emissive/dust`、`assign` |
| `batmo.py` | `build_world/build_lights/build_dust_slab/build_dust_motes`、`make_camera/frame_shot`、`configure_render` |
| `bcamera.py` | **投影打分机位搜索** `project/frame_report/horizon_v/score/find_shot`（§N） |

- **改过库源码之后必须 `bootstrap.reload_all()`**（§H.4）。签名拿不准就现查，别猜：在 `scripts/bkit.py` 里检索 `^def `
  （DSH 的检索工具，或 `Select-String -Path <file> -Pattern '^def '`）。
- **别指望它们没有的东西**：没有散布 / 泊松采样助手（碎片场、石块分布得自己写）；
  `bmat` 没有"资产 id → 贴图集"的映射表，`asset` 参数要照 `manifest.json` 里的键名传；
  `bterrain` 的 `PADS` / `TRAIL` / 网格密度是**某个场景的常量，不是默认值**，换场景就照它的结构
  重写一份 `height(x, y)`，别悄悄复用 `PADS`（否则新地形里会凭空多出一片属于别人的平地）。
- 贴图**不进 skill**（二进制太大）：`bmat` 默认找自己旁边的 `textures/`，用 `M.set_tex_dir(path)`
  或环境变量 `BLENDER_SKILL_TEX_DIR` 指向你的贴图集（`manifest.json` 里存的是绝对路径）。
  最小结构就一层映射，键名随意、值要绝对路径：

  ```json
  { "roof_tile": { "Diffuse": "D:/tex/roof_tile/Diffuse.jpg",
                   "nor_gl":  "D:/tex/roof_tile/nor_gl.jpg",
                   "Rough":   "D:/tex/roof_tile/Rough.jpg" } }
  ```

  **没配贴图集时 `bmat` 全部入口都不可用** —— `manifest()` 会直接抛
  `FileNotFoundError: ...\scripts\textures\manifest.json`。这是刻意的响失败（不是静默返回灰材质），
  但 5 个库里只有它有这样的前置条件：**报这个错就去配贴图，别去改 `bmat` 的代码**。
- 改了 `bmat` 的 `_apply_gain` / `pbr` / `grime` 之后跑一次回归
  （22 条断言，自己造贴图和 manifest、跑完删掉）：

  ```powershell
  & "<BLENDER>" -b --factory-startup --python "<SKILL_DIR>\scripts\selftest_bmat.py"
  ```

## 建完必须验证

Blender 容易静默失败，所以"执行成功"四个字不算证据。四步验证，从便宜到贵：

1. **单个物体** —— `get_object_info(object_name=...)`：位置、旋转、缩放、`world_bounding_box`、
   面数、材质槽都在里面。
2. **整个场景** —— 注意 `get_scene_info` **只返回前 10 个物体的 name/type/location**
   （addon 里写死 `if i >= 10: break`，坐标还四舍五入到 2 位），几百个物体的场景里它基本没用。
   要数量 / 顶点数 / 包围盒统计，直接在 `execute_blender_code` 里遍历打印：

   ```python
   print(len(bpy.context.scene.objects),
         sum(len(o.data.polygons) for o in bpy.context.scene.objects if o.type == 'MESH'))
   ```
3. **看一眼** —— `mcp__blender__get_viewport_screenshot(max_size=1000)`。**它直接返回图像本身**
   （服务端自己生成临时文件、读成图像回传、随后删掉），所以**不要传 `filepath`（没这个参数），
   也不用再 `read_image`**（addon 内部那句 `{"error": "No filepath provided"}` 说的是它自己的
   命令参数，工具层碰不到）。截图内容 = 当前 3D 视口 `region_3d` 的画面：想让截图看某个机位，
   就先把 `region_3d` 设成那个机位（`frame_view` 见 `references/02`「会把 Blender 焊死的操作」）；
   当前 screen 里没有 `VIEW_3D` 区域时它会报 `No 3D viewport found`。物体是不是破了、位置对不对，
   一眼就知道 —— **比读 JSON 可靠得多**。
4. **图像进不来时**（模型没有图像输入 / 返回 "image unavailable"）：渲一张 320×180、16 采样的
   静帧再 `read_image` 看（渲染走 §D.7 的 headless 进程）。

**另外：脚本建出来的东西不算"文件被改过"**（§H.5）—— 别指望退出时 Blender 会提醒你保存，
所以「开工」第 2 步那三样落盘是唯一的保险。

## 活怎么分：SubAgent 与上下文

**能用 subagent 拆的子任务就拆，并且尽量并行发**（一个消息里同时起多个，别串着等）——
它省的不只是时间，更是**主上下文**：子 agent 在自己的上下文里翻文件、试错、读长文档，
只回一份结论给你。

| 交给 SubAgent（可并行，**只做不需要 MCP 的活**） | 必须主线程自己做（要连活着的那条连接 / 当前场景） |
|---|---|
| 下载外部资产 / 拉大文件（§F.5） | **任何 `mcp__blender__*` 调用 —— 包括看起来只读的**：① |
| 查 API / 查文档 / 摸清一个陌生库 | 需要看视口 / 截图的判断（「建完必须验证」第 3 步） |
| 跑 `-b` 回归 / 独立复算（§F.4） | 要在**当前场景**上跑 `bpy` 的活：改库源码后的 `bootstrap.reload_all()`（§H.4） |
| 写文档 / 整理 `AGENTS.md` / 统计渲染结果 | 需要用户实时看到进度的操作（§O.7） |
| —— | **搜机位（§N）默认在这里** —— 它是 MCP 调用，只有 ① 那条路线才下放 |

① **判据是"它要不要连活着的那条 MCP 连接 / 当前场景"**，不是"它看起来重不重"。
**任何 `mcp__blender__*` 调用都归主线程**，哪怕只是读一次数据、搜一轮机位。
**`bcamera.find_shot()` 也是 MCP 调用**（跑在 `execute_blender_code` 里）——「搜机位」因此
**默认留在主线程**（它本来只要几十秒，`05` 里有实测）。真想让子 agent 分担，只有一条合法路线：
给它脚本路径 + `.blend` 路径，让它 **`-b --factory-startup` 加载副本**、自己复算、**只回结果**
（§F.4 的 headless 姿势；`-b` 不碰 GUI 会话，所以不抢那条 MCP 连接）。要它算的几何若只存在于
当前 GUI 会话、还没落盘，这条路线就**不成立** —— 那时老老实实主线程做。

- **硬约束：Blender 只有一个主线程、MCP 也只有一条连接** —— 同时发多个 Blender 工具调用
  不会更快，请求在同一个主线程队列里排队，只会互相拖成超时（§C.3）。**Blender 侧的并行在
  Blender 侧解决**：一个 SubAgent 跑 `-b` 回归、另一个复算或查文档，主线程继续调 MCP。
- **别让两个 SubAgent 各抄一份脚本去跑 Blender**：脚本落盘一份共享（§H.1），子 agent 只读路径。
- 子 agent 用 `subagent` 起的**看不到你的对话**，prompt 必须自包含：目标、路径、约束、验收标准
  一次给全；`subagent_fork` 起的会继承当前上下文，那条"自包含"要求对它不适用。
- **子 agent 也会犯 §E.1（重启后第一条 10053）**：只让它重试一次，**绝不重发破坏性脚本**。
- 并行下载时给每个 agent 分配**不同的输出文件名**，别互相覆盖。

**上下文一到 300k 就自动压缩**（这你控制不了；你能控制的只有"压缩时磁盘上有什么"）：
先把状态写进 `AGENTS.md`（§O.1）→ 再压缩 / 开新会话 → 压缩后**第一件事是读 `AGENTS.md`**。
判断余量**看实际用量，别靠感觉**；压缩**只压缩对话，不压缩磁盘**。别带着满上下文硬跑 ——
迟早丢细节，而且丢的正好是最早那些需求。

**"自主执行到完成、不用问我"要当真**：用户这么说过之后就真的别问，分叉自己定、在
`AGENTS.md` 里记下「决策 + 理由」继续走。**只有不可逆或破坏性**的操作才停下来确认 ——
删用户文件、覆盖他手动编辑过的文件、花钱、对外提交（`git push` 之类）。他**没**说过这句话时
反过来掌握：先问清需求再动手，别自作主张替他定方案。

每条 `AGENTS.md` 记录都要能当**下一轮的唯一交接**：进度 / 已定决策 + 理由 / 下一步。
每轮结束前把进度写回去 —— 这就是压缩上下文之后还能接着干的原因。

## 急救索引

| 症状 | 去哪 |
|---|---|
| 工具调用突然全部超时（之前还好好的） | 先怀疑模态弹窗 §B.2 → 再按 §C.1 / §F.2 看进程 |
| 刚杀掉 / 重启 Blender，第一条调用报 `WinError 10053` | §E.1，**原样重试一次**就好，别重发脚本 |
| 一条命令超时之后，后面每条都超时（最后可能连不上 Blender） | §E.2、§E.5：通常要重启 Blender，但先 `Get-Process blender` 看进程还在不在，不在就按 §E.4 重开，别对着空气重试 |
| 脚本"执行成功"但场景没变 | 回到「主力工具」那条：`bpy.ops` 返回了 `CANCELLED`，读回验证 |
| 退出 Blender 没提醒保存，脚本建的东西没了 | §H.5 静默丢失 + 「开工」第 2 步（§H.1b 先存一次） |
| 成片物体位置 / 朝向不对，却没有任何报错 | §I.1 矩阵序、§I.2 闭包、§I.3 缓存矩阵 |
| 物体悬浮或埋进地里 | §K.1，用 `audit()` 量，别靠看图 |
| 地形上的道具差 ±3 m | §J.1，网格间距 vs 特征波长 |
| 平垫区边缘有折痕或台地 | §J.3 |
| 渲染调用直接超时 / 渲染进程半路消失 | §D.1、§D.2 → **默认正解 §D.7（另开 headless 进程）**；只在"场景还没落盘"时才用 §D.3（定时器） |
| 渲染要跑一小时 / 每采样好几秒 | §D.4，**十有八九是没切 GPU**（默认走 CPU） |
| 截图全黑、空白、或是上一帧 | §C.2（视口没重绘）；shading 被改坏看上面「三个 op 会把 Blender 焊死」 |
| 卡住超过 5 分钟 | §C.3：去查原因，别干等 |
| 引擎列表里找不到 CYCLES / 启动打印 `HIPEW initialization failed` | §L.1（枚举里没有也能用；那条警告无害，别追） |
| 贴图下载 403 / 集成开关是灰的 | `references/01`「外部资产」、§L.3 |
| 下载只有几十 KB/s | §F.5：**这是要解决的问题**，查代理并用 `curl.exe -x` 重下（实测快约 470 倍） |
| 材质像新出厂的塑料 / 机位靠反复渲染试 | §M.1、§M.2、§N.1 |
| 材质参数调了，画面纹丝不动 | 材质**按名字缓存**：同名二次调用返回旧材质（§P.3） |
| 封闭房间里有一块"来源不明"的亮面，降自发光也不动 | §M.7：**灯光本体**被相机拍到了，`light_obj.visible_camera = False` |
| 窗框 / 窗棂明明建了，成片里却是一块纯白 | §M.4：自发光 pane 过曝把前面的几何吃掉了，强度先按 ≤1.0 试 |
| 大面积平面出现交叉网格状摩尔纹（像材质坏了） | §M.1：程序化纹理细于一个像素（欠采样），降 `grain` / `distortion` |
| "这块墙怎么这么亮"——量半天发现量的是别的物体 | §K.3b：采样前先 `scene.ray_cast()` 点名 |
| 材质里的强度参数调了完全没反应 | §P.2：`Mix(MULTIPLY)` 的强度要放 B 插座，Fac 固定 1.0 |
| 贴图槽怎么调 base 都不够亮 / 不够暗 | §P.3：用 `M.gain_for()` 算 `tex_gain`，别拿 `tint` 当亮度旋钮 |
| 物体变成一个纯色块 / 描边壳盖住全场景 / 每个物体拖一圈黑影子 / 描边几十秒一帧 | §P.4：反壳法的四个连环坑；别用 Freestyle |
| 天空发黑，或整屏发平、没有明暗 | §P.5：世界体积雾会吃掉天，雾要关进有界板 |
| 赛璐璐分层"看不见"，明暗一片糊 | §P.1：**先怀疑暗部模型写反了，别去调阈值** |
| `main.blend` 里拖动的位置，重开就回去了 | §O.6（要 library override） |
| 打包交付后贴图 / 资产丢了 | §O.8 |
| 大 `.blend` 打开又慢又险 | §O.3，拆成多文件 |
| 想给交付物配个浏览器预览 / 有人提 three.js | **不做**：「交付只做 Blender 版」——交付 ≠ 网页 |
| 代码被 "Rejected by safe mode" 拒了 | §G.4 |
| 命令"看起来失败"其实成功了 / `timeout` `pgrep` `&>>` 报错 | §F.1：那些是 Unix 命令；判据是 `$LASTEXITCODE` 和实际产物 |
| 构建脚本失败了，外层却报 `exit=0` | §F.7：必须 grep 日志里的 `Traceback`，别信退出码 |
| 用实体盒子做腰线，整面墙被糊住 | §I.10：要用环状网格 |
| 上下文快满了 / 会话要断了 | 「活怎么分」：300k 就落盘压缩 |

## 按需查阅：七个分册

**一册 = 一类活**，不按篇幅凑；**整场活的流程（§H、§O）不放分册**，它在上面
「一整个项目怎么跑」里（分层判据见 `07`）。

| 册 | 装什么 | 什么时候读 |
|---|---|---|
| `01-setup-and-environment.md` | **§G、§L** + 环境检查 / 配置在哪 / 外部资产与 AI 生成 / 参考实现 | 新机器、要装 addon 或配 MCP、要下外部资产 |
| `02-calls-and-survival.md` | **§A–§C** 调用姿势 / 会焊死的操作 / 卡死判据 | 调用报错、超时、怀疑卡死 |
| `03-long-tasks-and-windows.md` | **§D–§F** 渲染与定时器 / 断线重连 / Windows 命令与代理下载 | 要渲染、要下载、要写 pwsh |
| `04-geometry-and-placement.md` | **§I–§K** bpy 静默失败 / 地形采样定理 / 落位与接触深度审计 | 场景"建好了但不对"、位置 / 朝向 / 悬浮 / 埋深不对 |
| `05-materials-and-camera.md` | **§M–§N** 材质做旧 / 机位投影打分搜索 | 调材质、找机位 |
| `06-toon-cel-shading.md` | **§P** 三渲二：分层 / 反壳描边 / 空气感 | 要做三渲二、描边、空气感 |
| `07-maintaining-this-skill.md` | **维护这个 skill**：分层判据 / 编号接口 / 改库后的回归 | 要动本文件、分册或 5 个库 |
