from . import ast_nodes as ast
from . import types as wt


class Sig:
    def __init__(self, name, params, ret):
        self.name, self.params, self.ret = name, params, ret


class Checker:
    def __init__(self):
        self.funcs = {}
        self.structs = {}
        self.scopes = []
        self.cur_ret = None
        self.loop_depth = 0
        self.errors = []

    def err(self, msg, line):
        self.errors.append(f'[行 {line}] {msg}')

    def push(self):
        self.scopes.append({})

    def pop(self):
        self.scopes.pop()

    def declare(self, name, typ, line):
        if name in self.scopes[-1]:
            self.err(f'重复声明变量 {name!r}', line)
        self.scopes[-1][name] = typ

    def lookup(self, name, line):
        for s in reversed(self.scopes):
            if name in s:
                return s[name]
        self.err(f'使用未声明的变量 {name!r}', line)
        return wt.INT

    def check(self, program):
        for st in program.structs:
            if st.name in self.structs:
                self.err(f'重复定义结构体 {st.name!r}', st.line)
            fields = []
            for f in st.fields:
                if any(f.name == n for n, _ in fields):
                    self.err(f'结构体 {st.name!r} 字段 {f.name!r} 重复', f.line)
                fields.append((f.name, f.type))
            self.structs[st.name] = wt.StructType(st.name, fields)

        for st in program.structs:
            for f in st.fields:
                self._check_type_exists(f.type, f.line)

        for fn in program.functions:
            if fn.name in self.funcs:
                self.err(f'重复定义函数 {fn.name!r}', fn.line)
            self._check_type_exists(fn.ret_type, fn.line)
            for p in fn.params:
                self._check_type_exists(p.type, p.line)
            self.funcs[fn.name] = Sig(
                fn.name, [(p.name, p.type) for p in fn.params], fn.ret_type)

        for fn in program.functions:
            self.check_fn(fn)

        if self.errors:
            raise TypeError('Whale 类型检查失败:\n' + '\n'.join(self.errors))

    def _check_type_exists(self, t, line):
        if t in (wt.INT, wt.FLOAT, wt.BOOL, wt.STRING, wt.VOID):
            return
        if isinstance(t, wt.ArrayType):
            return self._check_type_exists(t.elem, line)
        if isinstance(t, wt.PointerType):
            return self._check_type_exists(t.pointee, line)
        if isinstance(t, wt.StructType):
            if t.name not in self.structs:
                self.err(f'未知类型 {t.name!r}', line)
            return
        self.err(f'未知类型 {t!r}', line)

    def _struct_field_type(self, stype, field, line):
        if stype.name not in self.structs:
            self.err(f'未知结构体 {stype.name!r}', line)
            return wt.INT
        for n, t in self.structs[stype.name].fields:
            if n == field:
                return t
        self.err(f'结构体 {stype.name!r} 没有字段 {field!r}', line)
        return wt.INT

    def check_fn(self, fn):
        self.push()
        self.cur_ret = fn.ret_type
        for p in fn.params:
            self.declare(p.name, p.type, p.line)
        self.check_block(fn.body)
        self.pop()
        self.cur_ret = None

    def check_block(self, blk):
        self.push()
        for s in blk.stmts:
            self.check_stmt(s)
        self.pop()

    def check_stmt(self, s):
        if isinstance(s, ast.VarDecl):
            if s.expr is not None:
                et = self.check_expr(s.expr)
                if not self.assignable(s.type, et, s.expr):
                    self.err(f'变量 {s.name!r} 类型不匹配：声明 {s.type}，初始化为 {et}', s.line)
            self.declare(s.name, s.type, s.line)
        elif isinstance(s, ast.Assign):
            lt = self.check_lvalue(s.target)
            rt = self.check_expr(s.expr)
            if not self.assignable(lt, rt, s.expr):
                self.err(f'赋值类型不匹配：{lt} = {rt}', s.line)
        elif isinstance(s, ast.ExprStmt):
            self.check_expr(s.expr)
        elif isinstance(s, ast.If):
            ct = self.check_expr(s.cond)
            if ct != wt.BOOL:
                self.err(f'if 条件必须是 bool，得到 {ct}', s.line)
            self.check_block(s.then)
            if s.els:
                self.check_block(s.els)
        elif isinstance(s, ast.While):
            ct = self.check_expr(s.cond)
            if ct != wt.BOOL:
                self.err(f'while 条件必须是 bool，得到 {ct}', s.line)
            self.loop_depth += 1
            self.check_block(s.body)
            self.loop_depth -= 1
        elif isinstance(s, ast.For):
            self.push()
            if s.init:
                self.check_stmt(s.init)
            if s.cond:
                ct = self.check_expr(s.cond)
                if ct != wt.BOOL:
                    self.err(f'for 条件必须是 bool，得到 {ct}', s.line)
            if s.update:
                if isinstance(s.update, ast.Assign):
                    self.check_stmt(s.update)
                else:
                    self.check_expr(s.update)
            self.loop_depth += 1
            self.check_block(s.body)
            self.loop_depth -= 1
            self.pop()
        elif isinstance(s, ast.Return):
            if s.expr is None:
                if self.cur_ret != wt.VOID:
                    self.err(f'函数应返回 {self.cur_ret}，但 return 无值', s.line)
            else:
                rt = self.check_expr(s.expr)
                if not self.assignable(self.cur_ret, rt, s.expr):
                    self.err(f'return 类型不匹配：期望 {self.cur_ret}，得到 {rt}', s.line)
        elif isinstance(s, ast.Break):
            if self.loop_depth == 0:
                self.err('break 只能用于循环内', s.line)
        elif isinstance(s, ast.Continue):
            if self.loop_depth == 0:
                self.err('continue 只能用于循环内', s.line)
        elif isinstance(s, ast.Print):
            self.check_expr(s.expr)
        elif isinstance(s, ast.Block):
            self.check_block(s)
        else:
            self.err(f'未知语句 {type(s).__name__}', getattr(s, 'line', 0))

    def assignable(self, target, src, expr):
        if target == src:
            return True
        if target == wt.FLOAT and src == wt.INT and isinstance(expr, ast.Literal):
            return True
        return False

    def check_lvalue(self, e):
        if isinstance(e, ast.Ident):
            return self.lookup(e.name, e.line)
        if isinstance(e, ast.Index):
            at = self.check_expr(e.array)
            it = self.check_expr(e.index)
            if not isinstance(at, wt.ArrayType):
                self.err(f'索引目标不是数组，而是 {at}', e.line)
                return wt.INT
            if it != wt.INT:
                self.err(f'数组下标必须是 int，得到 {it}', e.line)
            return at.elem
        if isinstance(e, ast.FieldAccess):
            ot = self.check_expr(e.obj)
            if not isinstance(ot, wt.StructType):
                self.err(f'字段访问目标不是结构体，而是 {ot}', e.line)
                return wt.INT
            return self._struct_field_type(ot, e.field, e.line)
        if isinstance(e, ast.Unary) and e.op == '*':
            t = self.check_expr(e.expr)
            if not isinstance(t, wt.PointerType):
                self.err(f'* 需要指针类型，得到 {t}', e.line)
                return wt.INT
            return t.pointee
        self.err('不是合法左值', getattr(e, 'line', 0))
        return wt.INT

    def check_expr(self, e):
        if isinstance(e, ast.Literal):
            return {'int': wt.INT, 'float': wt.FLOAT,
                    'string': wt.STRING, 'bool': wt.BOOL}[e.kind]
        if isinstance(e, ast.Ident):
            return self.lookup(e.name, e.line)
        if isinstance(e, ast.ArrayLiteral):
            if not e.elements:
                self.err('空数组字面量暂不支持', e.line)
                return wt.INT
            et = self.check_expr(e.elements[0])
            for el in e.elements[1:]:
                t = self.check_expr(el)
                if t != et:
                    self.err(f'数组元素类型不一致：{et} vs {t}', e.line)
            return wt.ArrayType(et, len(e.elements))
        if isinstance(e, ast.StructLiteral):
            if e.type_name not in self.structs:
                self.err(f'未知结构体 {e.type_name!r}', e.line)
                return wt.INT
            st = self.structs[e.type_name]
            if len(e.elements) != len(st.fields):
                self.err(f'结构体 {e.type_name!r} 需要 {len(st.fields)} 个字段，'
                         f'实际提供 {len(e.elements)}', e.line)
            for i, el in enumerate(e.elements):
                et = self.check_expr(el)
                if i < len(st.fields):
                    fn, ft = st.fields[i]
                    if not self.assignable(ft, et, el):
                        self.err(f'结构体 {e.type_name!r} 字段 {fn!r}：'
                                 f'期望 {ft}，得到 {et}', e.line)
            return st
        if isinstance(e, ast.Index):
            at = self.check_expr(e.array)
            it = self.check_expr(e.index)
            if not isinstance(at, wt.ArrayType):
                self.err(f'不能索引非数组类型 {at}', e.line)
                return wt.INT
            if it != wt.INT:
                self.err(f'数组下标必须是 int，得到 {it}', e.line)
            return at.elem
        if isinstance(e, ast.FieldAccess):
            ot = self.check_expr(e.obj)
            if not isinstance(ot, wt.StructType):
                self.err(f'字段访问目标不是结构体，而是 {ot}', e.line)
                return wt.INT
            return self._struct_field_type(ot, e.field, e.line)
        if isinstance(e, ast.Unary):
            if e.op == '&':
                if not isinstance(e.expr, (ast.Ident, ast.Index, ast.FieldAccess, ast.Unary)):
                    self.err('& 只能作用于左值', e.line)
                    return wt.INT
                t = self.check_lvalue(e.expr)
                return wt.PointerType(t)
            if e.op == '*':
                t = self.check_expr(e.expr)
                if not isinstance(t, wt.PointerType):
                    self.err(f'* 需要指针类型，得到 {t}', e.line)
                    return wt.INT
                return t.pointee
            t = self.check_expr(e.expr)
            if e.op == '-':
                if t not in (wt.INT, wt.FLOAT):
                    self.err(f'一元 - 需要数字，得到 {t}', e.line)
                return t
            if e.op == '!':
                if t != wt.BOOL:
                    self.err(f'! 需要 bool，得到 {t}', e.line)
                return wt.BOOL
        if isinstance(e, ast.Binary):
            return self.check_binary(e)
        if isinstance(e, ast.Call):
            return self.check_call(e)
        self.err(f'未知表达式 {type(e).__name__}', getattr(e, 'line', 0))
        return wt.INT

    def check_binary(self, e):
        lt = self.check_expr(e.left)
        rt = self.check_expr(e.right)
        op = e.op
        if op in ('+', '-'):
            if lt == wt.STRING and rt == wt.STRING and op == '+':
                return wt.STRING
            if lt not in (wt.INT, wt.FLOAT) or rt not in (wt.INT, wt.FLOAT):
                self.err(f'{op!r} 需要数字，得到 {lt} 和 {rt}', e.line)
                return wt.INT
            return wt.FLOAT if wt.FLOAT in (lt, rt) else wt.INT
        if op in ('*', '/'):
            if lt not in (wt.INT, wt.FLOAT) or rt not in (wt.INT, wt.FLOAT):
                self.err(f'{op!r} 需要数字，得到 {lt} 和 {rt}', e.line)
                return wt.INT
            return wt.FLOAT if wt.FLOAT in (lt, rt) else wt.INT
        if op == '%':
            if lt != wt.INT or rt != wt.INT:
                self.err(f'% 只支持 int，得到 {lt} 和 {rt}', e.line)
            return wt.INT
        if op in ('==', '!='):
            if lt != rt and not ({lt, rt} <= {wt.INT, wt.FLOAT}):
                self.err(f'不能用 {op!r} 比较 {lt} 和 {rt}', e.line)
            return wt.BOOL
        if op in ('<', '>', '<=', '>='):
            if lt not in (wt.INT, wt.FLOAT) or rt not in (wt.INT, wt.FLOAT):
                self.err(f'{op!r} 需要数字，得到 {lt} 和 {rt}', e.line)
            return wt.BOOL
        if op in ('&&', '||'):
            if lt != wt.BOOL or rt != wt.BOOL:
                self.err(f'{op!r} 需要 bool，得到 {lt} 和 {rt}', e.line)
            return wt.BOOL
        self.err(f'未知二元运算符 {op!r}', e.line)
        return wt.INT

    def check_call(self, e):
        for a in e.args:
            self.check_expr(a)
        if e.name not in self.funcs:
            self.err(f'调用未定义函数 {e.name!r}', e.line)
            return wt.INT
        sig = self.funcs[e.name]
        if len(e.args) != len(sig.params):
            self.err(f'函数 {e.name!r} 需要 {len(sig.params)} 个参数，'
                     f'实际传入 {len(e.args)}', e.line)
        else:
            for i, (a, (_, pt)) in enumerate(zip(e.args, sig.params)):
                at = self.check_expr(a)
                if not self.assignable(pt, at, a):
                    self.err(f'函数 {e.name!r} 第 {i+1} 个参数：期望 {pt}，得到 {at}', e.line)
        return sig.ret
