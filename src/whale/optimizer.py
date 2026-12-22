from . import ast_nodes as ast
from . import types as wt


class ConstFolder:
    def fold_program(self, prog):
        for fn in prog.functions:
            self._block(fn.body)

    def _block(self, block):
        block.stmts = [self._stmt(s) for s in block.stmts]

    def _stmt(self, s):
        if isinstance(s, ast.VarDecl):
            if s.expr:
                s.expr = self._expr(s.expr)
        elif isinstance(s, ast.Assign):
            s.expr = self._expr(s.expr)
        elif isinstance(s, ast.ExprStmt):
            s.expr = self._expr(s.expr)
        elif isinstance(s, ast.Print):
            s.expr = self._expr(s.expr)
        elif isinstance(s, ast.Return):
            if s.expr:
                s.expr = self._expr(s.expr)
        elif isinstance(s, ast.If):
            s.cond = self._expr(s.cond)
            self._block(s.then)
            if s.els:
                self._block(s.els)
        elif isinstance(s, ast.While):
            s.cond = self._expr(s.cond)
            self._block(s.body)
        elif isinstance(s, ast.For):
            if s.init:
                self._stmt(s.init)
            if s.cond:
                s.cond = self._expr(s.cond)
            if s.update:
                s.update = self._expr(s.update)
            self._block(s.body)
        elif isinstance(s, ast.Block):
            self._block(s)
        return s

    def _expr(self, e):
        if isinstance(e, ast.Binary):
            e.left = self._expr(e.left)
            e.right = self._expr(e.right)
            return self._try_bin(e)
        if isinstance(e, ast.Unary):
            e.expr = self._expr(e.expr)
            return self._try_unary(e)
        if isinstance(e, ast.Call):
            e.args = [self._expr(a) for a in e.args]
            return e
        if isinstance(e, ast.Index):
            e.array = self._expr(e.array)
            e.index = self._expr(e.index)
            return e
        if isinstance(e, ast.FieldAccess):
            e.obj = self._expr(e.obj)
            return e
        if isinstance(e, ast.ArrayLiteral):
            e.elements = [self._expr(x) for x in e.elements]
            return e
        if isinstance(e, ast.StructLiteral):
            e.elements = [self._expr(x) for x in e.elements]
            return e
        return e

    def _try_bin(self, e):
        l, r = e.left, e.right
        if not (isinstance(l, ast.Literal) and isinstance(r, ast.Literal)):
            return e
        lk, rk = l.kind, r.kind
        if lk == 'bool' and rk == 'bool':
            lv = l.value == 'true'
            rv = r.value == 'true'
            bmap = {'&&': lv and rv, '||': lv or rv,
                    '==': lv == rv, '!=': lv != rv}
            if e.op in bmap:
                return ast.Literal('true' if bmap[e.op] else 'false', 'bool', e.line)
            return e
        if lk in ('int', 'float') and rk in ('int', 'float'):
            is_f = lk == 'float' or rk == 'float'
            if is_f:
                lv, rv = float(l.value), float(r.value)
            else:
                lv, rv = int(l.value), int(r.value)
            try:
                if e.op == '+':
                    res = lv + rv
                elif e.op == '-':
                    res = lv - rv
                elif e.op == '*':
                    res = lv * rv
                elif e.op == '/':
                    if rv == 0:
                        return e
                    if is_f:
                        res = lv / rv
                    else:
                        q = abs(int(lv)) // abs(int(rv))
                        res = q if (lv >= 0) == (rv >= 0) else -q
                elif e.op == '%':
                    if rv == 0 or is_f:
                        return e
                    a, b = int(lv), int(rv)
                    q = abs(a) // abs(b)
                    q = q if (a >= 0) == (b >= 0) else -q
                    res = a - q * b
                elif e.op == '==':
                    return ast.Literal('true' if lv == rv else 'false', 'bool', e.line)
                elif e.op == '!=':
                    return ast.Literal('true' if lv != rv else 'false', 'bool', e.line)
                elif e.op == '<':
                    return ast.Literal('true' if lv < rv else 'false', 'bool', e.line)
                elif e.op == '>':
                    return ast.Literal('true' if lv > rv else 'false', 'bool', e.line)
                elif e.op == '<=':
                    return ast.Literal('true' if lv <= rv else 'false', 'bool', e.line)
                elif e.op == '>=':
                    return ast.Literal('true' if lv >= rv else 'false', 'bool', e.line)
                else:
                    return e
            except Exception:
                return e
            if is_f:
                return ast.Literal(repr(res), 'float', e.line)
            return ast.Literal(str(int(res)), 'int', e.line)
        if lk == 'string' and rk == 'string' and e.op == '+':
            return ast.Literal(l.value + r.value, 'string', e.line)
        return e

    def _try_unary(self, e):
        if not isinstance(e.expr, ast.Literal):
            return e
        if e.op == '-':
            if e.expr.kind == 'int':
                return ast.Literal(str(-int(e.expr.value)), 'int', e.line)
            if e.expr.kind == 'float':
                return ast.Literal(repr(-float(e.expr.value)), 'float', e.line)
        if e.op == '!':
            if e.expr.kind == 'bool':
                v = e.expr.value == 'true'
                return ast.Literal('true' if not v else 'false', 'bool', e.line)
        return e


