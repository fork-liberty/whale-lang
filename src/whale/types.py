class WhaleType:
    def __init__(self, name):
        self.name = name

    def __eq__(self, o):
        return isinstance(o, WhaleType) and self.name == o.name

    def __hash__(self):
        return hash(self.name)

    def __repr__(self):
        return self.name


INT = WhaleType('int')
FLOAT = WhaleType('float')
BOOL = WhaleType('bool')
STRING = WhaleType('string')
VOID = WhaleType('void')


class ArrayType(WhaleType):
    def __init__(self, elem, size):
        super().__init__(f'{elem.name}[{size}]')
        self.elem, self.size = elem, size

    def __eq__(self, o):
        return isinstance(o, ArrayType) and self.elem == o.elem and self.size == o.size

    def __hash__(self):
        return hash(('arr', self.elem, self.size))


class PointerType(WhaleType):
    def __init__(self, pointee):
        super().__init__(f'{pointee.name}*')
        self.pointee = pointee

    def __eq__(self, o):
        return isinstance(o, PointerType) and self.pointee == o.pointee

    def __hash__(self):
        return hash(('ptr', self.pointee))


class StructType(WhaleType):
    def __init__(self, name, fields=None):
        super().__init__(name)
        self.fields = fields if fields is not None else []

    def __eq__(self, o):
        return isinstance(o, StructType) and self.name == o.name

    def __hash__(self):
        return hash(('struct', self.name))
