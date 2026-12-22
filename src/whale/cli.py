import sys
import os
import subprocess

from .lexer import Lexer
from .parser import Parser
from .checker import Checker
from .codegen_llvm import LLVMCodeGen
from .optimizer import Inliner, ConstFolder
from .interpreter import Interpreter


def compile_source(src):
    """源码 -> LLVM IR 字符串。失败时抛出异常。"""
    tokens = Lexer(src).tokenize()
    tree = Parser(tokens).parse()
    Checker().check(tree)
    Inliner(tree).run(tree)
    ConstFolder().fold_program(tree)
    return LLVMCodeGen().generate(tree)


def main():
    if len(sys.argv) < 2:
        print('用法: python run_whale.py <源文件.whale> '
              '[--interpret | --emit-ll | --run | --no-opt]')
        return
    src_path = sys.argv[1]
    with open(src_path, 'r', encoding='utf-8') as f:
        src = f.read()

    try:
        tokens = Lexer(src).tokenize()
    except SyntaxError as e:
        print('词法错误：', e)
        return
    try:
        tree = Parser(tokens).parse()
    except SyntaxError as e:
        print('语法错误：', e)
        return
    try:
        Checker().check(tree)
    except TypeError as e:
        print(e)
        return
    print('✓ 类型检查通过')

    # ★ 纯解释模式：零外部依赖，不需要 clang / LLVM
    if '--interpret' in sys.argv:
        print('✓ 解释执行（不依赖 clang / LLVM）')
        try:
            Interpreter(tree).run()
        except RuntimeError as e:
            print('运行时错误：', e)
        return

    if '--no-opt' not in sys.argv:
        Inliner(tree).run(tree)
        ConstFolder().fold_program(tree)
        print('✓ 优化完成（内联 + 常量折叠）')

    ll = LLVMCodeGen().generate(tree)
    base = os.path.splitext(src_path)[0]
    ll_path = base + '.ll'
    with open(ll_path, 'w', encoding='utf-8') as f:
        f.write(ll)
    print(f'✓ 已生成 LLVM-IR: {ll_path}')

    if '--emit-ll' in sys.argv:
        print('\n--- LLVM IR ---')
        print(ll)

    if '--run' in sys.argv:
        exe = base
        compiler = 'clang' if _which('clang') else None
        if compiler is None:
            print('未找到 clang，无法编译成原生可执行文件。')
            print('安装 LLVM 后重试，或使用 run_whale_jit.py 直接运行。')
            return
        r = subprocess.run([compiler, '-O2', ll_path, '-o', exe],
                           capture_output=True, text=True)
        if r.returncode != 0:
            print('clang 后端编译失败：')
            print(r.stderr)
            return
        print(f'✓ 生成可执行文件：{exe}')
        subprocess.run([os.path.abspath(exe)])


def _which(name):
    from shutil import which
    return which(name)


if __name__ == '__main__':
    main()
