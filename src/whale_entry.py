#!/usr/bin/env python3
# Whale 编译器独立版入口
# 打包后用法：
#   whale 程序.whale            解释运行（默认，无需任何外部工具）
#   whale 程序.whale --emit-c   只生成 C 代码（.c）
#   whale 程序.whale --build    编译为原生 exe（优先用内置 TCC，否则系统 gcc/clang）
#   whale 程序.whale --run      编译后立即运行
# 也可以直接把 .whale 文件拖到本程序图标上运行。
import sys
import os
import io


def setup_utf8():
    """Windows 控制台默认 GBK，会让 '✓' 等字符崩溃；统一强制 UTF-8。"""
    for name in ('stdout', 'stderr'):
        stream = getattr(sys, name, None)
        if stream is None:
            continue
        try:
            buffer = getattr(stream, 'buffer', None)
            if buffer is not None:
                setattr(sys, name, io.TextIOWrapper(
                    buffer, encoding='utf-8', errors='replace',
                    line_buffering=True))
        except Exception:
            pass
    os.environ['PYTHONIOENCODING'] = 'utf-8'
    if os.name == 'nt':
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
            ctypes.windll.kernel32.SetConsoleCP(65001)
        except Exception:
            pass


setup_utf8()

from whale.lexer import Lexer
from whale.parser import Parser
from whale.checker import Checker
from whale.interpreter import Interpreter
from whale.codegen_c import CCodeGen
from whale.optimizer import Inliner, ConstFolder


def usage():
    print('=' * 52)
    print('  Whale 鲸语编译器（独立版）')
    print('=' * 52)
    print('用法:')
    print('  whale 程序.whale            解释运行（默认，无需外部工具）')
    print('  whale 程序.whale --emit-c   只生成 C 代码')
    print('  whale 程序.whale --build    编译为原生 exe（内置 TCC）')
    print('  whale 程序.whale --run      编译后立即运行')
    print('  whale 程序.whale --no-opt   关闭优化')
    print()
    print('也可以把 .whale 文件直接拖到本程序图标上。')


def resource_dirs():
    """返回可能存放内置资源（tcc/）的目录。"""
    dirs = []
    if getattr(sys, 'frozen', False):
        # PyInstaller：onefile 解压目录 / onedir 可执行文件目录
        meipass = getattr(sys, '_MEIPASS', None)
        if meipass:
            dirs.append(meipass)
        dirs.append(os.path.dirname(sys.executable))
    here = os.path.dirname(os.path.abspath(__file__))
    dirs.append(here)
    return dirs


def find_c_compiler():
    """先找内置 TCC（resources/tcc/bin/tcc 等位置），再找系统编译器。"""
    exe_name = 'tcc.exe' if os.name == 'nt' else 'tcc'
    candidates = [
        os.path.join('resources', 'tcc', 'bin', exe_name),
        os.path.join('resources', 'tcc', exe_name),
        os.path.join('tcc', 'bin', exe_name),
        os.path.join('tcc', exe_name),
    ]
    for d in resource_dirs():
        for rel in candidates:
            cand = os.path.join(d, rel)
            if os.path.exists(cand):
                return cand
    from shutil import which
    for c in ('tcc', 'clang', 'gcc', 'cc'):
        p = which(c)
        if p:
            return p
    return None


def launch_gui(initial_file=None):
    """启动图形工作台（无参数双击、或拖入 .whale 文件时进入）。"""
    try:
        import whale_gui
        whale_gui.main(initial_file=initial_file)
        return True
    except Exception as e:
        print('图形界面启动失败：', e)
        return False


CLI_FLAGS = {'--build', '--emit-c', '--run', '--no-opt', '--cli', '--cc'}


def main():
    args = sys.argv[1:]
    if not args:
        # 双击 / 无参数：打开图形工作台
        if launch_gui():
            return
        # 图形环境不可用时回退到命令行帮助
        usage()
        try:
            input('\n按回车键退出...')
        except EOFError:
            pass
        return
    if '--help' in args or '-h' in args:
        usage()
        _pause()
        return

    # 纯文件参数（双击 .whale 关联 / 拖到图标）：打开图形工作台并载入
    if not any(a in CLI_FLAGS for a in args):
        candidate = None
        for a in args:
            if not a.startswith('--') and os.path.exists(a):
                candidate = a
                break
        if launch_gui(candidate):
            return
        # 图形环境不可用则回退到命令行运行该文件
        if candidate:
            args = [candidate]
        else:
            return

    src_path = None
    opts = set()
    for a in args:
        if a.startswith('--'):
            opts.add(a)
        elif src_path is None:
            src_path = a

    if src_path is None:
        usage()
        return

    if not os.path.exists(src_path):
        print('找不到文件：' + src_path)
        _pause()
        return

    with open(src_path, 'r', encoding='utf-8') as f:
        src = f.read()

    try:
        tokens = Lexer(src).tokenize()
        program = Parser(tokens).parse()
        Checker().check(program)
    except SyntaxError as e:
        print('语法/词法错误：', e)
        _pause()
        return
    except TypeError as e:
        print(e)
        _pause()
        return

    print('✓ 类型检查通过')
    base = os.path.splitext(src_path)[0]

    # 默认：解释运行
    if not (opts & {'--build', '--emit-c'}):
        print('✓ 解释模式（内置 Python 运行时，零外部依赖）')
        try:
            Interpreter(program).run()
        except RuntimeError as e:
            print('运行时错误：', e)
        _pause()
        return

    # 生成 C 代码
    if '--no-opt' not in opts:
        Inliner(program).run(program)
        ConstFolder().fold_program(program)
    c_code = CCodeGen().generate(program)
    c_path = base + '.c'
    with open(c_path, 'w', encoding='utf-8') as f:
        f.write(c_code)
    print('✓ 已生成 C 代码：' + c_path)

    if '--emit-c' in opts:
        _pause()
        return

    # 编译为原生可执行文件
    cc = find_c_compiler()
    if cc is None:
        print('未找到 C 编译器（内置 TCC 或系统 gcc/clang）。')
        print('已生成 .c 源码，但无法编译成可执行文件。')
        _pause()
        return

    import subprocess
    out_exe = base + ('.exe' if os.name == 'nt' else '')
    c_abs = os.path.abspath(c_path)
    out_abs = os.path.abspath(out_exe)
    cmd = [cc, c_abs, '-o', out_abs, '-w']
    cc_name = os.path.basename(cc)
    if 'tcc' not in cc_name.lower():
        cmd.insert(-1, '-O2')  # gcc/clang 开优化
    print('✓ 使用编译器：' + cc_name)
    # 内置 TCC 时把工作目录设为 tcc 所在目录，确保它能找到
    # 同目录的 libtcc.dll（Windows）以及 include/lib。
    cc_dir = os.path.dirname(os.path.abspath(cc))
    is_builtin = 'resources' in cc.replace('\\', '/').split('/') or \
        os.path.exists(os.path.join(cc_dir, 'include'))
    try:
        r = subprocess.run(
            cmd, capture_output=True, text=True,
            cwd=cc_dir if is_builtin else None)
    except OSError as e:
        print('无法启动编译器：', e)
        _pause()
        return
    if r.returncode != 0:
        print('C 编译失败：')
        print(r.stderr)
        _pause()
        return

    print('✓ 已生成原生可执行文件：' + out_exe)
    if '--run' in opts:
        print('--- 运行结果 ---')
        subprocess.run([out_exe])
    _pause()


def _pause():
    if sys.stdin and sys.stdin.isatty():
        try:
            input()
        except (EOFError, OSError):
            pass


if __name__ == '__main__':
    main()
