class Node:
    line = 0


class Program(Node):
    def __init__(self, structs, functions):
        self.structs, self.functions = structs, functions


class StructDecl(Node):
    def __init__(self, name, fields, line=0):
        self.name, self.fields, self.line = name, fields, line


class Field:
    def __init__(self, name, typ, line=0):
        self.name, self.type, self.line = name, typ, line


class Function(Node):
    def __init__(self, name, params, ret_type, body, line=0):
        self.name, self.params = name, params
        self.ret_type, self.body, self.line = ret_type, body, line


class Param(Node):
    def __init__(self, name, typ, line=0):
        self.name, self.type, self.line = name, typ, line


class Block(Node):
    def __init__(self, stmts, line=0):
        self.stmts, self.line = stmts, line


class VarDecl(Node):
    def __init__(self, name, typ, expr, line=0):
        self.name, self.type, self.expr, self.line = name, typ, expr, line


class Assign(Node):
    def __init__(self, target, expr, line=0):
        self.target, self.expr, self.line = target, expr, line


class If(Node):
    def __init__(self, cond, then, els, line=0):
        self.cond, self.then, self.els, self.line = cond, then, els, line


class While(Node):
    def __init__(self, cond, body, line=0):
        self.cond, self.body, self.line = cond, body, line


class For(Node):
    def __init__(self, init, cond, update, body, line=0):
        self.init, self.cond, self.update = init, cond, update
        self.body, self.line = body, line


class Return(Node):
    def __init__(self, expr, line=0):
        self.expr, self.line = expr, line


class Break(Node):
    def __init__(self, line=0):
        self.line = line


class Continue(Node):
    def __init__(self, line=0):
        self.line = line


class Print(Node):
    def __init__(self, expr, line=0):
        self.expr, self.line = expr, line


class ExprStmt(Node):
    def __init__(self, expr, line=0):
        self.expr, self.line = expr, line


class Expr(Node):
    pass


class Literal(Expr):
    def __init__(self, value, kind, line=0):
        self.value, self.kind, self.line = value, kind, line


class Ident(Expr):
    def __init__(self, name, line=0):
        self.name, self.line = name, line


class Binary(Expr):
    def __init__(self, op, left, right, line=0):
        self.op, self.left, self.right, self.line = op, left, right, line


class Unary(Expr):
    def __init__(self, op, expr, line=0):
        self.op, self.expr, self.line = op, expr, line


class Call(Expr):
    def __init__(self, name, args, line=0):
        self.name, self.args, self.line = name, args, line


class ArrayLiteral(Expr):
    def __init__(self, elements, line=0):
        self.elements, self.line = elements, line


class Index(Expr):
    def __init__(self, array, index, line=0):
        self.array, self.index, self.line = array, index, line


class FieldAccess(Expr):
    def __init__(self, obj, field, line=0):
        self.obj, self.field, self.line = obj, field, line


class StructLiteral(Expr):
    def __init__(self, type_name, elements, line=0):
        self.type_name, self.elements, self.line = type_name, elements, line
