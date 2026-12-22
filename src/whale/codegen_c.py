# whale/codegen_c.py
# Whale -> C 代码生成器。
# 把通过类型检查的 AST 翻译成可移植的 C99 代码，再交给 C 编译器
# （TCC / gcc / clang）编译成原生可执行文件。
#
# 设计原则：
#   - 变量统一重命名，避免遮蔽与 C 关键字冲突；
#   - 所有用户函数先产生原型（前向声明），允许互相调用；
#   - 控制流直接映射到 C 的 if/while/for/break/continue；
#   - 整数用 int64_t、浮点用 double、布尔用 bool、字符串用 char*；
#   - print 与字符串拼接走一小段 C runtime。
from . import ast_nodes as ast
from . import types as wt


RUNTIME = r'''
/* ===== Whale C runtime（由编译器自动生成，勿手改） ===== */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <stdbool.h>

#ifdef _WIN32
#include <windows.h>
/* Windows 控制台默认 GBK，打印 UTF-8 中文前先切到 UTF-8 */
static void whale_init(void) {
    SetConsoleOutputCP(65001);
    SetConsoleCP(65001);
}
#else
static void whale_init(void) {}
#endif

static char* whale_str_concat(const char* a, const char* b) {
    size_t la = strlen(a), lb = strlen(b);
    char* buf = (char*)malloc(la + lb + 1);
    if (!buf) { fprintf(stderr, "out of memory\n"); exit(1); }
    memcpy(buf, a, la);
    memcpy(buf + la, b, lb + 1);
    return buf;
}

static void whale_print_int(int64_t x) { printf("%lld\n", x); }
static void whale_print_float(double x) { printf("%g\n", x); }
static void whale_print_bool(bool x) { printf("%d\n", x ? 1 : 0); }
static void whale_print_str(const char* x) {
    if (x) printf("%s\n", x); else printf("\n");
}
/* ===== runtime 结束 ===== */
'''

# 用户的 main 会被重命名为这个，由真正的 C main 包一层
USER_MAIN = 'whale_user_main'


