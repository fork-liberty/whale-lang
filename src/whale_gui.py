# whale_gui.py
# Whale 鲸语图形工作台（Tkinter）。
# 功能：代码编辑（行号 + 语法高亮）、一键运行、一键编译成独立 exe、
#       新建/打开/保存、示例列表、输出/错误面板、停止运行。
# 复用 whale 包（词法/语法/检查/解释/C 代码生成）与内置 TCC。
import os
import sys
import io
import queue
import threading
import subprocess
import traceback


# windowed 打包（无控制台）时 sys.stdout/stderr 可能是 None，
# 给一个空兜底，避免任何意外 print 让图形界面崩溃。
class _NullStream:
    def write(self, s):
        return len(s) if isinstance(s, str) else 0

    def flush(self):
        pass


if sys.stdout is None:
    sys.stdout = _NullStream()
if sys.stderr is None:
    sys.stderr = _NullStream()

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext

# 让打包后 / 源码运行都能找到本目录
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from whale.lexer import Lexer
from whale.parser import Parser
from whale.checker import Checker
from whale.interpreter import Interpreter
from whale.codegen_c import CCodeGen
from whale.optimizer import Inliner, ConstFolder

try:
    import whale_entry
except Exception:
    whale_entry = None


# ---------- 语法高亮配置 ----------
KEYWORDS = ('fn', 'struct', 'var', 'if', 'else', 'while', 'for', 'return',
            'break', 'continue', 'print', 'true', 'false')
TYPES = ('int', 'float', 'string', 'bool', 'void')


class QueueStream:
    """把 print 重定向到队列，供工作线程安全输出到 UI。"""

    def __init__(self, q):
        self.q = q

    def write(self, s):
        if s:
            self.q.put(('out', str(s)))

    def flush(self):
        pass