class Inliner:
    def __init__(self, prog):
        self.inlinable = {}
        for fn in prog.functions:
            if self._is_simple(fn):
                self.inlinable[fn.name] = fn
        self.counter = 0

    def _is_simple(self, fn):
        body = fn.body.stmts
        if len(body) != 1:
            return False
        s = body[0]
        if not isinstance(s, ast.Return):
            return False
        if s.expr is None:
            return False
        if self._contains_call(s.expr, fn.name):
            return False
        return True

    def _contains_call(self, e, name):
        if e is None:
            return False
        if isinstance(e, ast.Call):
            if e.name == name:
                return True
            return any(self._contains_call(a, name) for a in e.args)
        if isinstance(e, ast.Binary):
            return self._contains_call(e.left, name) or self._contains_call(e.right, name)
        if isinstance(e, ast.Unary):
            return self._contains_call(e.expr, name)
        if isinstance(e, ast.Index):
            return self._contains_call(e.array, name) or self._contains_call(e.index, name)
        if isinstance(e, ast.FieldAccess):
            return self._contains_call(e.obj, name)
        if isinstance(e, ast.ArrayLiteral):
            return any(self._contains_call(x, name) for x in e.elements)
        if isinstance(e, ast.StructLiteral):
            return any(self._contains_call(x, name) for x in e.elements)
        return False

    def run(self, prog):
        for fn in prog.functions:
            self._block(fn.body)

    def _block(self, block):
        new = []
        for s in block.stmts:
            self._stmt(s, new)
        block.stmts = new

    def _stmt(self, s, out):
        if isinstance(s, ast.VarDecl):
            e = self._expr(s.expr, out) if s.expr else None
            out.append(ast.VarDecl(s.name, s.type, e, s.line))
        elif isinstance(s, ast.Assign):
            e = self._expr(s.expr, out)
            out.append(ast.Assign(s.target, e, s.line))
        elif isinstance(s, ast.ExprStmt):
            e = self._expr(s.expr, out)
            out.append(ast.ExprStmt(e, s.line))
        elif isinstance(s, ast.Print):
            e = self._expr(s.expr, out)
            out.append(ast.Print(e, s.line))
        elif isinstance(s, ast.Return):
            e = self._expr(s.expr, out) if s.expr else None
            out.append(ast.Return(e, s.line))
        elif isinstance(s, ast.If):
            c = self._expr(s.cond, out)
            self._block(s.then)
            if s.els:
                self._block(s.els)
            out.append(ast.If(c, s.then, s.els, s.line))
        elif isinstance(s, ast.While):
            self._block(s.body)
            out.append(s)
        elif isinstance(s, ast.For):
            self._block(s.body)
            out.append(s)
        elif isinstance(s, ast.Block):
            self._block(s)
            out.append(s)
        else:
            out.append(s)

    def _expr(self, e, out):
        if e is None:
            return None
        if isinstance(e, ast.Call):
            e.args = [self._expr(a, out) for a in e.args]
            if e.name in self.inlinable:
                return self._expand(e, out)
            return e
        if isinstance(e, ast.Binary):
            e.left = self._expr(e.left, out)
            e.right = self._expr(e.right, out)
            return e
        if isinstance(e, ast.Unary):
            e.expr = self._expr(e.expr, out)
            return e
        if isinstance(e, ast.Index):
            e.array = self._expr(e.array, out)
            e.index = self._expr(e.index, out)
            return e
        if isinstance(e, ast.FieldAccess):
            e.obj = self._expr(e.obj, out)
            return e
        if isinstance(e, ast.ArrayLiteral):
            e.elements = [self._expr(x, out) for x in e.elements]
            return e
        if isinstance(e, ast.StructLiteral):
            e.elements = [self._expr(x, out) for x in e.elements]
            return e
        return e

    def _expand(self, call, out):
        fn = self.inlinable[call.name]
        ret_expr = fn.body.stmts[0].expr
        self.counter += 1
        c = self.counter
        mapping = {}
        for i, (param, arg) in enumerate(zip(fn.params, call.args)):
            tname = f'__inl{c}_{param.name}'
            out.append(ast.VarDecl(tname, param.type, arg, call.line))
            mapping[param.name] = ast.Ident(tname, call.line)
        new_expr = self._subst(ret_expr, mapping)
        return self._expr(new_expr, out)

    def _subst(self, e, mapping):
        if e is None:
            return None
        if isinstance(e, ast.Ident):
            return mapping.get(e.name, e)
        if isinstance(e, ast.Binary):
            return ast.Binary(e.op,
                              self._subst(e.left, mapping),
                              self._subst(e.right, mapping), e.line)
        if isinstance(e, ast.Unary):
            return ast.Unary(e.op, self._subst(e.expr, mapping), e.line)
        if isinstance(e, ast.Call):
            return ast.Call(e.name, [self._subst(a, mapping) for a in e.args], e.line)
        if isinstance(e, ast.Index):
            return ast.Index(self._subst(e.array, mapping),
                             self._subst(e.index, mapping), e.line)
        if isinstance(e, ast.FieldAccess):
            return ast.FieldAccess(self._subst(e.obj, mapping), e.field, e.line)
        if isinstance(e, ast.ArrayLiteral):
            return ast.ArrayLiteral([self._subst(x, mapping) for x in e.elements], e.line)
        if isinstance(e, ast.StructLiteral):
            return ast.StructLiteral(e.type_name,
                                     [self._subst(x, mapping) for x in e.elements], e.line)
        return e