class CCodeGen:
    def __init__(self):
        self.out = []
        self.indent_level = 0
        self.funcs = {}
        self.structs = {}          # name -> [(field, type)]
        self.scopes = []
        self.var_counter = 0

    # ---------- 基础工具 ----------
    def line(self, text=''):
        self.out.append('    ' * self.indent_level + text)

    def push(self):
        self.scopes.append({})

    def pop(self):
        self.scopes.pop()

    def declare(self, name, cname, typ):
        self.scopes[-1][name] = (cname, typ)

    def lookup(self, name):
        for s in reversed(self.scopes):
            if name in s:
                return s[name]
        raise Exception(f'未声明变量 {name}')

    def fresh(self, name):
        cname = 'w_' + name + '_' + str(self.var_counter)
        self.var_counter += 1
        # 去掉非 C 标识符字符（防御）
        return ''.join(c if (c.isalnum() or c == '_') else '_' for c in cname)

    # ---------- 类型映射 ----------
    def ctype(self, t):
        if t == wt.INT:
            return 'int64_t'
        if t == wt.FLOAT:
            return 'double'
        if t == wt.BOOL:
            return 'bool'
        if t == wt.STRING:
            return 'char*'
        if t == wt.VOID:
            return 'void'
        if isinstance(t, wt.ArrayType):
            return self.ctype(t.elem)
        if isinstance(t, wt.PointerType):
            return self.ctype(t.pointee) + '*'
        if isinstance(t, wt.StructType):
            return t.name
        raise ValueError(f'未知类型 {t}')

    def default_init(self, t):
        """未初始化变量的默认值表达式。"""
        if t == wt.INT:
            return '0'
        if t == wt.FLOAT:
            return '0.0'
        if t == wt.BOOL:
            return 'false'
        if t == wt.STRING:
            return '(char*)""'
        if isinstance(t, wt.PointerType):
            return 'NULL'
        if isinstance(t, wt.StructType):
            return '{0}'
        if isinstance(t, wt.ArrayType):
            return None  # 数组用 = {0}
        return '0'

    # ---------- 入口 ----------
    def generate(self, program):
        # 收集结构体
        for st in program.structs:
            self.structs[st.name] = [(f.name, f.type) for f in st.fields]
        for fn in program.functions:
            self.funcs[fn.name] = fn

        parts = [RUNTIME, '']

        # 结构体定义
        for st in program.structs:
            fields = self.structs[st.name]
            if fields:
                body = '; '.join(self.ctype(t) + ' ' + n for n, t in fields) + ';'
            else:
                body = 'char __empty;'  # 空结构在部分编译器不被支持
            parts.append(f'typedef struct {{ {body} }} {st.name};')
        if program.structs:
            parts.append('')

        # 函数原型（前向声明，允许乱序互相调用）
        for fn in program.functions:
            params = ', '.join(self.ctype(p.type) + ' ' + p.name
                               for p in fn.params) or 'void'
            parts.append(f'{self.ctype(fn.ret_type)} {self.fname(fn.name)}({params});')
        parts.append('')

        # 函数定义
        for fn in program.functions:
            parts.append(self.gen_fn(fn))
            parts.append('')

        # 真正的 C main：先做平台初始化（Windows 控制台 UTF-8），再调用户 main
        has_main = any(fn.name == 'main' for fn in program.functions)
        if has_main:
            parts.append('int main(int argc, char** argv) {')
            parts.append('    (void)argc; (void)argv;')
            parts.append('    whale_init();')
            parts.append(f'    return (int){USER_MAIN}();')
            parts.append('}')
            parts.append('')

        return '\n'.join(parts)

    def fname(self, name):
        return USER_MAIN if name == 'main' else name

    # ---------- 函数 ----------
    def gen_fn(self, fn):
        self.out = []
        self.indent_level = 0
        self.scopes = []
        self.push()

        # 参数：唯一化命名
        cparams = []
        for p in fn.params:
            cname = self.fresh(p.name)
            self.declare(p.name, cname, p.type)
            cparams.append(self.ctype(p.type) + ' ' + cname)
        sig = f'{self.ctype(fn.ret_type)} {self.fname(fn.name)}(' + \
              (', '.join(cparams) if cparams else 'void') + ') {'
        self.line(sig)
        self.indent_level += 1

        self.gen_block_stmts(fn.body, new_scope=False)

        # 兜底 return（正常路径下用户的 return 会提前结束函数）
        if fn.ret_type == wt.VOID:
            self.line('return;')
        elif isinstance(fn.ret_type, wt.StructType):
            self.line(f'return ({fn.ret_type.name}){{0}};')
        else:
            self.line(f'return ({self.ctype(fn.ret_type)})0;')

        self.indent_level -= 1
        self.line('}')
        self.pop()
        return '\n'.join(self.out)

    # ---------- 语句 ----------
    def gen_block_stmts(self, blk, new_scope=True):
        if new_scope:
            self.push()
            self.line('{')
            self.indent_level += 1
        for s in blk.stmts:
            self.gen_stmt(s)
        if new_scope:
            self.indent_level -= 1
            self.line('}')
            self.pop()

    def gen_stmt(self, s):
        if isinstance(s, ast.VarDecl):
            return self.gen_var(s)
        if isinstance(s, ast.Assign):
            lv, _ = self.gen_lvalue(s.target)
            if isinstance(s.expr, ast.StructLiteral):
                rv = self.gen_expr(s.expr)
            elif isinstance(s.expr, ast.ArrayLiteral):
                # 数组不能整体赋值，逐元素
                return self.gen_array_assign(s.target, s.expr)
            else:
                rv, rt = self.gen_expr(s.expr)
                rv = self.coerce(rv, rt, self.lvalue_type(s.target))
            self.line(f'{lv} = {rv};')
            return
        if isinstance(s, ast.ExprStmt):
            self.line(self.gen_expr(s.expr)[0] + ';')
            return
        if isinstance(s, ast.Print):
            rv, rt = self.gen_expr(s.expr)
            fn = {wt.INT: 'whale_print_int', wt.FLOAT: 'whale_print_float',
                  wt.BOOL: 'whale_print_bool', wt.STRING: 'whale_print_str'}.get(rt)
            if fn is None:
                raise Exception(f'不能打印类型 {rt}')
            self.line(f'{fn}({rv});')
            return
        if isinstance(s, ast.Return):
            if s.expr is None:
                self.line('return;')
            else:
                rv, rt = self.gen_expr(s.expr)
                self.line(f'return {rv};')
            return
        if isinstance(s, ast.Break):
            self.line('break;')
            return
        if isinstance(s, ast.Continue):
            self.line('continue;')
            return
        if isinstance(s, ast.If):
            return self.gen_if(s)
        if isinstance(s, ast.While):
            return self.gen_while(s)
        if isinstance(s, ast.For):
            return self.gen_for(s)
        if isinstance(s, ast.Block):
            return self.gen_block_stmts(s)
        raise Exception(f'未知语句 {type(s).__name__}')

    def gen_var(self, s):
        cname = self.fresh(s.name)
        self.declare(s.name, cname, s.type)

        # 数组
        if isinstance(s.type, wt.ArrayType):
            size = s.type.size
            if isinstance(s.expr, ast.ArrayLiteral):
                elems = [self.gen_expr(e)[0] for e in s.expr.elements]
                # 补齐到 size
                while len(elems) < size:
                    elems.append(self.default_init(s.type.elem))
                self.line(f'{self.ctype(s.type.elem)} {cname}[{size}] = '
                          f'{{ {", ".join(elems[:size])} }};')
            else:
                self.line(f'{self.ctype(s.type.elem)} {cname}[{size}] = {{0}};')
            return

        # 结构体（C 结构体是值类型，支持整体拷贝，expr 可以是
        # 结构体字面量、变量标识符或返回结构体的调用）
        if isinstance(s.type, wt.StructType):
            if s.expr is not None:
                rv = self.gen_expr(s.expr)[0]
                self.line(f'{self.ctype(s.type)} {cname} = {rv};')
            else:
                self.line(f'{self.ctype(s.type)} {cname} = ({s.type}){{0}};')
            return

        # 标量
        if s.expr is None:
            self.line(f'{self.ctype(s.type)} {cname} = {self.default_init(s.type)};')
        else:
            rv, rt = self.gen_expr(s.expr)
            rv = self.coerce(rv, rt, s.type)
            self.line(f'{self.ctype(s.type)} {cname} = {rv};')

    def gen_array_assign(self, target, lit):
        # 目标必须是数组变量，逐元素赋值
        for i, e in enumerate(lit.elements):
            lv, _ = self.gen_lvalue(ast.Index(target, ast.Literal(str(i), 'int', 0)))
            rv, rt = self.gen_expr(e)
            self.line(f'{lv} = {rv};')

    def lvalue_type(self, target):
        if isinstance(target, ast.Ident):
            return self.lookup(target.name)[1]
        if isinstance(target, ast.Index):
            at = self.lvalue_type(target.array)
            return at.elem if isinstance(at, wt.ArrayType) else at
        if isinstance(target, ast.FieldAccess):
            ot = self.lvalue_type(target.obj)
            for n, t in self.structs.get(ot.name, []):
                if n == target.field:
                    return t
            raise Exception(f'结构体 {ot.name} 无字段 {target.field}')
        if isinstance(target, ast.Unary) and target.op == '*':
            t = self.expr_type(target.expr)
            return t.pointee if isinstance(t, wt.PointerType) else t
        raise Exception('不是合法左值')

    def gen_if(self, s):
        cv, _ = self.gen_expr(s.cond)
        self.line(f'if ({cv}) {{')
        self.indent_level += 1
        self.gen_block_stmts(s.then, new_scope=False)
        self.indent_level -= 1
        if s.els:
            self.line('} else {')
            self.indent_level += 1
            self.gen_block_stmts(s.els, new_scope=False)
            self.indent_level -= 1
        self.line('}')

    def gen_while(self, s):
        cv, _ = self.gen_expr(s.cond)
        self.line(f'while ({cv}) {{')
        self.indent_level += 1
        self.push()
        self.gen_block_stmts(s.body, new_scope=False)
        self.pop()
        self.indent_level -= 1
        self.line('}')

    def gen_for(self, s):
        self.push()
        # init
        if isinstance(s.init, ast.VarDecl):
            cname = self.fresh(s.init.name)
            self.declare(s.init.name, cname, s.init.type)
            if s.init.expr is not None:
                rv, rt = self.gen_expr(s.init.expr)
                rv = self.coerce(rv, rt, s.init.type)
                init_c = f'{self.ctype(s.init.type)} {cname} = {rv}'
            else:
                init_c = f'{self.ctype(s.init.type)} {cname} = {self.default_init(s.init.type)}'
        elif s.init is not None:
            lv, _ = self.gen_lvalue(s.init.target)
            if isinstance(s.init, ast.Assign):
                rv, rt = self.gen_expr(s.init.expr)
                init_c = f'{lv} = {rv}'
            else:
                init_c = self.gen_expr(s.init)[0]
        else:
            init_c = ''

        cond_c = self.gen_expr(s.cond)[0] if s.cond is not None else ''
        if s.update is not None:
            if isinstance(s.update, ast.Assign):
                lv, _ = self.gen_lvalue(s.update.target)
                rv, rt = self.gen_expr(s.update.expr)
                upd_c = f'{lv} = {rv}'
            else:
                upd_c = self.gen_expr(s.update)[0]
        else:
            upd_c = ''

        self.line(f'for ({init_c}; {cond_c}; {upd_c}) {{')
        self.indent_level += 1
        self.gen_block_stmts(s.body, new_scope=False)
        self.indent_level -= 1
        self.line('}')
        self.pop()

    # ---------- 左值 ----------
    def gen_lvalue(self, e):
        if isinstance(e, ast.Ident):
            cname, t = self.lookup(e.name)
            return cname, t
        if isinstance(e, ast.Index):
            arr, at = self.gen_lvalue(e.array)
            idx, _ = self.gen_expr(e.index)
            if not isinstance(at, wt.ArrayType):
                raise Exception('索引目标不是数组')
            return f'{arr}[{idx}]', at.elem
        if isinstance(e, ast.FieldAccess):
            obj, ot = self.gen_lvalue(e.obj)
            if not isinstance(ot, wt.StructType):
                raise Exception('字段访问目标不是结构体')
            return f'{obj}.{e.field}', self.lvalue_type(e)
        if isinstance(e, ast.Unary) and e.op == '*':
            v, t = self.gen_expr(e.expr)
            if not isinstance(t, wt.PointerType):
                raise Exception(f'* 需要指针，得到 {t}')
            return f'(*{v})', t.pointee
        raise Exception(f'不是合法左值：{type(e).__name__}')

    # ---------- 表达式 ----------
    def expr_type(self, e):
        """只推导类型，不生成代码（用于 * 解引用等）。"""
        if isinstance(e, ast.Ident):
            return self.lookup(e.name)[1]
        if isinstance(e, ast.Unary) and e.op == '*':
            t = self.expr_type(e.expr)
            return t.pointee
        if isinstance(e, ast.Index):
            at = self.expr_type(e.array)
            return at.elem
        if isinstance(e, ast.FieldAccess):
            return self.lvalue_type(e)
        return wt.INT

    def coerce(self, expr, src, dst):
        if src == dst:
            return expr
        if src == wt.INT and dst == wt.FLOAT:
            return f'((double)({expr}))'
        if src == wt.INT and dst == wt.BOOL:
            return f'((bool)({expr}))'
        if src == wt.FLOAT and dst == wt.INT:
            return f'((int64_t)({expr}))'
        return expr

    def gen_expr(self, e):
        if isinstance(e, ast.Literal):
            return self.gen_literal(e)
        if isinstance(e, ast.Ident):
            cname, t = self.lookup(e.name)
            return cname, t
        if isinstance(e, ast.Index):
            lv, t = self.gen_lvalue(e)
            return lv, t
        if isinstance(e, ast.FieldAccess):
            # 既支持 a.b（变量），也支持 fn().b（调用返回的结构体右值）
            obj_c, ot = self.gen_expr(e.obj)
            if not isinstance(ot, wt.StructType):
                raise Exception('字段访问目标不是结构体')
            for n, t in self.structs[ot.name]:
                if n == e.field:
                    return f'{obj_c}.{e.field}', t
            raise Exception(f'结构体 {ot.name} 无字段 {e.field}')
        if isinstance(e, ast.Unary):
            return self.gen_unary(e)
        if isinstance(e, ast.Binary):
            return self.gen_binary(e)
        if isinstance(e, ast.Call):
            return self.gen_call(e)
        if isinstance(e, ast.StructLiteral):
            elems = [self.gen_expr(x)[0] for x in e.elements]
            return f'(({e.type_name}){{ {", ".join(elems)} }})', self.struct_lit_type(e)
        if isinstance(e, ast.ArrayLiteral):
            # 数组字面量只在声明处支持；出现在表达式里给复合字面量
            if not e.elements:
                raise Exception('空数组字面量暂不支持')
            t0 = self.expr_type(e.elements[0]) if not isinstance(e.elements[0], ast.Literal) else None
            return self._array_compound(e)
        raise Exception(f'未知表达式 {type(e).__name__}')

    def struct_lit_type(self, e):
        for name in self.structs:
            if name == e.type_name:
                return wt.StructType(name)
        raise Exception(f'未知结构体 {e.type_name}')

    def _array_compound(self, e):
        # 极少使用：表达式上下文中的数组字面量
        first = e.elements[0]
        et = self.gen_expr(first)[1]
        elems = [self.gen_expr(x)[0] for x in e.elements]
        return f'(({self.ctype(et)}[{len(elems)}]){{ {", ".join(elems)} }})', \
               wt.ArrayType(et, len(elems))

    def gen_literal(self, e):
        if e.kind == 'int':
            return e.value, wt.INT
        if e.kind == 'float':
            return e.value, wt.FLOAT
        if e.kind == 'bool':
            return ('true' if e.value == 'true' else 'false'), wt.BOOL
        if e.kind == 'string':
            return self.c_string(e.value), wt.STRING
        raise Exception(f'未知字面量 {e.kind}')

    def c_string(self, s):
        out = '"'
        for ch in s:
            if ch == '"':
                out += '\\"'
            elif ch == '\n':
                out += '\\n'
            elif ch == '\t':
                out += '\\t'
            elif ch == '\r':
                out += '\\r'
            elif ord(ch) < 32:
                out += '\\x%02x' % ord(ch)
            else:
                out += ch
        out += '"'
        return '(char*)' + out

    def gen_unary(self, e):
        if e.op == '&':
            lv, t = self.gen_lvalue(e.expr)
            return f'(&{lv})', wt.PointerType(t)
        if e.op == '*':
            v, t = self.gen_expr(e.expr)
            if not isinstance(t, wt.PointerType):
                raise Exception(f'* 需要指针，得到 {t}')
            return f'(*{v})', t.pointee
        if e.op == '-':
            v, t = self.gen_expr(e.expr)
            return f'(-{v})', t
        if e.op == '!':
            v, t = self.gen_expr(e.expr)
            return f'(!{v})', wt.BOOL
        raise Exception(f'未知一元运算符 {e.op}')

    def gen_binary(self, e):
        op = e.op
        # 短路逻辑（C 天然短路，直接生成）
        if op in ('&&', '||'):
            l, _ = self.gen_expr(e.left)
            r, _ = self.gen_expr(e.right)
            return f'({l} {op} {r})', wt.BOOL

        lv, lt = self.gen_expr(e.left)
        rv, rt = self.gen_expr(e.right)

        # 字符串拼接
        if op == '+' and lt == wt.STRING and rt == wt.STRING:
            return f'whale_str_concat({lv}, {rv})', wt.STRING

        # 比较运算（C 对数值、指针、bool 均可直接比较）
        if op in ('==', '!=', '<', '>', '<=', '>='):
            if lt in (wt.INT, wt.FLOAT) and rt in (wt.INT, wt.FLOAT) \
                    and (wt.FLOAT in (lt, rt)):
                # 混合 int/float 比较，提升到 double
                if lt == wt.INT:
                    lv = f'((double){lv})'
                if rt == wt.INT:
                    rv = f'((double){rv})'
            return f'({lv} {op} {rv})', wt.BOOL

        # 数值算术（+ - * / %），int/float 混合时提升到 double
        if lt in (wt.INT, wt.FLOAT) and rt in (wt.INT, wt.FLOAT):
            res = wt.FLOAT if (wt.FLOAT in (lt, rt)) else wt.INT
            if lt == wt.INT and rt == wt.FLOAT:
                lv = f'((double){lv})'
            elif lt == wt.FLOAT and rt == wt.INT:
                rv = f'((double){rv})'
            if op == '%':
                # checker 已保证 % 两侧均为 int
                return f'({lv} % {rv})', wt.INT
            if op not in ('+', '-', '*', '/'):
                raise Exception(f'未知二元运算符 {op}')
            return f'({lv} {op} {rv})', res

        raise Exception(f'未知二元运算符 {op}（类型 {lt} / {rt}）')

    def gen_call(self, e):
        fn = self.funcs.get(e.name)
        if fn is None:
            raise Exception(f'未定义函数 {e.name}')
        args = []
        for a, p in zip(e.args, fn.params):
            v, t = self.gen_expr(a)
            v = self.coerce(v, t, p.type)
            args.append(v)
        return f'{self.fname(e.name)}({", ".join(args)})', fn.ret_type
