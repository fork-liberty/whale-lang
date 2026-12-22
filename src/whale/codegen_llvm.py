from . import ast_nodes as ast
from . import types as wt

RUNTIME = '''
declare ptr @malloc(i64)
declare i64 @strlen(ptr)
declare ptr @memcpy(ptr, ptr, i64)

define ptr @whale_str_concat(ptr %a, ptr %b) {
entry:
  %la = call i64 @strlen(ptr %a)
  %lb = call i64 @strlen(ptr %b)
  %total = add i64 %la, %lb
  %size = add i64 %total, 1
  %buf = call ptr @malloc(i64 %size)
  call ptr @memcpy(ptr %buf, ptr %a, i64 %la)
  %tail = getelementptr inbounds i8, ptr %buf, i64 %la
  %lb1 = add i64 %lb, 1
  call ptr @memcpy(ptr %tail, ptr %b, i64 %lb1)
  ret ptr %buf
}
'''


class LLVMCodeGen:
    def __init__(self):
        self.header = ['declare i32 @printf(ptr noundef, ...)']
        self.struct_decls = []
        self.str_decls = []
        self.bodies = []
        self.strings = {}
        self.str_count = 0
        self.funcs = {}
        self.struct_types = {}

        self.lines = []
        self.regc = 0
        self.labc = 0
        self.localc = 0
        self.scopes = []
        self.cur_ret = None
        self.terminated = False
        self.break_stack = []
        self.cont_stack = []

        self.var_names = {}
        self.sc_slots = []
        self.sc_idx = 0

    def _r(self):
        r = f'%t{self.regc}'
        self.regc += 1
        return r

    def _l(self, p='L'):
        l = f'{p}.{self.labc}'
        self.labc += 1
        return l

    def _e(self, line):
        self.lines.append('  ' + line)

    def _label(self, name):
        self.lines.append(f'{name}:')

    def _push(self):
        self.scopes.append({})

    def _pop(self):
        self.scopes.pop()

    def _declare(self, name, typ, ptr):
        self.scopes[-1][name] = (ptr, typ)

    def _lookup(self, name):
        for s in reversed(self.scopes):
            if name in s:
                return s[name]
        raise Exception(f'未声明变量 {name}')

    def _ty(self, t):
        if t == wt.INT:
            return 'i64'
        if t == wt.FLOAT:
            return 'double'
        if t == wt.BOOL:
            return 'i1'
        if t == wt.STRING:
            return 'ptr'
        if t == wt.VOID:
            return 'void'
        if isinstance(t, wt.ArrayType):
            return f'[{t.size} x {self._ty(t.elem)}]'
        if isinstance(t, wt.PointerType):
            return 'ptr'
        if isinstance(t, wt.StructType):
            return f'%{t.name}'
        raise ValueError(f'未知类型 {t}')

    def _str_label(self, s):
        if s in self.strings:
            return self.strings[s]
        label = f'@.str.{self.str_count}'
        self.str_count += 1
        self.strings[s] = label
        esc = self._escape(s) + '\\00'
        n = len(s.encode('utf-8')) + 1
        self.str_decls.append(
            f'{label} = private unnamed_addr constant [{n} x i8] c"{esc}"')
        return label

    def _escape(self, s):
        out = ''
        for c in s:
            if c == '\\':
                out += '\\5C'
            elif c == '"':
                out += '\\22'
            elif c == '\n':
                out += '\\0A'
            elif c == '\t':
                out += '\\09'
            elif ord(c) < 32:
                out += f'\\{ord(c):02X}'
            else:
                out += c
        return out

    def _str_ptr(self, s):
        label = self._str_label(s)
        n = len(s.encode('utf-8')) + 1
        reg = self._r()
        self._e(f'{reg} = getelementptr inbounds [{n} x i8], ptr {label}, i64 0, i64 0')
        return reg

    def _collect_vars(self, stmts):
        for s in stmts:
            if isinstance(s, ast.VarDecl):
                self.var_names[id(s)] = f'{s.name}.{self.localc}'
                self.localc += 1
            elif isinstance(s, ast.Block):
                self._collect_vars(s.stmts)
            elif isinstance(s, ast.If):
                self._collect_vars(s.then.stmts)
                if s.els:
                    self._collect_vars(s.els.stmts)
            elif isinstance(s, ast.While):
                self._collect_vars(s.body.stmts)
            elif isinstance(s, ast.For):
                if s.init and isinstance(s.init, ast.VarDecl):
                    self._collect_vars([s.init])
                self._collect_vars(s.body.stmts)

    def _count_short_circuit(self, stmts):
        count = 0

        def we(e):
            nonlocal count
            if isinstance(e, ast.Binary):
                if e.op in ('&&', '||'):
                    count += 1
                we(e.left)
                we(e.right)
            elif isinstance(e, ast.Unary):
                we(e.expr)
            elif isinstance(e, ast.Call):
                for a in e.args:
                    we(a)
            elif isinstance(e, ast.Index):
                we(e.array)
                we(e.index)
            elif isinstance(e, ast.FieldAccess):
                we(e.obj)
            elif isinstance(e, ast.ArrayLiteral):
                for el in e.elements:
                    we(el)
            elif isinstance(e, ast.StructLiteral):
                for el in e.elements:
                    we(el)

        def ws(s):
            if isinstance(s, ast.VarDecl):
                if s.expr:
                    we(s.expr)
            elif isinstance(s, ast.Assign):
                we(s.target)
                we(s.expr)
            elif isinstance(s, ast.ExprStmt):
                we(s.expr)
            elif isinstance(s, ast.Print):
                we(s.expr)
            elif isinstance(s, ast.Return):
                if s.expr:
                    we(s.expr)
            elif isinstance(s, ast.If):
                we(s.cond)
                for x in s.then.stmts:
                    ws(x)
                if s.els:
                    for x in s.els.stmts:
                        ws(x)
            elif isinstance(s, ast.While):
                we(s.cond)
                for x in s.body.stmts:
                    ws(x)
            elif isinstance(s, ast.For):
                if s.init:
                    ws(s.init)
                if s.cond:
                    we(s.cond)
                if s.update:
                    we(s.update)
                for x in s.body.stmts:
                    ws(x)
            elif isinstance(s, ast.Block):
                for x in s.stmts:
                    ws(x)

        for s in stmts:
            ws(s)
        return count

    def _next_sc(self):
        if self.sc_idx >= len(self.sc_slots):
            raise Exception('短路临时槽位不足（内部错误）')
        r = self.sc_slots[self.sc_idx]
        self.sc_idx += 1
        return r

    def generate(self, program):
        for st in program.structs:
            self.struct_types[st.name] = wt.StructType(
                st.name, [(f.name, f.type) for f in st.fields])
            field_ll = ', '.join(self._ty(f.type) for f in st.fields) or 'i8'
            self.struct_decls.append(f'%{st.name} = type {{ {field_ll} }}')

        for fn in program.functions:
            self.funcs[fn.name] = fn

        # 说明：用户自定义函数不生成 declare。LLVM IR 支持函数前向引用，
        # 调用后面才定义的函数时会自动建立声明；若再 declare 同名函数，
        # 紧接着的 define 会被判定为“函数重复定义”。
        for fn in program.functions:
            self._gen_fn(fn)

        parts = [self.header[0], '']
        if self.struct_decls:
            parts += self.struct_decls + ['']
        if len(self.header) > 1:
            parts += self.header[1:] + ['']
        parts += [RUNTIME, '']
        parts += self.str_decls
        if self.str_decls:
            parts += ['']
        parts += self.bodies
        return '\n'.join(parts)

    def _gen_fn(self, fn):
        self.lines = []
        self.regc = 0
        self.labc = 0
        self.localc = 0
        self.scopes = [{}]
        self.terminated = False
        self.cur_ret = fn.ret_type
        self.var_names = {}
        self.sc_slots = []
        self.sc_idx = 0

        self._collect_vars(fn.body.stmts)
        n_sc = self._count_short_circuit(fn.body.stmts)

        self._label('entry')
        for decl in self._iter_decls(fn.body.stmts):
            llvm = self.var_names[id(decl)]
            self._e(f'%{llvm} = alloca {self._ty(decl.type)}')
        for i in range(n_sc):
            name = f'sc.{self.localc}'
            self.localc += 1
            self._e(f'%{name} = alloca i1')
            self.sc_slots.append('%' + name)

        param_decls = []
        for p in fn.params:
            ptr = self._r()
            self._e(f'{ptr} = alloca {self._ty(p.type)}')
            self._e(f'store {self._ty(p.type)} %{p.name}.arg, ptr {ptr}')
            self._declare(p.name, p.type, ptr)
            param_decls.append(f'{self._ty(p.type)} %{p.name}.arg')

        for s in fn.body.stmts:
            self._gen_stmt(s)

        if not self.terminated:
            if fn.ret_type == wt.VOID:
                self._e('ret void')
            elif isinstance(fn.ret_type, wt.StructType):
                self._e(f'ret {self._ty(fn.ret_type)} zeroinitializer')
            elif isinstance(fn.ret_type, wt.ArrayType):
                self._e(f'ret {self._ty(fn.ret_type)} zeroinitializer')
            elif isinstance(fn.ret_type, wt.PointerType):
                self._e(f'ret {self._ty(fn.ret_type)} null')
            else:
                self._e(f'ret {self._ty(fn.ret_type)} 0')

        head = f'define {self._ty(fn.ret_type)} @{fn.name}({", ".join(param_decls)}) {{'
        self.bodies.append(head)
        self.bodies.extend(self.lines)
        self.bodies.append('}')
        self.bodies.append('')

    def _iter_decls(self, stmts):
        for s in stmts:
            if isinstance(s, ast.VarDecl):
                yield s
            elif isinstance(s, ast.Block):
                yield from self._iter_decls(s.stmts)
            elif isinstance(s, ast.If):
                yield from self._iter_decls(s.then.stmts)
                if s.els:
                    yield from self._iter_decls(s.els.stmts)
            elif isinstance(s, ast.While):
                yield from self._iter_decls(s.body.stmts)
            elif isinstance(s, ast.For):
                if s.init and isinstance(s.init, ast.VarDecl):
                    yield s.init
                yield from self._iter_decls(s.body.stmts)

    def _gen_stmt(self, s):
        if self.terminated:
            return
        if isinstance(s, ast.VarDecl):
            return self._gen_var(s)
        if isinstance(s, ast.Assign):
            return self._gen_assign(s)
        if isinstance(s, ast.ExprStmt):
            self._gen_expr(s.expr)
            return
        if isinstance(s, ast.Print):
            return self._gen_print(s.expr)
        if isinstance(s, ast.Return):
            if s.expr is None:
                self._e('ret void')
            else:
                v, t = self._gen_expr(s.expr)
                v = self._coerce(v, t, self.cur_ret)
                self._e(f'ret {self._ty(self.cur_ret)} {v}')
            self.terminated = True
            return
        if isinstance(s, ast.Break):
            if not self.break_stack:
                raise Exception('break 出现在循环外')
            self._e(f'br label %{self.break_stack[-1]}')
            self.terminated = True
            return
        if isinstance(s, ast.Continue):
            if not self.cont_stack:
                raise Exception('continue 出现在循环外')
            self._e(f'br label %{self.cont_stack[-1]}')
            self.terminated = True
            return
        if isinstance(s, ast.If):
            cv, _ = self._gen_expr(s.cond)
            then_l = self._l('if.then')
            else_l = self._l('if.else')
            end_l = self._l('if.end')
            if s.els:
                self._e(f'br i1 {cv}, label %{then_l}, label %{else_l}')
            else:
                self._e(f'br i1 {cv}, label %{then_l}, label %{end_l}')
            self._label(then_l)
            self.terminated = False
            for st in s.then.stmts:
                self._gen_stmt(st)
            if not self.terminated:
                self._e(f'br label %{end_l}')
            if s.els:
                self._label(else_l)
                self.terminated = False
                for st in s.els.stmts:
                    self._gen_stmt(st)
                if not self.terminated:
                    self._e(f'br label %{end_l}')
            self._label(end_l)
            self.terminated = False
            return
        if isinstance(s, ast.While):
            cond_l = self._l('wh.cond')
            body_l = self._l('wh.body')
            end_l = self._l('wh.end')
            self.break_stack.append(end_l)
            self.cont_stack.append(cond_l)
            self._e(f'br label %{cond_l}')
            self._label(cond_l)
            self.terminated = False
            cv, _ = self._gen_expr(s.cond)
            self._e(f'br i1 {cv}, label %{body_l}, label %{end_l}')
            self._label(body_l)
            self.terminated = False
            for st in s.body.stmts:
                self._gen_stmt(st)
            if not self.terminated:
                self._e(f'br label %{cond_l}')
            self._label(end_l)
            self.terminated = False
            self.break_stack.pop()
            self.cont_stack.pop()
            return
        if isinstance(s, ast.For):
            self._push()
            if s.init:
                self._gen_stmt(s.init)
            cond_l = self._l('for.cond')
            body_l = self._l('for.body')
            upd_l = self._l('for.upd')
            end_l = self._l('for.end')
            self.break_stack.append(end_l)
            self.cont_stack.append(upd_l)
            self._e(f'br label %{cond_l}')
            self._label(cond_l)
            self.terminated = False
            if s.cond:
                cv, _ = self._gen_expr(s.cond)
                self._e(f'br i1 {cv}, label %{body_l}, label %{end_l}')
            else:
                self._e(f'br label %{body_l}')
            self._label(body_l)
            self.terminated = False
            for st in s.body.stmts:
                self._gen_stmt(st)
            if not self.terminated:
                self._e(f'br label %{upd_l}')
            self._label(upd_l)
            self.terminated = False
            if s.update:
                if isinstance(s.update, ast.Assign):
                    self._gen_stmt(s.update)
                else:
                    self._gen_expr(s.update)
            self._e(f'br label %{cond_l}')
            self._label(end_l)
            self.terminated = False
            self.break_stack.pop()
            self.cont_stack.pop()
            self._pop()
            return
        if isinstance(s, ast.Block):
            self._push()
            for st in s.stmts:
                self._gen_stmt(st)
            self._pop()
            return
        raise Exception(f'未知语句 {type(s).__name__}')

    def _gen_var(self, s):
        llvm_name = self.var_names[id(s)]
        ptr = '%' + llvm_name
        self._declare(s.name, s.type, ptr)
        if s.expr is None:
            return
        if isinstance(s.type, wt.StructType) and isinstance(s.expr, ast.StructLiteral):
            self._store_struct_literal(ptr, s.type, s.expr)
            return
        if isinstance(s.type, wt.ArrayType) and isinstance(s.expr, ast.ArrayLiteral):
            for i, el in enumerate(s.expr.elements):
                v, t = self._gen_expr(el)
                v = self._coerce(v, t, s.type.elem)
                ep = self._r()
                self._e(f'{ep} = getelementptr inbounds {self._ty(s.type)}, '
                        f'ptr {ptr}, i64 0, i64 {i}')
                self._e(f'store {self._ty(s.type.elem)} {v}, ptr {ep}')
            return
        v, t = self._gen_expr(s.expr)
        v = self._coerce(v, t, s.type)
        self._e(f'store {self._ty(s.type)} {v}, ptr {ptr}')

    def _store_struct_literal(self, ptr, stype, lit):
        st = self.struct_types[stype.name]
        for i, el in enumerate(lit.elements):
            v, t = self._gen_expr(el)
            fn, ft = st.fields[i]
            v = self._coerce(v, t, ft)
            ep = self._r()
            self._e(f'{ep} = getelementptr inbounds {self._ty(stype)}, '
                    f'ptr {ptr}, i32 0, i32 {i}')
            self._e(f'store {self._ty(ft)} {v}, ptr {ep}')

    def _gen_assign(self, s):
        if isinstance(s.expr, ast.StructLiteral):
            ptr, tt = self._gen_lvalue(s.target)
            if isinstance(tt, wt.StructType):
                self._store_struct_literal(ptr, tt, s.expr)
                return
        v, t = self._gen_expr(s.expr)
        ptr, tt = self._gen_lvalue(s.target)
        v = self._coerce(v, t, tt)
        self._e(f'store {self._ty(tt)} {v}, ptr {ptr}')

    def _gen_lvalue(self, e):
        if isinstance(e, ast.Ident):
            return self._lookup(e.name)
        if isinstance(e, ast.Index):
            arr_ptr, arr_t = self._gen_lvalue(e.array)
            if not isinstance(arr_t, wt.ArrayType):
                raise Exception('索引目标不是数组')
            idx, _ = self._gen_expr(e.index)
            ep = self._r()
            self._e(f'{ep} = getelementptr inbounds {self._ty(arr_t)}, '
                    f'ptr {arr_ptr}, i64 0, i64 {idx}')
            return (ep, arr_t.elem)
        if isinstance(e, ast.FieldAccess):
            obj_ptr, obj_t = self._gen_lvalue(e.obj)
            if not isinstance(obj_t, wt.StructType):
                raise Exception('字段访问目标不是结构体')
            st = self.struct_types.get(obj_t.name)
            if st is None:
                raise Exception(f'未知结构体 {obj_t.name}')
            idx, field_t = None, None
            for i, (n, t) in enumerate(st.fields):
                if n == e.field:
                    idx, field_t = i, t
                    break
            if idx is None:
                raise Exception(f'结构体 {obj_t.name} 无字段 {e.field}')
            r = self._r()
            self._e(f'{r} = getelementptr inbounds {self._ty(obj_t)}, '
                    f'ptr {obj_ptr}, i32 0, i32 {idx}')
            return (r, field_t)
        if isinstance(e, ast.Unary) and e.op == '*':
            v, t = self._gen_expr(e.expr)
            if not isinstance(t, wt.PointerType):
                raise Exception(f'* 需要指针类型，得到 {t}')
            return (v, t.pointee)
        raise Exception(f'不是合法左值：{type(e).__name__}')

    def _gen_print(self, e):
        v, t = self._gen_expr(e)
        if t == wt.INT:
            f = self._str_ptr('%lld\n')
            self._e(f'call i32 (ptr, ...) @printf(ptr {f}, i64 {v})')
        elif t == wt.FLOAT:
            f = self._str_ptr('%g\n')
            self._e(f'call i32 (ptr, ...) @printf(ptr {f}, double {v})')
        elif t == wt.BOOL:
            ext = self._r()
            self._e(f'{ext} = zext i1 {v} to i64')
            f = self._str_ptr('%lld\n')
            self._e(f'call i32 (ptr, ...) @printf(ptr {f}, i64 {ext})')
        elif t == wt.STRING:
            f = self._str_ptr('%s\n')
            self._e(f'call i32 (ptr, ...) @printf(ptr {f}, ptr {v})')
        else:
            raise Exception(f'不能打印类型 {t}')

    def _coerce(self, v, src, dst):
        if src == dst:
            return v
        if src == wt.INT and dst == wt.FLOAT:
            r = self._r()
            self._e(f'{r} = sitofp i64 {v} to double')
            return r
        if src == wt.INT and dst == wt.BOOL:
            r = self._r()
            self._e(f'{r} = icmp ne i64 {v}, 0')
            return r
        raise Exception(f'无法把 {src} 隐式转换为 {dst}')

    def _gen_expr(self, e):
        if isinstance(e, ast.Literal):
            if e.kind == 'int':
                return (e.value, wt.INT)
            if e.kind == 'float':
                return (e.value, wt.FLOAT)
            if e.kind == 'bool':
                return ('1' if e.value == 'true' else '0', wt.BOOL)
            if e.kind == 'string':
                return (self._str_ptr(e.value), wt.STRING)
        if isinstance(e, ast.Ident):
            ptr, t = self._lookup(e.name)
            r = self._r()
            self._e(f'{r} = load {self._ty(t)}, ptr {ptr}')
            return (r, t)
        if isinstance(e, ast.Index):
            ptr, t = self._gen_lvalue(e)
            r = self._r()
            self._e(f'{r} = load {self._ty(t)}, ptr {ptr}')
            return (r, t)
        if isinstance(e, ast.FieldAccess):
            ptr, t = self._gen_lvalue(e)
            r = self._r()
            self._e(f'{r} = load {self._ty(t)}, ptr {ptr}')
            return (r, t)
        if isinstance(e, ast.StructLiteral):
            raise Exception('结构体字面量只能用于变量声明或赋值')
        if isinstance(e, ast.Unary):
            if e.op == '&':
                ptr, t = self._gen_lvalue(e.expr)
                return (ptr, wt.PointerType(t))
            if e.op == '*':
                v, t = self._gen_expr(e.expr)
                if not isinstance(t, wt.PointerType):
                    raise Exception(f'* 需要指针类型，得到 {t}')
                r = self._r()
                self._e(f'{r} = load {self._ty(t.pointee)}, ptr {v}')
                return (r, t.pointee)
            v, t = self._gen_expr(e.expr)
            if e.op == '-':
                r = self._r()
                if t == wt.FLOAT:
                    self._e(f'{r} = fneg double {v}')
                else:
                    self._e(f'{r} = sub i64 0, {v}')
                return (r, t)
            if e.op == '!':
                r = self._r()
                self._e(f'{r} = xor i1 {v}, 1')
                return (r, wt.BOOL)
        if isinstance(e, ast.Binary):
            return self._gen_bin(e)
        if isinstance(e, ast.Call):
            return self._gen_call(e)
        raise Exception(f'未知表达式 {type(e).__name__}')

    def _gen_bin(self, e):
        if e.op == '&&':
            return self._gen_and(e)
        if e.op == '||':
            return self._gen_or(e)
        lv, lt = self._gen_expr(e.left)
        rv, rt = self._gen_expr(e.right)
        if lt == wt.INT and rt == wt.FLOAT:
            lv = self._coerce(lv, wt.INT, wt.FLOAT)
            lt = wt.FLOAT
        elif lt == wt.FLOAT and rt == wt.INT:
            rv = self._coerce(rv, wt.INT, wt.FLOAT)
            rt = wt.FLOAT
        op = e.op
        if lt == wt.STRING and rt == wt.STRING and op == '+':
            r = self._r()
            self._e(f'{r} = call ptr @whale_str_concat(ptr {lv}, ptr {rv})')
            return (r, wt.STRING)
        r = self._r()
        if op == '+':
            self._e(f'{r} = {"fadd" if lt == wt.FLOAT else "add"} {self._ty(lt)} {lv}, {rv}')
            return (r, lt)
        if op == '-':
            self._e(f'{r} = {"fsub" if lt == wt.FLOAT else "sub"} {self._ty(lt)} {lv}, {rv}')
            return (r, lt)
        if op == '*':
            self._e(f'{r} = {"fmul" if lt == wt.FLOAT else "mul"} {self._ty(lt)} {lv}, {rv}')
            return (r, lt)
        if op == '/':
            self._e(f'{r} = {"fdiv" if lt == wt.FLOAT else "sdiv"} {self._ty(lt)} {lv}, {rv}')
            return (r, lt)
        if op == '%':
            self._e(f'{r} = srem i64 {lv}, {rv}')
            return (r, wt.INT)
        if op in ('==', '!='):
            if lt == wt.FLOAT:
                cmp = 'oeq' if op == '==' else 'one'
                self._e(f'{r} = fcmp {cmp} double {lv}, {rv}')
            elif lt == wt.STRING:
                cmp = 'eq' if op == '==' else 'ne'
                self._e(f'{r} = icmp {cmp} ptr {lv}, {rv}')
            elif lt == wt.BOOL:
                cmp = 'eq' if op == '==' else 'ne'
                self._e(f'{r} = icmp {cmp} i1 {lv}, {rv}')
            else:
                cmp = 'eq' if op == '==' else 'ne'
                self._e(f'{r} = icmp {cmp} i64 {lv}, {rv}')
            return (r, wt.BOOL)
        if op in ('<', '>', '<=', '>='):
            if lt == wt.FLOAT:
                m = {'<': 'olt', '>': 'ogt', '<=': 'ole', '>=': 'oge'}[op]
                self._e(f'{r} = fcmp {m} double {lv}, {rv}')
            else:
                m = {'<': 'slt', '>': 'sgt', '<=': 'sle', '>=': 'sge'}[op]
                self._e(f'{r} = icmp {m} i64 {lv}, {rv}')
            return (r, wt.BOOL)
        raise Exception(f'未知二元运算符 {op}')

    def _gen_and(self, e):
        tmp = self._next_sc()
        lv, _ = self._gen_expr(e.left)
        rhs = self._l('and.rhs')
        end = self._l('and.end')
        self._e(f'store i1 0, ptr {tmp}')
        self._e(f'br i1 {lv}, label %{rhs}, label %{end}')
        self._label(rhs)
        self.terminated = False
        rv, _ = self._gen_expr(e.right)
        self._e(f'store i1 {rv}, ptr {tmp}')
        self._e(f'br label %{end}')
        self._label(end)
        self.terminated = False
        res = self._r()
        self._e(f'{res} = load i1, ptr {tmp}')
        return (res, wt.BOOL)

    def _gen_or(self, e):
        tmp = self._next_sc()
        lv, _ = self._gen_expr(e.left)
        rhs = self._l('or.rhs')
        end = self._l('or.end')
        self._e(f'store i1 1, ptr {tmp}')
        self._e(f'br i1 {lv}, label %{end}, label %{rhs}')
        self._label(rhs)
        self.terminated = False
        rv, _ = self._gen_expr(e.right)
        self._e(f'store i1 {rv}, ptr {tmp}')
        self._e(f'br label %{end}')
        self._label(end)
        self.terminated = False
        res = self._r()
        self._e(f'{res} = load i1, ptr {tmp}')
        return (res, wt.BOOL)

    def _gen_call(self, e):
        fn = self.funcs.get(e.name)
        if fn is None:
            raise Exception(f'未定义函数 {e.name}')
        args = []
        for i, a in enumerate(e.args):
            v, t = self._gen_expr(a)
            pt = fn.params[i].type
            v = self._coerce(v, t, pt)
            args.append(f'{self._ty(pt)} {v}')
        call_args = ', '.join(args)
        if fn.ret_type == wt.VOID:
            self._e(f'call void @{e.name}({call_args})')
            return ('', wt.VOID)
        r = self._r()
        self._e(f'{r} = call {self._ty(fn.ret_type)} @{e.name}({call_args})')
        return (r, fn.ret_type)