class WhaleIDE:
    def __init__(self, root, initial_file=None):
        self.root = root
        self.current_path = None
        self.dirty = False
        self.msg_q = queue.Queue()
        self.worker = None
        self.worker_id = 0

        self._setup_window()
        self._setup_style()
        self._build_menu()
        self._build_toolbar()
        self._build_main()
        self._build_statusbar()
        self._bind_events()
        self._load_examples()
        if initial_file and os.path.exists(initial_file):
            self._load_path(initial_file)
        else:
            self._new_document(template=True)
        self._poll_queue()

    # ---------- 窗口与样式 ----------
    def _setup_window(self):
        self.root.title('Whale 鲸语工作台')
        self.root.geometry('1080x720')
        self.root.minsize(860, 560)
        # 等宽字体（中文自动回退到雅黑/宋体）
        self.code_font = ('Consolas', 12)
        self.ui_font = ('Microsoft YaHei UI', 10)
        self.root.option_add('*Font', self.ui_font)

    def _setup_style(self):
        style = ttk.Style()
        try:
            style.theme_use('clam')
        except Exception:
            pass
        style.configure('Tool.TButton', padding=(10, 6))
        style.configure('Run.TButton', padding=(12, 6))
        style.configure('Big.TButton', padding=(12, 7), font=('Microsoft YaHei UI', 10, 'bold'))

    # ---------- 菜单 ----------
    def _build_menu(self):
        menubar = tk.Menu(self.root)
        m_file = tk.Menu(menubar, tearoff=0)
        m_file.add_command(label='新建 Ctrl+N', command=self.new_file)
        m_file.add_command(label='打开… Ctrl+O', command=self.open_file)
        m_file.add_command(label='保存 Ctrl+S', command=self.save_file)
        m_file.add_command(label='另存为…', command=self.save_as)
        m_file.add_separator()
        m_file.add_command(label='退出', command=self.on_close)
        menubar.add_cascade(label='文件', menu=m_file)

        m_run = tk.Menu(menubar, tearoff=0)
        m_run.add_command(label='运行 (解释模式) F5', command=self.run_code)
        m_run.add_command(label='编译成 exe F6', command=self.build_exe)
        m_run.add_command(label='停止运行', command=self.stop_worker)
        menubar.add_cascade(label='运行', menu=m_run)

        m_help = tk.Menu(menubar, tearoff=0)
        m_help.add_command(label='语法快速参考', command=self.show_syntax)
        m_help.add_command(label='关于 Whale', command=self.show_about)
        menubar.add_cascade(label='帮助', menu=m_help)
        self.root.config(menu=menubar)

    # ---------- 工具栏 ----------
    def _build_toolbar(self):
        bar = ttk.Frame(self.root, padding=(8, 6))
        bar.pack(side=tk.TOP, fill=tk.X)
        ttk.Button(bar, text='新建', style='Tool.TButton', command=self.new_file).pack(side=tk.LEFT)
        ttk.Button(bar, text='打开', style='Tool.TButton', command=self.open_file).pack(side=tk.LEFT, padx=(4, 0))
        ttk.Button(bar, text='保存', style='Tool.TButton', command=self.save_file).pack(side=tk.LEFT, padx=(4, 0))
        ttk.Separator(bar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=10)
        self.run_btn = ttk.Button(bar, text='▶ 运行 (F5)', style='Big.TButton', command=self.run_code)
        self.run_btn.pack(side=tk.LEFT)
        self.build_btn = ttk.Button(bar, text='🔨 编译成 exe (F6)', style='Big.TButton', command=self.build_exe)
        self.build_btn.pack(side=tk.LEFT, padx=(8, 0))
        self.stop_btn = ttk.Button(bar, text='■ 停止', style='Tool.TButton', command=self.stop_worker, state=tk.DISABLED)
        self.stop_btn.pack(side=tk.LEFT, padx=(8, 0))
        ttk.Button(bar, text='清空输出', style='Tool.TButton', command=self.clear_output).pack(side=tk.RIGHT)

    # ---------- 主体：左示例 + 中编辑 + 下输出 ----------
    def _build_main(self):
        paned = ttk.Panedwindow(self.root, orient=tk.VERTICAL)
        paned.pack(fill=tk.BOTH, expand=True)

        top = ttk.Panedwindow(paned, orient=tk.HORIZONTAL)
        paned.add(top, weight=3)

        # 左侧示例面板
        left = ttk.Labelframe(top, text='示例（双击载入）', padding=4)
        self.example_list = tk.Listbox(left, font=self.ui_font, activestyle='dotbox')
        es = ttk.Scrollbar(left, orient=tk.VERTICAL, command=self.example_list.yview)
        self.example_list.config(yscrollcommand=es.set)
        self.example_list.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        es.pack(side=tk.RIGHT, fill=tk.Y)
        self.example_list.bind('<Double-Button-1>', self.on_example)
        top.add(left, weight=1)

        # 中间编辑器（行号 + 代码）
        mid = ttk.Labelframe(top, text='代码', padding=4)
        edit = ttk.Frame(mid)
        edit.pack(fill=tk.BOTH, expand=True)
        self.lineno = tk.Text(edit, width=4, padx=4, borderwidth=0,
                              background='#f0f0f0', foreground='#888',
                              font=self.code_font, state=tk.DISABLED,
                              takefocus=0, wrap=tk.NONE)
        self.lineno.pack(side=tk.LEFT, fill=tk.Y)
        self.code = tk.Text(edit, font=self.code_font, wrap=tk.NONE,
                           undo=True, borderwidth=0, insertwidth=2,
                           background='#ffffff', foreground='#222')
        ysb = ttk.Scrollbar(edit, orient=tk.VERTICAL, command=self._on_code_yscroll)
        xsb = ttk.Scrollbar(mid, orient=tk.HORIZONTAL, command=self.code.xview)
        self.code.config(yscrollcommand=lambda *a: self._on_code_yscroll(*a),
                         xscrollcommand=xsb.set)
        self.code.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        ysb.pack(side=tk.RIGHT, fill=tk.Y)
        xsb.pack(side=tk.BOTTOM, fill=tk.X)
        self._config_tags()
        top.add(mid, weight=5)

        # 底部输出
        bottom = ttk.Labelframe(paned, text='输出 / 错误', padding=4)
        paned.add(bottom, weight=2)
        self.output = scrolledtext.ScrolledText(bottom, font=self.code_font,
                                                background='#1e1e1e', foreground='#dcdcdc',
                                                insertbackground='#dcdcdc', wrap=tk.WORD,
                                                state=tk.DISABLED, height=10)
        self.output.pack(fill=tk.BOTH, expand=True)
        self.output.tag_config('err', foreground='#ff6b6b')
        self.output.tag_config('ok', foreground='#69db7c')
        self.output.tag_config('info', foreground='#74c0fc')

    def _config_tags(self):
        c = self.code
        c.tag_configure('kw', foreground='#0033b3', font=(self.code_font[0], self.code_font[1], 'bold'))
        c.tag_configure('ty', foreground='#14718c')
        c.tag_configure('str', foreground='#067d17')
        c.tag_configure('num', foreground='#1750eb')
        c.tag_configure('cmt', foreground='#8c8c8c', font=(self.code_font[0], self.code_font[1], 'italic'))
        c.tag_configure('fn', foreground='#a626a4')
        c.tag_configure('active', background='#eef4ff')

    # ---------- 状态栏 ----------
    def _build_statusbar(self):
        self.status = tk.StringVar(value='就绪')
        bar = ttk.Frame(self.root, relief=tk.SUNKEN)
        bar.pack(side=tk.BOTTOM, fill=tk.X)
        ttk.Label(bar, textvariable=self.status, padding=(8, 3)).pack(side=tk.LEFT)
        self.pos_var = tk.StringVar(value='行 1 列 1')
        ttk.Label(bar, textvariable=self.pos_var, padding=(8, 3)).pack(side=tk.RIGHT)

    # ---------- 事件绑定 ----------
    def _bind_events(self):
        self.code.bind('<KeyRelease>', self._on_code_change)
        self.code.bind('<ButtonRelease-1>', self._on_code_change)
        self.code.bind('<<Modified>>', self._on_modified)
        # 全局快捷键：焦点在任意控件上都能触发
        self.root.bind_all('<Control-n>', lambda e: self.new_file())
        self.root.bind_all('<Control-o>', lambda e: self.open_file())
        self.root.bind_all('<Control-s>', lambda e: self.save_file())
        self.root.bind_all('<F5>', lambda e: self.run_code())
        self.root.bind_all('<F6>', lambda e: self.build_exe())
        self.root.protocol('WM_DELETE_WINDOW', self.on_close)

    # ---------- 行号 / 滚动 / 高亮 ----------
    def _on_code_yscroll(self, *args):
        if args:
            self.code.yview_moveto(args[0])
            self.lineno.yview_moveto(args[0])
        self.update_lineno()

    def update_lineno(self):
        line_count = int(self.code.index('end-1c').split('.')[0])
        lines = '\n'.join(str(i) for i in range(1, line_count + 1))
        self.lineno.config(state=tk.NORMAL)
        self.lineno.delete('1.0', tk.END)
        self.lineno.insert('1.0', lines)
        self.lineno.yview_moveto(self.code.yview()[0])
        self.lineno.config(state=tk.DISABLED)

    def _on_modified(self, event=None):
        if self.code.edit_modified():
            self.dirty = True
            self.code.edit_modified(False)
            self._update_title()
        self.update_lineno()

    def _on_code_change(self, event=None):
        self.highlight()
        self.update_cursor_pos()
        self.update_lineno()

    def update_cursor_pos(self):
        row, col = self.code.index(tk.INSERT).split('.')
        self.pos_var.set(f'行 {int(row)} 列 {int(col) + 1}')

    def highlight(self):
        import re
        self.code.tag_remove('kw', '1.0', tk.END)
        self.code.tag_remove('ty', '1.0', tk.END)
        self.code.tag_remove('str', '1.0', tk.END)
        self.code.tag_remove('num', '1.0', tk.END)
        self.code.tag_remove('cmt', '1.0', tk.END)
        self.code.tag_remove('fn', '1.0', tk.END)
        text = self.code.get('1.0', 'end-1c')
        idx = '1.0'
        for token in self._tokenize_for_highlight(text):
            kind, srow, scol, erow, ecol = token
            start = f'{srow}.{scol}'
            end = f'{erow}.{ecol}'
            tag = {'kw': 'kw', 'ty': 'ty', 'str': 'str', 'num': 'num',
                   'cmt': 'cmt', 'fn': 'fn'}.get(kind)
            if tag:
                self.code.tag_add(tag, start, end)

    def _tokenize_for_highlight(self, text):
        """简单的逐行高亮（注释/字符串/数字/关键字）。"""
        out = []
        for li, line in enumerate(text.split('\n'), start=1):
            # 注释
            ci = line.find('//')
            if ci >= 0:
                out.append(('cmt', li, ci, li, len(line)))
                line = line[:ci]
            for m in __import__('re').finditer(r'"(?:\\.|[^"\\])*"', line):
                out.append(('str', li, m.start(), li, m.end()))
            for m in __import__('re').finditer(r'\b\d+(?:\.\d+)?\b', line):
                out.append(('num', li, m.start(), li, m.end()))
            for m in __import__('re').finditer(r'[A-Za-z_]\w*', line):
                w = m.group()
                if w in KEYWORDS:
                    out.append(('kw', li, m.start(), li, m.end()))
                elif w in TYPES:
                    out.append(('ty', li, m.start(), li, m.end()))
            # 函数名 fn 后的标识符
            for m in __import__('re').finditer(r'\bfn\s+([A-Za-z_]\w*)', line):
                out.append(('fn', li, m.start(1), li, m.end(1)))
        return out

    # ---------- 标题 / 状态 ----------
    def _update_title(self):
        name = os.path.basename(self.current_path) if self.current_path else '未命名.whale'
        star = '*' if self.dirty else ''
        self.root.title(f'{star}{name} — Whale 鲸语工作台')

    def set_status(self, s):
        self.status.set(s)

    # ---------- 输出面板 ----------
    def append_output(self, text, tag=None):
        self.output.config(state=tk.NORMAL)
        if tag:
            self.output.insert(tk.END, text, tag)
        else:
            self.output.insert(tk.END, text)
        self.output.see(tk.END)
        self.output.config(state=tk.DISABLED)

    def clear_output(self):
        self.output.config(state=tk.NORMAL)
        self.output.delete('1.0', tk.END)
        self.output.config(state=tk.DISABLED)

    # ---------- 文档操作 ----------
    def _new_document(self, template=False):
        self.code.delete('1.0', tk.END)
        if template:
            self.code.insert('1.0', TEMPLATE)
        self.current_path = None
        self.dirty = False
        self.update_lineno()
        self.highlight()
        self.update_cursor_pos()
        self._update_title()

    def new_file(self):
        if not self._confirm_discard():
            return
        self._new_document(template=True)
        self.set_status('新建文档')

    def open_file(self):
        if not self._confirm_discard():
            return
        path = filedialog.askopenfilename(
            title='打开 Whale 程序',
            filetypes=[('Whale 文件', '*.whale'), ('所有文件', '*.*')])
        if not path:
            return
        self._load_path(path)

    def _load_path(self, path):
        try:
            with open(path, 'r', encoding='utf-8') as f:
                content = f.read()
        except Exception as e:
            messagebox.showerror('打开失败', str(e))
            return
        self.code.delete('1.0', tk.END)
        self.code.insert('1.0', content)
        self.current_path = path
        self.dirty = False
        self.update_lineno()
        self.highlight()
        self.update_cursor_pos()
        self._update_title()
        self.set_status('已打开 ' + path)

    def save_file(self):
        if self.current_path is None:
            return self.save_as()
        return self._write(self.current_path)

    def save_as(self):
        path = filedialog.asksaveasfilename(
            title='保存 Whale 程序',
            defaultextension='.whale',
            filetypes=[('Whale 文件', '*.whale'), ('所有文件', '*.*')])
        if not path:
            return False
        return self._write(path)

    def _write(self, path):
        try:
            with open(path, 'w', encoding='utf-8') as f:
                f.write(self.code.get('1.0', 'end-1c'))
        except Exception as e:
            messagebox.showerror('保存失败', str(e))
            return False
        self.current_path = path
        self.dirty = False
        self._update_title()
        self.set_status('已保存 ' + path)
        return True

    def _confirm_discard(self):
        if not self.dirty:
            return True
        ans = messagebox.askyesnocancel('有未保存的修改', '当前代码还没保存，是否先保存？')
        if ans is None:
            return False
        if ans:
            return self.save_file()
        return True

    def on_close(self):
        if self._confirm_discard():
            self.root.destroy()

    # ---------- 示例 ----------
    def _resource_dirs(self):
        dirs = [_HERE]
        if getattr(sys, 'frozen', False):
            mp = getattr(sys, '_MEIPASS', None)
            if mp:
                dirs.insert(0, mp)
            dirs.insert(0, os.path.dirname(sys.executable))
        return dirs

    def _find_examples_dir(self):
        for d in self._resource_dirs():
            for rel in (os.path.join('whale', 'examples'), 'examples'):
                p = os.path.join(d, rel)
                if os.path.isdir(p):
                    return p
        return None

    def _load_examples(self):
        self.examples = []
        d = self._find_examples_dir()
        if d:
            for fn in sorted(os.listdir(d)):
                if fn.endswith('.whale'):
                    self.examples.append((fn, os.path.join(d, fn)))
                    self.example_list.insert(tk.END, fn)

    def on_example(self, event=None):
        sel = self.example_list.curselection()
        if not sel:
            return
        idx = sel[0]
        if 0 <= idx < len(self.examples):
            if self._confirm_discard():
                self._load_path(self.examples[idx][1])

    # ---------- 运行 / 编译（后台线程） ----------
    def _current_code(self):
        return self.code.get('1.0', 'end-1c')

    def _set_busy(self, busy):
        state = tk.DISABLED if busy else tk.NORMAL
        self.run_btn.config(state=state)
        self.build_btn.config(state=state)
        self.stop_btn.config(state=tk.NORMAL if busy else tk.DISABLED)

    def run_code(self):
        if self.worker is not None:
            return
        self.clear_output()
        code = self._current_code()
        self.append_output('— 运行（解释模式）—\n', 'info')
        self._set_busy(True)
        self.set_status('运行中…')
        self.worker_id += 1
        wid = self.worker_id
        t = threading.Thread(target=self._run_worker, args=(wid, code), daemon=True)
        self.worker = t
        t.start()

    def _run_worker(self, wid, code):
        old_out, old_err = sys.stdout, sys.stderr
        stream = QueueStream(self.msg_q)
        sys.stdout = stream
        sys.stderr = stream
        try:
            tokens = Lexer(code).tokenize()
            program = Parser(tokens).parse()
            Checker().check(program)
            Interpreter(program).run()
            self.msg_q.put(('done', '运行结束。'))
        except SystemExit:
            pass
        except SyntaxError as e:
            self.msg_q.put(('err', '语法/词法错误：' + str(e) + '\n'))
        except TypeError as e:
            self.msg_q.put(('err', '类型错误：' + str(e) + '\n'))
        except RuntimeError as e:
            self.msg_q.put(('err', '运行时错误：' + str(e) + '\n'))
        except Exception as e:
            self.msg_q.put(('err', '错误：' + str(e) + '\n' + traceback.format_exc()))
        finally:
            sys.stdout, sys.stderr = old_out, old_err
            self.msg_q.put(('finished', wid))

    def build_exe(self):
        if self.worker is not None:
            return
        # 编译需要一个源文件路径
        if self.current_path is None:
            self.append_output('请先把程序保存为 .whale 文件，再编译成 exe。\n', 'err')
            if not self.save_as():
                return
        elif self.dirty:
            self.save_file()
        if not self.current_path:
            return
        path = self.current_path
        self.clear_output()
        self.append_output('— 编译成原生 exe（内置 C 编译器）—\n', 'info')
        self._set_busy(True)
        self.set_status('编译中…')
        self.worker_id += 1
        wid = self.worker_id
        t = threading.Thread(target=self._build_worker, args=(wid, path), daemon=True)
        self.worker = t
        t.start()

    def _build_worker(self, wid, src_path):
        q = self.msg_q
        try:
            with open(src_path, 'r', encoding='utf-8') as f:
                code = f.read()
            tokens = Lexer(code).tokenize()
            program = Parser(tokens).parse()
            Checker().check(program)
            Inliner(program).run(program)
            ConstFolder().fold_program(program)
            c_code = CCodeGen().generate(program)
            base = os.path.splitext(src_path)[0]
            c_path = base + '.c'
            with open(c_path, 'w', encoding='utf-8') as f:
                f.write(c_code)
            q.put(('out', '✓ 已生成 C 代码：' + c_path + '\n'))

            cc = None
            if whale_entry is not None:
                try:
                    cc = whale_entry.find_c_compiler()
                except Exception:
                    cc = None
            if cc is None:
                q.put(('err', '未找到内置 C 编译器（TCC）。\n'))
                q.put(('finished', wid))
                return
            exe = base + '.exe'
            cmd = [cc, os.path.abspath(c_path), '-o', os.path.abspath(exe), '-w']
            cc_dir = os.path.dirname(os.path.abspath(cc))
            q.put(('out', '✓ 使用编译器：' + os.path.basename(cc) + '\n'))
            r = subprocess.run(cmd, capture_output=True, text=True,
                               cwd=cc_dir, encoding='utf-8', errors='replace')
            if r.returncode != 0:
                q.put(('err', 'C 编译失败：\n' + (r.stderr or '') + '\n'))
            elif os.path.exists(exe):
                size_kb = os.path.getsize(exe) // 1024
                q.put(('ok', '✓ 成功生成原生 exe：' + exe +
                       f'（约 {size_kb} KB）\n'))
                q.put(('exe', exe))
            else:
                q.put(('err', '编译命令返回成功但没找到 exe。\n'))
        except SyntaxError as e:
            q.put(('err', '语法/词法错误：' + str(e) + '\n'))
        except TypeError as e:
            q.put(('err', '类型错误：' + str(e) + '\n'))
        except Exception as e:
            q.put(('err', '错误：' + str(e) + '\n' + traceback.format_exc()))
        finally:
            q.put(('finished', wid))

    def stop_worker(self):
        if self.worker is None:
            return
        # 向解释器工作线程注入异常，打断死循环
        import ctypes
        tid = None
        for t in threading.enumerate():
            if t is self.worker:
                tid = t.ident
                break
        if tid:
            ctypes.pythonapi.PyThreadState_SetAsyncExc(
                ctypes.c_long(tid), ctypes.py_object(KeyboardInterrupt))
        self.append_output('已请求停止。\n', 'info')

    # ---------- 轮询工作线程消息 ----------
    def _poll_queue(self):
        try:
            while True:
                kind, payload = self.msg_q.get_nowait()
                if kind == 'out':
                    self.append_output(payload)
                elif kind == 'err':
                    self.append_output(payload, 'err')
                elif kind == 'ok':
                    self.append_output(payload, 'ok')
                elif kind == 'info':
                    self.append_output(payload, 'info')
                elif kind == 'done':
                    self.append_output(payload + '\n', 'ok')
                elif kind == 'exe':
                    self.root.after(50, lambda p=payload: self._ask_run_exe(p))
                elif kind == 'finished':
                    if payload == self.worker_id:
                        self.worker = None
                        self._set_busy(False)
                        self.set_status('就绪')
        except queue.Empty:
            pass
        self.root.after(80, self._poll_queue)

    def _ask_run_exe(self, exe):
        if messagebox.askyesno('编译成功', '已生成：\n' + exe + '\n\n现在立即运行它吗？'):
            try:
                subprocess.Popen([exe], cwd=os.path.dirname(exe))
            except Exception as e:
                messagebox.showerror('运行失败', str(e))
        else:
            # 打开所在文件夹
            try:
                folder = os.path.dirname(exe)
                os.startfile(folder)
            except Exception:
                pass

    # ---------- 帮助 ----------
    def show_syntax(self):
        win = tk.Toplevel(self.root)
        win.title('Whale 语法快速参考')
        win.geometry('640x560')
        txt = scrolledtext.ScrolledText(win, font=self.code_font, wrap=tk.WORD)
        txt.pack(fill=tk.BOTH, expand=True)
        txt.insert('1.0', SYNTAX_HELP)
        txt.config(state=tk.DISABLED)

    def show_about(self):
        messagebox.showinfo(
            '关于 Whale',
            'Whale 鲸语工作台（图形版）\n\n'
            '一个零安装的编程语言学习环境：\n'
            '· 写代码、一键运行（内置解释器）\n'
            '· 一键编译成独立 exe（内置 TCC C 编译器）\n'
            '· 生成的 exe 可拷贝到任何 Windows 电脑运行\n\n'
            '快捷键：F5 运行，F6 编译，Ctrl+S 保存。')


