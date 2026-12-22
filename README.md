# Whale 鲸语编程语言（编译器 + 图形工作台）

**Whale（鲸语）** 是一门带完整编译器前端的中文友好型编程语言，后缀名为 `.whale`。
自带词法分析、递归下降语法分析、静态类型检查、优化器和 AST 解释器，并能生成标准 C99 代码、调用内置的 **TinyCC（TCC）** 直接编译出独立运行的 Windows 原生 `.exe`。

## ✨ 特点

- **零安装、开箱即用**：下载 Release 里的压缩包解压，双击 `whale.exe` 即可使用，**不需要**装 Python、Visual Studio、MinGW 或任何外部编译器。
- **真正的原生编译**：编译流水线 `.whale → 前端/优化 → C99 → 内置 TCC → 原生 .exe`，编出的程序只有几 KB，拷到任何 Windows 电脑上双击就能跑，不依赖本编译器或 Python。
- **图形编程工作台**：内置代码编辑器（行号 + 语法高亮）、示例库（双击载入）、运行/编译按钮、输出面板、语法快速参考。
- **多种运行方式**：既可以用内置纯 Python 解释器即时运行（调试用），也能一键编译成原生 exe（发布用）。
- **内置类型与语法**：`int / float / bool / string / void`、数组、指针（`&` 取地址、`*` 解引用）、`struct` 结构体、函数与递归、`for / while / if else / break / continue`、短路逻辑。

## 📸 界面预览

![Whale 鲸语图形工作台](docs/screenshot.png)

## ⬇️ 下载即用（Windows 免安装）

前往 [**Releases v1.0.0**](https://github.com/fork-liberty/whale-lang/releases/tag/v1.0.0) 下载：

- [`Whale-Windows-Complete-v1.0.0.zip`](https://github.com/fork-liberty/whale-lang/releases/download/v1.0.0/Whale-Windows-Complete-v1.0.0.zip)（约 12.7 MB，含 `whale.exe`、中文使用说明、7 个示例程序）

解压后使用方式：

| 操作 | 方法 |
| --- | --- |
| 打开图形工作台 | 双击 `whale.exe`（首次启动内部解压稍慢几秒） |
| 运行当前代码（解释模式） | 点工具栏 **▶ 运行** 或按 `F5` |
| 编译成独立原生 exe | 先保存 `.whale` 文件，点 **🔨 编译成 exe** 或按 `F6` |
| 命令行运行 `.whale` | `whale 示例程序\hello.whale` 或直接拖文件到 `whale.exe` 图标 |
| 命令行编译成原生 exe | `whale 示例程序\hello.whale --build` |
| 只生成中间 C 代码 | `whale 示例程序\hello.whale --emit-c` |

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

`结构体.whale`（支持结构体传参、返回值与值拷贝）：

```c
struct Point { x: int; y: int; }
fn make_point(a: int, b: int) -> Point { return Point{a, b}; }
fn main() -> int {
    var p: Point = make_point(3, 4);
    print(p.x);
    return 0;
}
```

## 🛠 编译原理与目录结构

```text
.whale 源码
  → Lexer       词法分析（拆成 Token）
  → Parser      递归下降语法分析（生成 AST）
  → Checker     静态类型检查（类型不符直接报错，不生成代码）
  ├─→ Interpreter  纯 Python 遍历 AST 执行（零依赖，调试用）
  └─→ Optimizer    函数内联 + 常量折叠
       └─→ CCodeGen  生成标准 C99 代码 → 内置 TinyCC → 原生 .exe
       （另有 codegen_llvm.py 可生成 LLVM-IR）
```

仓库目录：

- `src/whale/`：编译器核心包（`lexer.py`、`parser.py`、`ast_nodes.py`、`checker.py`、`types.py`、`optimizer.py`、`codegen_c.py`、`codegen_llvm.py`、`interpreter.py`、`cli.py`）。
- `src/whale_entry.py`：命令行 + 打包入口（含内置 TCC 路径查找、`--build` / `--emit-c`）。
- `src/whale_gui.py`：Tkinter 图形工作台源码。
- `src/run_whale.py`、`src/run_whale_jit.py`：可选的源码运行 / LLVM JIT 入口（`pip install llvmlite` 可用 JIT）。
- `examples/`：7 个 `.whale` 示例程序（hello、递归、全特性、结构体、综合演示及一个演示类型报错的例子）。
- `build/build_exe.py`：用 PyInstaller 把源码和 TinyCC 打包成单文件 `whale.exe` 的脚本。

## 💻 从源码运行 / 自行打包

纯 Python 运行（无需任何第三方库，Python 3.10+）：

```bash
python -m src.whale.cli examples/hello.whale --interpret   # 或直接运行 src/whale_entry.py
python src/whale_entry.py examples/hello.whale
```

重新打包带内置 TCC 的 `whale.exe`：

1. `pip install pyinstaller`
2. 准备 Windows 版 TinyCC（`tcc.exe`、`libtcc.dll`、`include/`、`lib/` 等），放到 `resources/tcc/` 目录下（Release 里的 `whale.exe` 已经内置了它，使用者无需准备）。
3. 运行 `python build/build_exe.py`，成品在 `dist/whale.exe`。

## 📌 当前边界（v1.0.0）

- 暂无标准库（内置 `print` 与字符串拼接），无文件 / 网络 IO、泛型、闭包、模块系统（单文件编译）。
- `float` 字面量需写小数点（如 `3.0`）。
- 内置 TinyCC（TinyCC / TCC）版权归原项目所有并遵循其 LGPL 许可；本语言自身源码按 MIT License 开源。
