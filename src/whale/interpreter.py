# whale/interpreter.py
# Whale 纯 Python 解释器：不依赖 clang / LLVM，直接遍历 AST 执行
import copy
from . import ast_nodes as ast
from . import types as wt


# ---------- 控制流信号 ----------
class ReturnSignal(Exception):
    def __init__(self, value):
        self.value = value


class BreakSignal(Exception):
    pass


class ContinueSignal(Exception):
    pass


# ---------- 可读写存储位置（模拟指针） ----------
class LValueRef:
    """代表一个存储位置：可以是变量作用域的某个名字、
    数组的某个下标、结构体的某个字段。取地址 &x 就返回它，
    解引用 *p 就读写 p.value。"""

    def __init__(self, container, key):
        self.container = container
        self.key = key

    @property
    def value(self):
        return self.container[self.key]

    @value.setter
    def value(self, v):
        self.container[self.key] = v


# ---------- 解释器 ----------
class Interpreter:
    def __init__(self, program):
        self.program = program
        self.funcs = {fn.name: fn for fn in program.functions}
        self.structs = {st.name: st for st in program.structs}
        self.scopes = []

    # --- 作用域 ---
    def push(self):
        self.scopes.append({})

    def pop(self):
        self.scopes.pop()

    def declare(self, name, value):
        self.scopes[-1][name] = value

    def lookup(self, name):
        for s in reversed(self.scopes):
            if name in s:
                return s[name]
        raise RuntimeError(f'未定义变量 {name!r}')

    def lookup_ref(self, name):
        for s in reversed(self.scopes):
            if name in s:
                return LValueRef(s, name)
        raise RuntimeError(f'未定义变量 {name!r}')

    # --- 入口 ---
    def run(self):
        if 'main' not in self.funcs:
            raise RuntimeError('没有 main 函数')
        return self.call_function(self.funcs['main'], [])

    def call_function(self, fn, args):
        self.push()
        try:
            for p, v in zip(fn.params, args):
                # 结构体按值传递（与 C/LLVM 后端一致），避免函数内外别名
                if isinstance(p.type, wt.StructType):
                    v = copy.deepcopy(v)
                self.declare(p.name, v)
            try:
                self.exec_stmts(fn.body.stmts, push_scope=False)
                return None
            except ReturnSignal as r:
                if isinstance(fn.ret_type, wt.StructType):
                    return copy.deepcopy(r.value)
                return r.value
        finally:
            self.pop()

    # --- 语句 ---
    def exec_stmts(self, stmts, push_scope=True):
        if push_scope:
            self.push()
        try:
            for s in stmts:
                self.exec_stmt(s)
        finally:
            if push_scope:
                self.pop()

    def exec_stmt(self, s):
        if isinstance(s, ast.VarDecl):
            if s.expr is None:
                v = self.default_value(s.type)
            else:
                v = self.eval_expr(s.expr)
                # 结构体变量声明即独立拷贝（值语义）
                if isinstance(s.type, wt.StructType):
                    v = copy.deepcopy(v)
            self.declare(s.name, v)
        elif isinstance(s, ast.Assign):
            ref = self.eval_lvalue(s.target)
            ref.value = self.eval_expr(s.expr)
        elif isinstance(s, ast.ExprStmt):
            self.eval_expr(s.expr)
        elif isinstance(s, ast.Print):
            self.do_print(self.eval_expr(s.expr))
        elif isinstance(s, ast.Return):
            v = self.eval_expr(s.expr) if s.expr else None
            raise ReturnSignal(v)
        elif isinstance(s, ast.Break):
            raise BreakSignal()
        elif isinstance(s, ast.Continue):
            raise ContinueSignal()
        elif isinstance(s, ast.If):
            if self.eval_expr(s.cond):
                self.exec_stmts(s.then.stmts)
            elif s.els:
                self.exec_stmts(s.els.stmts)
        elif isinstance(s, ast.While):
            while self.eval_expr(s.cond):
                try:
                    self.exec_stmts(s.body.stmts)
                except BreakSignal:
                    break
                except ContinueSignal:
                    continue
        elif isinstance(s, ast.For):
            self.push()
            try:
                if s.init:
                    self.exec_stmt(s.init)
                while s.cond is None or self.eval_expr(s.cond):
                    try:
                        self.exec_stmts(s.body.stmts)
                    except BreakSignal:
                        break
                    except ContinueSignal:
                        pass
                    if s.update:
                        if isinstance(s.update, ast.Assign):
                            self.exec_stmt(s.update)
                        else:
                            self.eval_expr(s.update)
            finally:
                self.pop()
        elif isinstance(s, ast.Block):
            self.exec_stmts(s.stmts)
        else:
            raise RuntimeError(f'未支持语句 {type(s).__name__}')

    # --- 打印 ---
    def do_print(self, v):
        # 贴近 LLVM 后端：bool 打印成 0/1，float 用 %g
        if isinstance(v, bool):
            print('1' if v else '0')
        elif isinstance(v, float):
            print(f'{v:g}')
        else:
            print(v)

    # --- 默认值 ---
    def default_value(self, t):
        if t == wt.INT:
            return 0
        if t == wt.FLOAT:
            return 0.0
        if t == wt.BOOL:
            return False
        if t == wt.STRING:
            return ''
        if t == wt.VOID:
            return None
        if isinstance(t, wt.ArrayType):
            return [self.default_value(t.elem) for _ in range(t.size)]
        if isinstance(t, wt.PointerType):
            return None
        if isinstance(t, wt.StructType):
            st = self.structs.get(t.name)
            if st is None:
                raise RuntimeError(f'未知结构体 {t.name}')
            return {f.name: self.default_value(f.type) for f in st.fields}
        raise RuntimeError(f'无法构造默认值 {t}')

    # --- 左值（指针语义核心） ---
    def eval_lvalue(self, e):
        if isinstance(e, ast.Ident):
            return self.lookup_ref(e.name)
        if isinstance(e, ast.Index):
            arr = self.eval_expr(e.array)
            idx = self.eval_expr(e.index)
            if not isinstance(arr, list):
                raise RuntimeError('下标访问目标不是数组')
            return LValueRef(arr, idx)
        if isinstance(e, ast.FieldAccess):
            obj = self.eval_expr(e.obj)
            if not isinstance(obj, dict):
                raise RuntimeError('字段访问目标不是结构体')
            return LValueRef(obj, e.field)
        if isinstance(e, ast.Unary) and e.op == '*':
            ref = self.eval_expr(e.expr)
            if not isinstance(ref, LValueRef):
                raise RuntimeError('解引用目标不是指针')
            return ref
        raise RuntimeError(f'不是合法左值：{type(e).__name__}')

    # --- 表达式 ---
    def eval_expr(self, e):
        if isinstance(e, ast.Literal):
            if e.kind == 'int':
                return int(e.value)
            if e.kind == 'float':
                return float(e.value)
            if e.kind == 'bool':
                return e.value == 'true'
            if e.kind == 'string':
                return e.value
        if isinstance(e, ast.Ident):
            return self.lookup(e.name)
        if isinstance(e, ast.ArrayLiteral):
            return [self.eval_expr(x) for x in e.elements]
        if isinstance(e, ast.StructLiteral):
            st = self.structs.get(e.type_name)
            if st is None:
                raise RuntimeError(f'未知结构体 {e.type_name}')
            vals = [self.eval_expr(x) for x in e.elements]
            return {f.name: v for f, v in zip(st.fields, vals)}
        if isinstance(e, ast.Index):
            arr = self.eval_expr(e.array)
            idx = self.eval_expr(e.index)
            return arr[idx]
        if isinstance(e, ast.FieldAccess):
            obj = self.eval_expr(e.obj)
            return obj[e.field]
        if isinstance(e, ast.Unary):
            if e.op == '&':
                return self.eval_lvalue(e.expr)
            if e.op == '*':
                ref = self.eval_expr(e.expr)
                if not isinstance(ref, LValueRef):
                    raise RuntimeError('解引用目标不是指针')
                return ref.value
            v = self.eval_expr(e.expr)
            if e.op == '-':
                return -v
            if e.op == '!':
                return not v
        if isinstance(e, ast.Binary):
            return self.eval_binary(e)
        if isinstance(e, ast.Call):
            fn = self.funcs.get(e.name)
            if fn is None:
                raise RuntimeError(f'未定义函数 {e.name}')
            args = [self.eval_expr(a) for a in e.args]
            return self.call_function(fn, args)
        raise RuntimeError(f'未支持表达式：{type(e).__name__}')

    # --- 二元运算 ---
    def eval_binary(self, e):
        op = e.op
        # 短路
        if op == '&&':
            l = self.eval_expr(e.left)
            if not l:
                return False
            return bool(self.eval_expr(e.right))
        if op == '||':
            l = self.eval_expr(e.left)
            if l:
                return True
            return bool(self.eval_expr(e.right))

        l = self.eval_expr(e.left)
        r = self.eval_expr(e.right)

        if op == '+':
            return l + r
        if op == '-':
            return l - r
        if op == '*':
            return l * r
        if op == '/':
            if isinstance(l, int) and isinstance(r, int):
                if r == 0:
                    raise RuntimeError('除零')
                q = abs(l) // abs(r)
                return q if (l >= 0) == (r >= 0) else -q
            return l / r
        if op == '%':
            if r == 0:
                raise RuntimeError('除零')
            q = abs(l) // abs(r)
            q = q if (l >= 0) == (r >= 0) else -q
            return l - q * r
        if op == '==':
            return l == r
        if op == '!=':
            return l != r
        if op == '<':
            return l < r
        if op == '>':
            return l > r
        if op == '<=':
            return l <= r
        if op == '>=':
            return l >= r
        raise RuntimeError(f'未支持运算符 {op!r}')