TEMPLATE = '''// 欢迎使用 Whale 鲸语！
// 按 F5 运行，按 F6 编译成独立 exe。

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
'''

SYNTAX_HELP = '''Whale 鲸语 语法快速参考
=====================================

【程序结构】
程序由若干函数组成，入口是 main 函数，返回 int。

    fn main() -> int {
        print("hello");
        return 0;
    }

【数据类型】
    int     整数，例如 42、-7
    float   小数，例如 3.14、2.0
    bool    true / false
    string  字符串，例如 "你好"
    void    无返回值
    int[5]  长度为 5 的整数数组
    int*    整数指针

【变量】
    var x: int = 10;
    var name: string = "Whale";
    var f: float = 3.5;

【函数】
    fn add(a: int, b: int) -> int {
        return a + b;
    }

【控制流】
    if (x > 0) { ... } else { ... }
    while (x < 10) { ... }
    for (var i: int = 0; i < 10; i = i + 1) { ... }
    break;   continue;

【运算】
    算术：+ - * / %（整数除法/取模向 0 取整）
    比较：== != < > <= >=
    逻辑：&& || !（短路）
    字符串拼接："a" + "b"

【数组】
    var arr: int[3] = [1, 2, 3];
    print(arr[0]);
    arr[1] = 20;

【结构体】
    struct Point {
        x: int;
        y: int;
    }
    var p: Point = Point{3, 4};
    print(p.x);

【指针】
    var n: int = 40;
    var p: int* = &n;   // 取地址
    *p = 42;            // 解引用赋值

【输出】
    print(变量或表达式);

【编译成 exe】
命令行：whale 程序.whale --build
图形界面：按 F6，或点“编译成 exe”按钮。
生成的 exe 是原生程序，可独立分发。
'''


def main(initial_file=None):
    root = tk.Tk()
    WhaleIDE(root, initial_file=initial_file)
    root.mainloop()


if __name__ == '__main__':
    main()
