KEYWORDS = {
    'fn', 'struct', 'var', 'if', 'else', 'while', 'for', 'return',
    'break', 'continue', 'print',
    'int', 'float', 'string', 'bool', 'void', 'true', 'false',
}


class Token:
    def __init__(self, kind, value, line, col):
        self.kind, self.value = kind, value
        self.line, self.col = line, col

    def __repr__(self):
        return f'Token({self.kind},{self.value!r},L{self.line})'


class Lexer:
    def __init__(self, src):
        self.src, self.i = src, 0
        self.line, self.col = 1, 1
        self.tokens = []

    def _peek(self, n=0):
        j = self.i + n
        return self.src[j] if j < len(self.src) else ''

    def _adv(self):
        ch = self.src[self.i]
        self.i += 1
        if ch == '\n':
            self.line += 1
            self.col = 1
        else:
            self.col += 1
        return ch

    def tokenize(self):
        while self.i < len(self.src):
            ch = self._peek()
            if ch.isspace():
                self._adv()
                continue
            if ch == '/' and self._peek(1) == '/':
                while self.i < len(self.src) and self._peek() != '\n':
                    self._adv()
                continue
            if ch.isalpha() or ch == '_':
                start = self.i
                while self._peek().isalnum() or self._peek() == '_':
                    self._adv()
                w = self.src[start:self.i]
                kind = 'KEYWORD' if w in KEYWORDS else 'IDENT'
                self.tokens.append(Token(kind, w, self.line, self.col))
                continue
            if ch.isdigit():
                start = self.i
                while self._peek().isdigit():
                    self._adv()
                is_f = False
                if self._peek() == '.' and self._peek(1).isdigit():
                    is_f = True
                    self._adv()
                    while self._peek().isdigit():
                        self._adv()
                self.tokens.append(Token(
                    'FLOAT' if is_f else 'NUMBER',
                    self.src[start:self.i], self.line, self.col))
                continue
            if ch == '"':
                self._adv()
                start = self.i
                while self.i < len(self.src) and self._peek() != '"':
                    if self._peek() == '\\':
                        self._adv()
                    self._adv()
                if self.i >= len(self.src):
                    raise SyntaxError(f'字符串未闭合，行 {self.line}')
                s = self.src[start:self.i]
                self._adv()
                self.tokens.append(Token('STRING', s, self.line, self.col))
                continue
            two = ch + self._peek(1)
            if two in ('->', '==', '!=', '<=', '>=', '&&', '||'):
                self.tokens.append(Token('SYMBOL', two, self.line, self.col))
                self._adv()
                self._adv()
                continue
            if ch in '+-*/%=<>(){}[];,:!.&':
                self.tokens.append(Token('SYMBOL', ch, self.line, self.col))
                self._adv()
                continue
            raise SyntaxError(f'未知字符 {ch!r}，行 {self.line} 列 {self.col}')
        self.tokens.append(Token('EOF', '', self.line, self.col))
        return self.tokens
