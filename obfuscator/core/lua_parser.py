# obfuscator/core/lua_parser.py
"""
Parser récursif descendant pour Lua 5.4.
Construit un AST complet depuis les tokens.
"""

from .ast_parser import *


class LuaParser:
    """
    Parser complet Lua 5.4.
    Grammaire basée sur le manuel de référence officiel.
    """
    
    UNARY_OPS  = {TokenType.MINUS, TokenType.NOT, TokenType.HASH, TokenType.TILDE}
    BINARY_OPS = {
        TokenType.OR, TokenType.AND,
        TokenType.LT, TokenType.GT, TokenType.LEQ, TokenType.GEQ,
        TokenType.NEQ, TokenType.EQ,
        TokenType.PIPE, TokenType.TILDE, TokenType.AMPERSAND,
        TokenType.LSHIFT, TokenType.RSHIFT,
        TokenType.CONCAT,
        TokenType.PLUS, TokenType.MINUS,
        TokenType.STAR, TokenType.SLASH, TokenType.DSLASH, TokenType.PERCENT,
        TokenType.CARET,
    }
    
    # (left_priority, right_priority)
    PRIORITY = {
        TokenType.OR:        (1, 1),
        TokenType.AND:       (2, 2),
        TokenType.LT:        (3, 3),
        TokenType.GT:        (3, 3),
        TokenType.LEQ:       (3, 3),
        TokenType.GEQ:       (3, 3),
        TokenType.NEQ:       (3, 3),
        TokenType.EQ:        (3, 3),
        TokenType.PIPE:      (4, 4),
        TokenType.TILDE:     (5, 5),
        TokenType.AMPERSAND: (6, 6),
        TokenType.LSHIFT:    (7, 7),
        TokenType.RSHIFT:    (7, 7),
        TokenType.CONCAT:    (8, 7),   # right-associative
        TokenType.PLUS:      (9, 9),
        TokenType.MINUS:     (9, 9),
        TokenType.STAR:      (10, 10),
        TokenType.SLASH:     (10, 10),
        TokenType.DSLASH:    (10, 10),
        TokenType.PERCENT:   (10, 10),
        TokenType.CARET:     (12, 11), # right-associative
    }
    UNARY_PRIORITY = 11
    
    def __init__(self, tokens: List[Token]):
        self.tokens = tokens
        self.pos    = 0
    
    def current(self) -> Token:
        return self.tokens[self.pos]
    
    def peek_type(self, offset=0) -> TokenType:
        idx = self.pos + offset
        if idx < len(self.tokens):
            return self.tokens[idx].type
        return TokenType.EOF
    
    def advance(self) -> Token:
        tok = self.tokens[self.pos]
        if self.pos < len(self.tokens) - 1:
            self.pos += 1
        return tok
    
    def expect(self, ttype: TokenType) -> Token:
        tok = self.current()
        if tok.type != ttype:
            raise SyntaxError(
                f"[Parser] Expected {ttype.value}, got {tok.type.value} "
                f"'{tok.value}' at line {tok.line}"
            )
        return self.advance()
    
    def check(self, *types: TokenType) -> bool:
        return self.current().type in types
    
    def match(self, *types: TokenType) -> Optional[Token]:
        if self.current().type in types:
            return self.advance()
        return None
    
    # --------------------------------------------------------
    #  ENTRY POINT
    # --------------------------------------------------------
    
    def parse(self) -> LuaNode:
        block = self.parse_block()
        self.expect(TokenType.EOF)
        return block
    
    # --------------------------------------------------------
    #  BLOCK & STATEMENTS
    # --------------------------------------------------------
    
    def parse_block(self) -> LuaNode:
        block = LuaNode(NodeType.BLOCK, line=self.current().line)
        
        block_end = {
            TokenType.ELSE, TokenType.ELSEIF, TokenType.END,
            TokenType.UNTIL, TokenType.EOF
        }
        
        while not self.check(*block_end):
            stmt = self.parse_statement()
            if stmt:
                block.add_child(stmt)
            if stmt and stmt.node_type == NodeType.RETURN:
                self.match(TokenType.SEMICOLON)
                break
        
        return block
    
    def parse_statement(self) -> Optional[LuaNode]:
        tok = self.current()
        
        if self.match(TokenType.SEMICOLON):
            return None
        
        if tok.type == TokenType.IF:
            return self.parse_if()
        elif tok.type == TokenType.WHILE:
            return self.parse_while()
        elif tok.type == TokenType.DO:
            return self.parse_do()
        elif tok.type == TokenType.FOR:
            return self.parse_for()
        elif tok.type == TokenType.REPEAT:
            return self.parse_repeat()
        elif tok.type == TokenType.FUNCTION:
            return self.parse_function_def()
        elif tok.type == TokenType.LOCAL:
            return self.parse_local()
        elif tok.type == TokenType.RETURN:
            return self.parse_return()
        elif tok.type == TokenType.BREAK:
            self.advance()
            return LuaNode(NodeType.BREAK, line=tok.line)
        elif tok.type == TokenType.GOTO:
            self.advance()
            name = self.expect(TokenType.NAME)
            node = LuaNode(NodeType.NAME, value=f"__goto_{name.value}", line=tok.line)
            return node
        elif tok.type == TokenType.DCOLON:
            # Label
            self.advance()
            name = self.expect(TokenType.NAME)
            self.expect(TokenType.DCOLON)
            return LuaNode(NodeType.NAME, value=f"__label_{name.value}", line=tok.line)
        else:
            return self.parse_expr_stat()
    
    def parse_if(self) -> LuaNode:
        line = self.current().line
        self.expect(TokenType.IF)
        node = LuaNode(NodeType.IF, line=line)
        
        cond = self.parse_expression()
        self.expect(TokenType.THEN)
        body = self.parse_block()
        
        node.add_child(cond)
        node.add_child(body)
        
        while self.check(TokenType.ELSEIF):
            self.advance()
            ei_cond = self.parse_expression()
            self.expect(TokenType.THEN)
            ei_body = self.parse_block()
            node.add_child(ei_cond)
            node.add_child(ei_body)
        
        if self.match(TokenType.ELSE):
            else_body = self.parse_block()
            node.add_child(else_body)
        else:
            node.add_child(None)  # Pas de else
        
        self.expect(TokenType.END)
        return node
    
    def parse_while(self) -> LuaNode:
        line = self.current().line
        self.expect(TokenType.WHILE)
        cond = self.parse_expression()
        self.expect(TokenType.DO)
        body = self.parse_block()
        self.expect(TokenType.END)
        return LuaNode(NodeType.WHILE, children=[cond, body], line=line)
    
    def parse_do(self) -> LuaNode:
        line = self.current().line
        self.expect(TokenType.DO)
        body = self.parse_block()
        self.expect(TokenType.END)
        return LuaNode(NodeType.DO, children=[body], line=line)
    
    def parse_for(self) -> LuaNode:
        line = self.current().line
        self.expect(TokenType.FOR)
        name = self.expect(TokenType.NAME)
        
        if self.match(TokenType.ASSIGN):
            # Numérique
            start = self.parse_expression()
            self.expect(TokenType.COMMA)
            limit = self.parse_expression()
            step  = None
            if self.match(TokenType.COMMA):
                step = self.parse_expression()
            self.expect(TokenType.DO)
            body  = self.parse_block()
            self.expect(TokenType.END)
            
            node = LuaNode(NodeType.FORNUM, line=line)
            node.value = name.value
            node.children = [start, limit, step or LuaNode(NodeType.NUMBER, value=1), body]
            return node
        else:
            # Générique
            names = [name.value]
            while self.match(TokenType.COMMA):
                names.append(self.expect(TokenType.NAME).value)
            self.expect(TokenType.IN)
            
            iters = [self.parse_expression()]
            while self.match(TokenType.COMMA):
                iters.append(self.parse_expression())
            
            self.expect(TokenType.DO)
            body = self.parse_block()
            self.expect(TokenType.END)
            
            node = LuaNode(NodeType.FORGEN, line=line)
            node.value = names
            node.children = iters + [body]
            return node
    
    def parse_repeat(self) -> LuaNode:
        line = self.current().line
        self.expect(TokenType.REPEAT)
        body = self.parse_block()
        self.expect(TokenType.UNTIL)
        cond = self.parse_expression()
        return LuaNode(NodeType.REPEAT, children=[body, cond], line=line)
    
    def parse_function_def(self) -> LuaNode:
        line = self.current().line
        self.expect(TokenType.FUNCTION)
        
        # Nom (peut être a.b.c:d)
        name = self.expect(TokenType.NAME).value
        fields = [name]
        is_method = False
        
        while self.match(TokenType.DOT):
            fields.append(self.expect(TokenType.NAME).value)
        
        if self.match(TokenType.COLON):
            fields.append(self.expect(TokenType.NAME).value)
            is_method = True
        
        func = self.parse_function_body(is_method=is_method, line=line)
        
        node = LuaNode(NodeType.FUNCTION_DEF, line=line)
        node.value = fields
        node.add_child(func)
        return node
    
    def parse_local(self) -> LuaNode:
        line = self.current().line
        self.expect(TokenType.LOCAL)
        
        if self.check(TokenType.FUNCTION):
            self.advance()
            name = self.expect(TokenType.NAME).value
            func = self.parse_function_body(line=line)
            node = LuaNode(NodeType.LOCAL_FUNCTION, line=line)
            node.value = name
            node.add_child(func)
            return node
        
        # Variables locales
        names = [self.expect(TokenType.NAME).value]
        attribs = [self._parse_attrib()]
        
        while self.match(TokenType.COMMA):
            names.append(self.expect(TokenType.NAME).value)
            attribs.append(self._parse_attrib())
        
        exprs = []
        if self.match(TokenType.ASSIGN):
            exprs.append(self.parse_expression())
            while self.match(TokenType.COMMA):
                exprs.append(self.parse_expression())
        
        node = LuaNode(NodeType.LOCAL_ASSIGN, line=line)
        node.value = {'names': names, 'attribs': attribs}
        node.children = exprs
        return node
    
    def _parse_attrib(self) -> Optional[str]:
        if self.match(TokenType.LT):
            name = self.expect(TokenType.NAME).value
            self.expect(TokenType.GT)
            return name
        return None
    
    def parse_return(self) -> LuaNode:
        line = self.current().line
        self.expect(TokenType.RETURN)
        node = LuaNode(NodeType.RETURN, line=line)
        
        return_end = {
            TokenType.ELSE, TokenType.ELSEIF, TokenType.END,
            TokenType.UNTIL, TokenType.EOF, TokenType.SEMICOLON
        }
        
        if not self.check(*return_end):
            node.add_child(self.parse_expression())
            while self.match(TokenType.COMMA):
                node.add_child(self.parse_expression())
        
        return node
    
    def parse_expr_stat(self) -> LuaNode:
        """Assignment ou appel de fonction."""
        line = self.current().line
        expr = self.parse_suffixed_expr()
        
        # Multi-assignment: a, b = ...
        targets = [expr]
        while self.match(TokenType.COMMA):
            targets.append(self.parse_suffixed_expr())
        
        if self.match(TokenType.ASSIGN):
            values = [self.parse_expression()]
            while self.match(TokenType.COMMA):
                values.append(self.parse_expression())
            
            node = LuaNode(NodeType.ASSIGN, line=line)
            node.value = targets
            node.children = values
            return node
        
        # C'est un appel de fonction
        if len(targets) == 1 and targets[0].node_type in (NodeType.CALL, NodeType.METHOD_CALL):
            return LuaNode(NodeType.CALL_STMT, children=[targets[0]], line=line)
        
        raise SyntaxError(f"[Parser] Unexpected expression statement at line {line}")
    
    # --------------------------------------------------------
    #  EXPRESSIONS
    # --------------------------------------------------------
    
    def parse_expression(self, min_priority: int = 0) -> LuaNode:
        """Parse une expression binaire avec précédence (Pratt parser)."""
        
        line = self.current().line
        
        # Opérateur unaire
        if self.current().type in self.UNARY_OPS:
            op  = self.advance()
            rhs = self.parse_expression(self.UNARY_PRIORITY)
            lhs = LuaNode(NodeType.UNOP, children=[rhs], value=op.value, line=line)
        else:
            lhs = self.parse_simple_expr()
        
        while self.current().type in self.PRIORITY:
            ttype = self.current().type
            left_p, right_p = self.PRIORITY[ttype]
            
            if left_p <= min_priority:
                break
            
            op = self.advance()
            rhs = self.parse_expression(right_p)
            lhs = LuaNode(NodeType.BINOP, children=[lhs, rhs], value=op.value, line=line)
        
        return lhs
    
    def parse_simple_expr(self) -> LuaNode:
        tok = self.current()
        
        if tok.type == TokenType.NUMBER:
            self.advance()
            return LuaNode(NodeType.NUMBER, value=tok.value, line=tok.line)
        
        elif tok.type == TokenType.STRING:
            self.advance()
            return LuaNode(NodeType.STRING, value=tok.value, line=tok.line)
        
        elif tok.type == TokenType.TRUE:
            self.advance()
            return LuaNode(NodeType.BOOLEAN, value=True, line=tok.line)
        
        elif tok.type == TokenType.FALSE:
            self.advance()
            return LuaNode(NodeType.BOOLEAN, value=False, line=tok.line)
        
        elif tok.type == TokenType.NIL:
            self.advance()
            return LuaNode(NodeType.NIL, line=tok.line)
        
        elif tok.type == TokenType.ELLIPSIS:
            self.advance()
            return LuaNode(NodeType.VARARG, line=tok.line)
        
        elif tok.type == TokenType.FUNCTION:
            self.advance()
            return self.parse_function_body(line=tok.line)
        
        elif tok.type == TokenType.LBRACE:
            return self.parse_table_constructor()
        
        else:
            return self.parse_suffixed_expr()
    
    def parse_suffixed_expr(self) -> LuaNode:
        """Gère les chaînes de suffixes : indexation, champs, appels."""
        node = self.parse_primary_expr()
        
        while True:
            tok = self.current()
            
            if tok.type == TokenType.DOT:
                self.advance()
                field = self.expect(TokenType.NAME)
                node  = LuaNode(NodeType.FIELD, children=[node],
                                value=field.value, line=tok.line)
            
            elif tok.type == TokenType.LBRACKET:
                self.advance()
                idx  = self.parse_expression()
                self.expect(TokenType.RBRACKET)
                node = LuaNode(NodeType.INDEX, children=[node, idx], line=tok.line)
            
            elif tok.type == TokenType.COLON:
                self.advance()
                method = self.expect(TokenType.NAME)
                args   = self.parse_call_args()
                node   = LuaNode(NodeType.METHOD_CALL, children=[node] + args,
                                 value=method.value, line=tok.line)
            
            elif tok.type in (TokenType.LPAREN, TokenType.STRING,
                              TokenType.LBRACE):
                args = self.parse_call_args()
                node = LuaNode(NodeType.CALL, children=[node] + args, line=tok.line)
            
            else:
                break
        
        return node
    
    def parse_primary_expr(self) -> LuaNode:
        tok = self.current()
        
        if tok.type == TokenType.NAME:
            self.advance()
            return LuaNode(NodeType.NAME, value=tok.value, line=tok.line)
        
        elif tok.type == TokenType.LPAREN:
            self.advance()
            expr = self.parse_expression()
            self.expect(TokenType.RPAREN)
            return expr
        
        raise SyntaxError(
            f"[Parser] Unexpected token {tok.type.value} '{tok.value}' at line {tok.line}"
        )
    
    def parse_call_args(self) -> List[LuaNode]:
        tok = self.current()
        
        if tok.type == TokenType.LPAREN:
            self.advance()
            args = []
            if not self.check(TokenType.RPAREN):
                args.append(self.parse_expression())
                while self.match(TokenType.COMMA):
                    args.append(self.parse_expression())
            self.expect(TokenType.RPAREN)
            return args
        
        elif tok.type == TokenType.STRING:
            self.advance()
            return [LuaNode(NodeType.STRING, value=tok.value, line=tok.line)]
        
        elif tok.type == TokenType.LBRACE:
            return [self.parse_table_constructor()]
        
        raise SyntaxError(f"[Parser] Expected function arguments at line {tok.line}")
    
    def parse_function_body(self, is_method=False, line=0) -> LuaNode:
        self.expect(TokenType.LPAREN)
        
        params   = []
        has_vararg = False
        
        if is_method:
            params.append('self')
        
        if not self.check(TokenType.RPAREN):
            if self.check(TokenType.ELLIPSIS):
                self.advance()
                has_vararg = True
            else:
                params.append(self.expect(TokenType.NAME).value)
                while self.match(TokenType.COMMA):
                    if self.check(TokenType.ELLIPSIS):
                        self.advance()
                        has_vararg = True
                        break
                    params.append(self.expect(TokenType.NAME).value)
        
        self.expect(TokenType.RPAREN)
        body = self.parse_block()
        self.expect(TokenType.END)
        
        node = LuaNode(NodeType.FUNCTION_EXPR, line=line)
        node.value = {'params': params, 'has_vararg': has_vararg}
        node.add_child(body)
        return node
    
    def parse_table_constructor(self) -> LuaNode:
        line = self.current().line
        self.expect(TokenType.LBRACE)
        
        node = LuaNode(NodeType.TABLE, line=line)
        
        field_sep = {TokenType.COMMA, TokenType.SEMICOLON}
        
        while not self.check(TokenType.RBRACE):
            tok = self.current()
            
            if tok.type == TokenType.LBRACKET:
                # [expr] = expr
                self.advance()
                key = self.parse_expression()
                self.expect(TokenType.RBRACKET)
                self.expect(TokenType.ASSIGN)
                val = self.parse_expression()
                entry = LuaNode(NodeType.ASSIGN, children=[key, val], line=tok.line)
                node.add_child(entry)
            
            elif tok.type == TokenType.NAME and self.peek_type(1) == TokenType.ASSIGN:
                # name = expr
                name = self.advance().value
                self.advance()  # =
                val = self.parse_expression()
                key = LuaNode(NodeType.STRING, value=name, line=tok.line)
                entry = LuaNode(NodeType.ASSIGN, children=[key, val], line=tok.line)
                node.add_child(entry)
            
            else:
                # expr
                val = self.parse_expression()
                node.add_child(val)
            
            if not self.match(*field_sep):
                break
        
        self.expect(TokenType.RBRACE)
        return node