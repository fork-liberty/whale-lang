#!/usr/bin/env python3
# Whale（鲸语）JIT 运行器
# 不需要 clang：用 llvmlite 自带的 LLVM 引擎直接在内存里编译并运行 .whale
#
# 用法:
#   pip install llvmlite
#   python run_whale_jit.py whale/examples/hello.whale
#   python run_whale_jit.py whale/examples/advanced.whale --no-opt
import sys
import ctypes

import llvmlite.binding as llvm

# 初始化本机目标平台（JIT 必需）
llvm.initialize_native_target()
llvm.initialize_native_asmprinter()

from whale.lexer import Lexer
from whale.parser import Parser
from whale.checker import Checker
from whale.codegen_llvm import LLVMCodeGen
from whale.optimizer import Inliner, ConstFolder


def build_ir(src, optimize=True):
    tokens = Lexer(src).tokenize()
    tree = Parser(tokens).parse()
    Checker().check(tree)
    if optimize:
        Inliner(tree).run(tree)
        ConstFolder().fold_program(tree)
    return LLVMCodeGen().generate(tree)


def register_libc_symbols():
    """把 libc 函数地址注册给 JIT，让 whale 代码能调用 printf/malloc 等。"""
    libc = ctypes.CDLL(None)
    names = ('printf', 'malloc', 'strlen', 'memcpy', 'puts', 'free')
    for name in names:
        fn = getattr(libc, name, None)
        if fn is not None:
            addr = ctypes.cast(fn, ctypes.c_void_p).value
            llvm.add_symbol(name, addr)


def run(src, optimize=True):
    ir = build_ir(src, optimize)

    target = llvm.Target.from_default_triple()
    target_machine = target.create_target_machine()
    module = llvm.parse_assembly(ir)
    module.verify()

    backing = llvm.parse_assembly("")
    engine = llvm.create_mcjit_compiler(backing, target_machine)
    engine.add_module(module)
    engine.finalize_object()
    engine.run_static_constructors()

    main_addr = engine.get_function_address('main')
    if not main_addr:
        raise RuntimeError('没有找到 main 函数')
    main_func = ctypes.CFUNCTYPE(ctypes.c_int64)(main_addr)
    return main_func()


def main():
    if len(sys.argv) < 2:
        print('用法: python run_whale_jit.py <源文件.whale> [--no-opt] [--emit-ll]')
        return
    with open(sys.argv[1], 'r', encoding='utf-8') as f:
        src = f.read()
    optimize = '--no-opt' not in sys.argv

    try:
        ir = build_ir(src, optimize)
    except SyntaxError as e:
        print('语法错误：', e)
        return
    except TypeError as e:
        print(e)
        return

    print('✓ 类型检查通过')
    print('✓ 优化完成（内联 + 常量折叠）' if optimize else '✓ 已关闭优化')
    if '--emit-ll' in sys.argv:
        print('\n--- LLVM IR ---')
        print(ir)

    register_libc_symbols()
    try:
        ret = run(src, optimize)
        print(f'\n[程序结束，main 返回 {ret}]')
    except RuntimeError as e:
        print('运行失败：', e)


if __name__ == '__main__':
    main()
