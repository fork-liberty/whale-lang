# Whale 鲸语编程语言（编译器 + 图形工作台）

![Whale 鲸鱼图标](docs/whale_icon.png)

**Whale（鲸语）** 是一门带完整编译器前端的中文友好型编程语言，后缀名为 `.whale`。
自带词法分析、递归下降语法分析、静态类型检查、优化器和 AST 解释器，并能生成标准 C99 代码、调用内置的 **TinyCC（TCC）** 直接编译出独立运行的 Windows 原生 `.exe`。

> **这才刚刚开始。**
> v3.1.0s 只是把这门语言做得更完善了一些而已——**编译器还没有结束，远不是终点**。自举、动态数组、文件读写、更完善的指针支持都在后面的路上，**以后还会继续更新**。

## 📖 创作者故事：为什么要写一门“只有我自己懂”的语言

在没有 Agent 的时候，我把 AI 生成的代码复制粘贴到 VSCode 里运行，既麻烦，又常常看不懂代码本身。那时候我就在想：如果能有一种**只有我自己懂的代码**，该多好。

于是就在 9 月 10 号晚上，用豆包工作模式断断续续写了一个星期，做出了 **Whale（鲸语）** 的第一版编译器。也许放在今天，AI 写代码早就不需要人去复制粘贴了，但每次回头看那第一版编译器，还是挺有成就感的。

第一版写完之后，我用它写了一个**五子棋小程序**（纯 C + Win32 图形界面，引擎逻辑由鲸语编译），随后这个编译器就在电脑里放了很久没打开过。

直到最近，帮一个兄弟改造一个小工具时，我重新打开了这个编译器，决定把它好好改一改：于是有了内置 TinyCC、加锁防破译、源码密码锁、外部函数 `extern`、多文件 `import`、智能补全和美化工作台，一路走到了今天的 **v3.1.0s**。

### ♟️ 实战案例：用鲸语写的五子棋

五子棋程序的核心逻辑是用鲸语编写的，包括棋盘状态管理、落子判定与胜负判断、AI 选点算法，再通过图形壳与编译器编译链接成原生 Windows 桌面程序（支持 Win7）：

