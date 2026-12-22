# Whale（鲸语）编程语言 v1.1

一门最小可用的编译型语言，自带完整编译器，并且有**三种运行方式**，从零依赖到原生 exe 任选。

## 目录结构

```
whale/
├── __init__.py
├── types.py           # 类型系统：int/float/bool/string/void + 数组/指针/结构体
├── ast_nodes.py       # 抽象语法树（AST）节点定义
├── lexer.py           # 词法分析器
├── parser.py          # 语法分析器（递归下降）
├── checker.py         # 类型检查器（符号表 + 作用域）
├── optimizer.py       # 优化器（函数内联 + 常量折叠）
├── codegen_llvm.py    # LLVM-IR 代码生成
├── interpreter.py     # 纯 Python 解释器（零依赖，直接遍历 AST 执行）
├── cli.py             # 命令行逻辑
└── examples/
    ├── hello.whale      # 入门：函数、for 循环
    ├── advanced.whale   # 结构体、指针、字符串拼接
    ├── features.whale   # 全特性：while、数组、浮点、短路、break、取模
    ├── test.whale       # 综合测试：递归、break/continue、短路、指针
    └── error.whale      # 故意写错，演示类型检查报错
run_whale.py          # 主入口（解释 / 生成 IR / 编译 exe）
run_whale_jit.py      # JIT 入口（用 llvmlite 在内存里直接运行）
```

## 安装（只需一次）

需要 Python 3.10 以上。**仅此而已。**

## 三种运行方式

### 方式 1：纯解释（推荐，最简单，零外部依赖）

```bash
python run_whale.py whale/examples/hello.whale --interpret
```

不需要 clang，不需要 LLVM，不需要任何第三方包。Python 自带就能跑。
适合：日常写代码、学习、调试。

### 方式 2：JIT 直接运行（需要一个 pip 包）

```bash
pip install llvmlite
python run_whale_jit.py whale/examples/hello.whale
```

用 llvmlite 自带的 LLVM 引擎在内存里编译并运行，比解释器快。
适合：想体验"真编译"但不想装 clang。

### 方式 3：编译成原生可执行文件（需要 clang）

```bash
python run_whale.py whale/examples/hello.whale --run
```

只生成 LLVM 中间代码（.ll）而不运行：

```bash
python run_whale.py whale/examples/hello.whale --emit-ll
```

关闭优化：

```bash
python run_whale.py whale/examples/hello.whale --no-opt --interpret
```

## 三种模式对比

| 模式 | 命令 | 依赖 | 速度 | 用途 |
|---|---|---|---|---|
| 解释 | `--interpret` | **无（只要 Python）** | 慢 | 开发、调试、学习 |
| JIT | `run_whale_jit.py` | llvmlite | 中 | 体验真编译 |
| 原生 exe | `--run` | clang | 快 | 发布成品 |

## 语法速查

```
// 变量
var x: int = 10;
var f: float = 3.14;
var s: string = "hello";
var b: bool = true;
var arr: int[5] = [1, 2, 3, 4, 5];

// 结构体
struct Point { x: int; y: int; }
var p: Point = Point { 3, 4 };
p.x = 10;

// 指针
var v: int = 5;
var ptr: int* = &v;
*ptr = 20;

// 函数
fn add(a: int, b: int) -> int { return a + b; }
fn say() -> void { print("hi"); }

// 控制流
if (x > 0) { ... } else if (x == 0) { ... } else { ... }
while (cond) { ... }
for (var i: int = 0; i < 10; i = i + 1) { ... }
break;  continue;

// 输出
print(42); print("hello"); print(x + y);

// 运算符
+ - * / %   == != < > <= >=   && || !   &（取地址） *（解引用）
```

## 编译流水线

```
源码 .whale
  → Lexer   拆成 Token
  → Parser  生成 AST
  → Checker 静态类型检查（不通过就报错，不生成代码）
  ├─→ Interpreter  直接遍历 AST 执行（零依赖）
  └─→ Optimizer 内联 + 常量折叠
       → CodeGen 生成 LLVM-IR
          → JIT 内存执行 / clang 编译成原生程序
```

## 已验证能跑的功能

- 整数 / 浮点 / 布尔 / 字符串基本运算
- for / while / break / continue
- if / else if / else
- 逻辑短路（&&、||）
- 数组读写、结构体、指针（取地址、解引用）
- 函数调用、递归、参数传递、字符串拼接
- 静态类型检查：类型不匹配、未声明变量、break 越界、字段不存在等都会被拦截

## 明确不支持（v1.1 边界）

- 没有标准库（只有 print 和字符串拼接），没有文件 / 网络 / 输入
- 没有泛型、闭包、类继承、模块系统（单文件编译）
- 没有 new/delete，没有指针算术
- print 不能打印结构体和数组
- 浮点数写法必须带小数点（3.0，写 3 会被当成 int）

## 解释器是怎么模拟指针的？

Python 里没有"地址"概念，用一个 `LValueRef` 类抽象"存储位置"：

| 场景 | container | key |
|---|---|---|
| 局部变量 `&x` | 作用域 dict | 变量名 |
| 数组元素 `&a[i]` | Python list | 下标 |
| 结构体字段 `&p.x` | Python dict | 字段名 |

`&x` 返回 LValueRef，`*p` 读 `p.value`，`*p = 5` 写 `p.value = 5`。
指针在解释器里就是这个 LValueRef 对象本身。

## 本次修正（相对原始分享版）

1. 修复 for 循环初始化 / 更新部分不支持赋值的问题（`for (i = 0; ...; i = i + 1)`）。
2. 修复自定义函数同时被 declare 和 define 导致 LLVM 报"函数重复定义"的问题。
3. 新增纯 Python 解释器 `interpreter.py`，零外部依赖即可运行。
4. 修复解释器 for 循环更新部分不支持赋值语句的问题。
5. 新增 `run_whale_jit.py`，无需安装 clang 即可用 LLVM JIT 运行。
