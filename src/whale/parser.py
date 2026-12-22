from . import ast_nodes as ast
from . import types as wt

PRIMS = {
    'int': wt.INT, 'float': wt.FLOAT, 'string': wt.STRING,
    'bool': wt.BOOL, 'void': wt.VOID,
}


class Parser:
    def __init__(self, tokens):
        self.tokens, self.i = tokens, 0

    def _peek(self, n=0):
        j = self.i + n
        return self.tokens[j] if j < len(self.tokens) else self.tokens[-1]

    def _at(self, kind, value=None):
        t = self._peek()
        return t.kind == kind and (value is None or t.value == value)

    def _match(self, kind, value=None):
        if self._at(kind, value):
            t = self._peek()
            self.i += 1
            return t
        return None

    def _expect(self, kind, value=None):
        t = self._match(kind, value)
        if not t:
            cur = self._peek()
            raise SyntaxError(f'期望 {value or kind}，遇到 {cur.value!r}，行 {cur.line}')
        return t

    def parse(self):
        structs, funcs = [], []
        while not self._at('EOF'):
            if self._at('KEYWORD', 'struct'):
                structs.append(self._struct())
            else:
                funcs.append(self._fn())
        return ast.Program(structs, funcs)

    def _struct(self):
        t = self._expect('KEYWORD', 'struct')
        name = self._expect('IDENT').value
        self._expect('SYMBOL', '{')
        fields = []
        while not self._at('SYMBOL', '}'):
            fn = self._expect('IDENT')
            self._expect('SYMBOL', ':')
            ft = self._type()
            self._expect('SYMBOL', ';')
            fields.append(ast.Field(fn.value, ft, fn.line))
        self._expect('SYMBOL', '}')
        return ast.StructDecl(name, fields, t.line)

    def _fn(self):
        self._expect('KEYWORD', 'fn')
        name = self._expect('IDENT').value
        self._expect('SYMBOL', '(')
        params = []
        if not self._at('SYMBOL', ')'):
            while True:
                pn = self._expect('IDENT').value
                self._expect('SYMBOL', ':')
                pt = self._type()
                params.append(ast.Param(pn, pt))
                if not self._match('SYMBOL', ','):
                    break
        self._expect('SYMBOL', ')')
        ret = wt.VOID
        if self._match('SYMBOL', '->'):
            ret = self._type()
        return ast.Function(name, params, ret, self._block())

    def _type(self):
        t = self._peek()
        if t.kind == 'KEYWORD' and t.value in PRIMS:
            base = PRIMS[t.value]
            self.i += 1
        elif t.kind == 'IDENT':
            base = wt.StructType(t.value)
            self.i += 1
        else:
            raise SyntaxError(f'未知类型 {t.value!r}，行 {t.line}')
        while True:
            if self._match('SYMBOL', '['):
                sz = int(self._expect('NUMBER').value)
                self._expect('SYMBOL', ']')
                base = wt.ArrayType(base, sz)
            elif self._match('SYMBOL', '*'):
                base = wt.PointerType(base)
            else:
                break
        return base

    def _block(self):
        self._expect('SYMBOL', '{')
        stmts = []
        while not self._at('SYMBOL', '}'):
            stmts.append(self._stmt())
        self._expect('SYMBOL', '}')
        return ast.Block(stmts)

    def _stmt(self):
        if self._at('KEYWORD', 'var'):
            return self._var()
        if self._at('KEYWORD', 'if'):
            return self._if()
        if self._at('KEYWORD', 'while'):
            return self._while()
        if self._at('KEYWORD', 'for'):
            return self._for()
        if self._at('KEYWORD', 'return'):
            return self._ret()
        if self._at('KEYWORD', 'break'):
            t = self._expect('KEYWORD', 'break')
            self._expect('SYMBOL', ';')
            return ast.Break(t.line)
        if self._at('KEYWORD', 'continue'):
            t = self._expect('KEYWORD', 'continue')
            self._expect('SYMBOL', ';')
            return ast.Continue(t.line)
        if self._at('KEYWORD', 'print'):
            return self._print()
        if self._at('SYMBOL', '{'):
            return self._block()
        expr = self._expr()
        if self._match('SYMBOL', '='):
            if not isinstance(expr, (ast.Ident, ast.Index, ast.FieldAccess, ast.Unary)):
                raise SyntaxError(f'赋值左侧不是左值，行 {expr.line}')
            rhs = self._expr()
            self._expect('SYMBOL', ';')
            return ast.Assign(expr, rhs, expr.line)
        self._expect('SYMBOL', ';')
        return ast.ExprStmt(expr)

    def _var(self):
        self._expect('KEYWORD', 'var')
        n = self._expect('IDENT')
        self._expect('SYMBOL', ':')
        t = self._type()
        e = None
        if self._match('SYMBOL', '='):
            e = self._expr()
        self._expect('SYMBOL', ';')
        return ast.VarDecl(n.value, t, e, n.line)

    def _if(self):
        t = self._expect('KEYWORD', 'if')
        self._expect('SYMBOL', '(')
        c = self._expr()
        self._expect('SYMBOL', ')')
        th = self._block()
        el = None
        if self._match('KEYWORD', 'else'):
            el = ast.Block([self._if()]) if self._at('KEYWORD', 'if') else self._block()
        return ast.If(c, th, el, t.line)

    def _while(self):
        t = self._expect('KEYWORD', 'while')
        self._expect('SYMBOL', '(')
        c = self._expr()
        self._expect('SYMBOL', ')')
        return ast.While(c, self._block(), t.line)

    def _assign_expr(self):
        """解析一个可能是赋值的表达式（用于 for 的初始化和更新部分）。"""
        e = self._expr()
        if self._match('SYMBOL', '='):
            if not isinstance(e, (ast.Ident, ast.Index, ast.FieldAccess, ast.Unary)):
                raise SyntaxError(f'赋值左侧不是左值，行 {e.line}')
            rhs = self._expr()
            return ast.Assign(e, rhs, e.line)
        return e

    def _for(self):
        t = self._expect('KEYWORD', 'for')
        self._expect('SYMBOL', '(')
        if self._at('KEYWORD', 'var'):
            init = self._var()
        elif self._at('SYMBOL', ';'):
            init = None
        else:
            init = self._assign_expr()
            self._expect('SYMBOL', ';')
            if not isinstance(init, ast.Assign):
                init = ast.ExprStmt(init)
        cond = None if self._at('SYMBOL', ';') else self._expr()
        self._expect('SYMBOL', ';')
        update = None if self._at('SYMBOL', ')') else self._assign_expr()
        self._expect('SYMBOL', ')')
        return ast.For(init, cond, update, self._block(), t.line)

    def _ret(self):
        t = self._expect('KEYWORD', 'return')
        e = None if self._at('SYMBOL', ';') else self._expr()
        self._expect('SYMBOL', ';')
        return ast.Return(e, t.line)

    def _print(self):
        t = self._expect('KEYWORD', 'print')
        self._expect('SYMBOL', '(')
        e = self._expr()
        self._expect('SYMBOL', ')')
        self._expect('SYMBOL', ';')
        return ast.Print(e, t.line)

    def _expr(self):
        return self._or()

    def _or(self):
        e = self._and()
        while self._at('SYMBOL', '||'):
            self.i += 1
            e = ast.Binary('||', e, self._and(), e.line)
        return e

    def _and(self):
        e = self._eq()
        while self._at('SYMBOL', '&&'):
            self.i += 1
            e = ast.Binary('&&', e, self._eq(), e.line)
        return e

    def _eq(self):
        e = self._cmp()
        while self._at('SYMBOL') and self._peek().value in ('==', '!='):
            op = self._peek().value
            self.i += 1
            e = ast.Binary(op, e, self._cmp(), e.line)
        return e

    def _cmp(self):
        e = self._add()
        while self._at('SYMBOL') and self._peek().value in ('<', '>', '<=', '>='):
            op = self._peek().value
            self.i += 1
            e = ast.Binary(op, e, self._add(), e.line)
        return e

    def _add(self):
        e = self._mul()
        while self._at('SYMBOL') and self._peek().value in ('+', '-'):
            op = self._peek().value
            self.i += 1
            e = ast.Binary(op, e, self._mul(), e.line)
        return e

    def _mul(self):
        e = self._unary()
        while self._at('SYMBOL') and self._peek().value in ('*', '/', '%'):
            op = self._peek().value
            self.i += 1
            e = ast.Binary(op, e, self._unary(), e.line)
        return e

    def _unary(self):
        if self._at('SYMBOL') and self._peek().value in ('-', '!', '&', '*'):
            t = self._peek()
            self.i += 1
            return ast.Unary(t.value, self._unary(), t.line)
        return self._postfix()

    def _postfix(self):
        e = self._primary()
        while True:
            if self._at('SYMBOL', '['):
                t = self._peek()
                self.i += 1
                idx = self._expr()
                self._expect('SYMBOL', ']')
                e = ast.Index(e, idx, t.line)
            elif self._at('SYMBOL', '.'):
                t = self._peek()
                self.i += 1
                fname = self._expect('IDENT').value
                e = ast.FieldAccess(e, fname, t.line)
            elif self._at('SYMBOL', '('):
                if not isinstance(e, ast.Ident):
                    raise SyntaxError(f'只能调用具名函数，行 {e.line}')
                t = self._peek()
                self.i += 1
                args = []
                if not self._at('SYMBOL', ')'):
                    while True:
                        args.append(self._expr())
                        if not self._match('SYMBOL', ','):
                            break
                self._expect('SYMBOL', ')')
                e = ast.Call(e.name, args, t.line)
            else:
                break
        return e

    def _primary(self):
        t = self._peek()
        if self._match('NUMBER'):
            return ast.Literal(t.value, 'int', t.line)
        if self._match('FLOAT'):
            return ast.Literal(t.value, 'float', t.line)
        if self._match('STRING'):
            return ast.Literal(t.value, 'string', t.line)
        if self._at('KEYWORD', 'true') or self._at('KEYWORD', 'false'):
            self.i += 1
            return ast.Literal(t.value, 'bool', t.line)
        if self._at('SYMBOL', '['):
            self.i += 1
            elems = []
            if not self._at('SYMBOL', ']'):
                while True:
                    elems.append(self._expr())
                    if not self._match('SYMBOL', ','):
                        break
            self._expect('SYMBOL', ']')
            return ast.ArrayLiteral(elems, t.line)
        if self._match('IDENT'):
            if self._at('SYMBOL', '{'):
                self.i += 1
                elems = []
                if not self._at('SYMBOL', '}'):
                    while True:
                        elems.append(self._expr())
                        if not self._match('SYMBOL', ','):
                            break
                self._expect('SYMBOL', '}')
                return ast.StructLiteral(t.value, elems, t.line)
            return ast.Ident(t.value, t.line)
        if self._match('SYMBOL', '('):
            e = self._expr()
            self._expect('SYMBOL', ')')
            return e
        raise SyntaxError(f'无法解析表达式，遇到 {t.value!r}，行 {t.line}')