- 相关项目仓库：[**heartbeat-gomoku（心跳五子棋）**](https://github.com/fork-liberty/heartbeat-gomoku) —— 纯 C + Win32 GDI 原生五子棋，可视化展示心跳循环与 AI 思考状态。

## ✨ v3.1.0s 特点

- **零安装、开箱即用**：下载 Release 里的压缩包解压，双击 `whale.exe` 即可使用，**不需要**装 Python、Visual Studio、MinGW 或任何外部编译器（TCC 已内嵌）。
- **真正的原生编译**：编译流水线 `.whale → 前端/优化 → C99 → 内置 TCC → 原生 .exe`。编出的程序体积极小，拷到别的 Windows 电脑上双击就能跑。
- **默认内置防破译锁（F6 / `--build`）**：编译出的 exe 自动启用字符串字面量加密、标识符混淆、去符号表（`-s`）与 PE 尾部防篡改校验、反调试检测，编完自动删除中间 `.c` 明文；只有显式加 `--no-protect` 才不加密编译（调试用）。
- **`.whl` 源码密码锁**：可选把自己的 `.whale` 源码用 ChaCha20 + HMAC 加密保存为 `.whl` 文件，密码不落盘，忘记密码无法恢复。
- **更漂亮的图形工作台**：浅灰蓝白卡片配色 + 白色卡片面板，支持**深色 / 浅色代码主题**一键切换、当前行高亮、专属鲸鱼图标，右下角固定 `v3.1.0s` 编号徽标。
- **智能补全与查错**：输入代码自动弹出补全（`Ctrl+J` / `Ctrl+空格`），输入 `(` 自动提示参数签名，括号/引号未闭合实时红线提示，`F7` 一键做完整语法与类型检查。
- **模块与外部扩展**：支持多文件 `import "模块名"`；支持 `extern "kernel32" fn ...` 声明并调用 Windows 系统 DLL 函数。
- **18 个内置库函数**：`input`、`print`、`to_int`、`to_float`、`to_str`、`len`、`substr`、`find`、`contains`、`sqrt`、`pow`、`abs`、`min`、`max`、`sin`、`cos`、`tan`、`floor`、`ceil`（中文长度/截取/查找按字符数算，不按字节）。
- **防破译自检报告**：菜单「运行 → 防破译自检报告」或命令行 `whale 某程序.exe --audit-exe`，一键检查尾部锁、符号表、明文残留并在临时目录做篡改实测。

## 📸 界面预览

![Whale 鲸语图形工作台](docs/screenshot.png)

> 注：上图为早期 v1.0.0 工作台界面截图；v3.1.0s 已升级为浅灰蓝卡片式配色并支持深色代码主题。

## ⬇️ 下载即用（Windows 免安装）

前往 [**Releases v3.1.0s（最新版）**](https://github.com/fork-liberty/whale-lang/releases/tag/v3.1.0s) 下载：

- [`Whale-Windows-Complete-v3.1.0s.zip`](https://github.com/fork-liberty/whale-lang/releases/download/v3.1.0s/Whale-Windows-Complete-v3.1.0s.zip)（约 12.1 MB，含带鲸鱼图标的 `whale.exe`、中文使用说明、v3.1s 更新说明、示例程序）

历史第一版（留档）：[`Releases v1.0.0`](https://github.com/fork-liberty/whale-lang/releases/tag/v1.0.0)。

解压后使用方式：

| 操作 | 方法 |
| --- | --- |
| 打开图形工作台 | 双击 `whale.exe`（首次启动内部解压稍慢几秒） |
| 运行当前代码（解释模式） | 点工具栏 **▶ 运行 (F5)** 或按 `F5` |
| 编译成独立原生 exe（默认带防破译锁） | 点 **编译成 exe (F6)** 或按 `F6`（别人拿到 exe 直接双击运行，不需要密码） |
| 普通调试编译（不加锁） | 命令行加 `--no-protect`：`whale 示例程序\hello.whale --build --no-protect` |
| 把源码加密保存为 `.whl` | `whale 源码.whale --encrypt-source`（或菜单「文件 → 源码密码加锁导出」） |
| 防破译自检报告 | `whale 某程序.exe --audit-exe` |

> 提示：本程序未购买商业代码签名证书，Windows 首次运行若弹出 SmartScreen「Windows 已保护你的电脑」，点「更多信息 → 仍要运行」即可。

## 🧩 代码示例

`fibonacci.whale`（默认启动示例）：

```c
fn fib(n: int) -> int {
    if (n < 2) { return n; }
    return fib(n - 1) + fib(n - 2);
}

fn main() -> int {
    print("你好，Whale！");
    for (var i: int = 0; i < 8; i = i + 1) {
        print(fib(i));
    }
    return 0;
}
```

`外部函数 extern`（调用系统 DLL，解释器与原生 exe 行为一致）：

```c
extern "kernel32" fn GetTickCount64() -> int;
fn main() -> int {
    var t: int = GetTickCount64();
    print("系统启动毫秒数：" + to_str(t));
    return 0;
}
```

## 🛠 编译原理

```text
.whale 源码
  → Lexer       词法分析（拆成 Token）
  → Parser      递归下降语法分析（生成 AST）
  → Checker     静态类型检查（类型不符直接报错，不生成代码）
  ├─→ Interpreter  纯 Python 遍历 AST 执行（零依赖，调试用）
  └─→ Optimizer    函数内联 + 常量折叠
       └─→ CCodeGen  生成标准 C99 代码 → 内置 TinyCC → 原生 .exe
            └─→ protect: 字符串加密 / 混淆 / 去符号 / 尾部防篡改锁
```

## 📌 当前边界与后续计划（这才刚刚开始）

- 编译器目前是**定长数组**，还没有动态数组自动扩容（push）、文件读写内置函数、字符串单字符索引等能力——**这些正是下一步自举前置要补的东西**。
- 自举目标（方案 A 子集自举）：未来用鲸语自己写出鲸语编译器，继续输出 C 交给 TCC 编译；这项工作**尚未完成，才刚刚起步**。
- `float` 字面量需写小数点（如 `3.0`）。
- 关于防破译的安全边界：任何在本地运行的程序在专家级动态调试面前都无法做到 100% 不可逆向，本方案用于大幅抬高静态反编译和通用 AI 批量读码的成本，并阻挡改字节打补丁。
- 内置 TinyCC（TinyCC / TCC）版权归原项目所有并遵循其 LGPL 许可。

## 📁 关于仓库中的代码说明

- 仓库 `src/`、`examples/`、`build/` 目录当前保留的是 **v1.0.0 第一版**的开源快照（按 MIT License 提供），方便大家学习编译器最初的实现原理。
- **v3.1.0s 及后续新迭代的实现细节（防破译加锁链、`.whl` 加密、补全查错等）暂不公开源码**，仅通过 Release 免安装包形式发布更新。
