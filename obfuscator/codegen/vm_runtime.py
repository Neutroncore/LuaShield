# obfuscator/codegen/vm_runtime.py
"""
Génère le runtime de la VM Lua.
C'est le cœur de l'obfuscation : ce code Lua interprète
le bytecode personnalisé généré par VMCompiler.
"""

import random
from ..transforms.vm_transform import VMFunction, VMOp, VMInstruction
from typing import List


class VMRuntimeGenerator:
    """
    Génère le code Lua de la VM interprète.
    
    Architecture de la VM générée :
    
    Stack-based VM avec :
    - Array comme stack (table Lua)
    - PC (Program Counter)
    - Table de dispatch (opcode → handler)
    - Frames pour les appels de fonction
    - Upvalue management
    """
    
    def __init__(self, ops: VMOp, rng: random.Random):
        self.ops = ops
        self.rng = rng
        
        # Noms internes de la VM (tous obfusqués)
        self._vm_name    = self._gen_var()
        self._exec_name  = self._gen_var()
        self._stack_name = self._gen_var()
        self._pc_name    = self._gen_var()
        self._frame_name = self._gen_var()
    
    def _gen_var(self, length: int = 10) -> str:
        chars = 'IlO0'
        name  = ''.join(self.rng.choice(chars) for _ in range(length))
        while name[0] in '0O':
            name = self.rng.choice('Il') + name[1:]
        return name
    
    def generate_vm_runtime(self) -> str:
        """
        Génère le code Lua complet de la VM.
        """
        ops  = self.ops
        vm   = self._vm_name
        exe  = self._exec_name
        stk  = self._stack_name
        pc_v = self._pc_name
        frm  = self._frame_name
        
        # Noms des variables internes de la VM
        v_stack   = self._gen_var()
        v_pc      = self._gen_var()
        v_top     = self._gen_var()
        v_consts  = self._gen_var()
        v_funcs   = self._gen_var()
        v_upvals  = self._gen_var()
        v_locals  = self._gen_var()
        v_instr   = self._gen_var()
        v_op      = self._gen_var()
        v_dispatch = self._gen_var()
        v_frame   = self._gen_var()
        
        # Génère la table de dispatch mélangée
        dispatch_code = self._generate_dispatch_table(
            v_stack, v_pc, v_top, v_consts, v_funcs, v_upvals, v_locals,
            v_instr, v_op, v_frame
        )
        
        return f'''
-- [VM RUNTIME - PROPRIETARY]
local {vm}

local function {exe}(__proto, __upvalues_in, ...)
    -- Initialisation du frame d'exécution
    local {v_stack}   = {{}}
    local {v_top}     = 0
    local {v_pc}      = 1
    local {v_consts}  = __proto.K
    local {v_funcs}   = __proto.F
    local {v_upvals}  = __upvalues_in or {{}}
    local {v_locals}  = {{}}
    local {v_instr}   = __proto.I
    local {v_dispatch}
    
    -- Initialise les paramètres
    local __args = {{...}}
    for __i = 1, __proto.P do
        {v_locals}[__i - 1] = __args[__i]
    end
    
    -- Helpers inline
    local function __push(__v)
        {v_top} = {v_top} + 1
        {v_stack}[{v_top}] = __v
    end
    
    local function __pop()
        local __v = {v_stack}[{v_top}]
        {v_stack}[{v_top}] = nil
        {v_top} = {v_top} - 1
        return __v
    end
    
    local function __peek(__offset)
        return {v_stack}[{v_top} - (__offset or 0)]
    end
    
    local function __get_const()
        local __h = {v_instr}[{v_pc}]
        local __l = {v_instr}[{v_pc} + 1]
        {v_pc} = {v_pc} + 2
        local __idx = (__h << 8) | __l
        return {v_consts}[__idx + 1]  -- Lua 1-indexed
    end
    
    local function __get_byte()
        local __b = {v_instr}[{v_pc}]
        {v_pc} = {v_pc} + 1
        return __b
    end
    
    local function __get_word()
        local __h = {v_instr}[{v_pc}]
        local __l = {v_instr}[{v_pc} + 1]
        {v_pc} = {v_pc} + 2
        -- Interprète comme offset signé
        local __w = (__h << 8) | __l
        if __w > 32767 then __w = __w - 65536 end
        return __w
    end
    
    -- Table de dispatch : opcode → fonction handler
    {dispatch_code}
    
    -- Boucle d'interprétation principale
    while {v_pc} <= #{v_instr} do
        local {v_op} = {v_instr}[{v_pc}]
        {v_pc} = {v_pc} + 1
        
        local __handler = {v_dispatch}[{v_op}]
        if __handler then
            local __result = __handler()
            if __result ~= nil then
                return table.unpack(__result)
            end
        end
    end
    
    return nil
end

{vm} = {{
    exec = {exe},
    
    -- Charge et exécute un prototype VM
    run = function(__bytecode, ...)
        return {exe}(__bytecode, {{}}, ...)
    end
}}
'''
    
    def _generate_dispatch_table(
        self,
        v_stack, v_pc, v_top, v_consts, v_funcs, v_upvals, v_locals,
        v_instr, v_op, v_frame
    ) -> str:
        """
        Génère la table de dispatch des opcodes.
        
        Chaque handler est une closure locale qui accède
        aux variables de la VM via upvalues.
        """
        ops     = self.ops
        entries = {}
        
        def make_handler(op_name: str, body: str) -> str:
            byte = ops.byte_of(op_name)
            return f"[{byte}] = function()\n{body}\n    end"
        
        # ---- LOAD_CONST ----
        entries['LOAD_CONST'] = make_handler('LOAD_CONST', '''
        local __h = __get_byte(); local __l = __get_byte()
        local __idx = (__h << 8) | __l
        __push(__consts[__idx + 1])'''.replace('__consts', v_consts)
        .replace('__push', '__push').replace('__get_byte', '__get_byte'))
        
        # Génère tous les handlers
        all_handlers = self._all_handlers(
            v_stack, v_pc, v_top, v_consts, v_funcs, v_upvals, v_locals, v_instr
        )
        
        # Mélange l'ordre pour confondre l'analyse
        handler_list = list(all_handlers.items())
        self.rng.shuffle(handler_list)
        
        dispatch_var = self._gen_var()
        
        lines = [f"    local {dispatch_var} = {{"]
        for op_name, handler_body in handler_list:
            try:
                byte = ops.byte_of(op_name)
                lines.append(f"        [{byte}] = function()")
                lines.append(handler_body)
                lines.append("        end,")
            except KeyError:
                pass  # Opcode non défini, skip
        
        lines.append("    }")
        
        # Rend dispatch_var accessible
        lines.append(f"    {self._gen_var()} = {dispatch_var}")  # Alias mort
        
        # Remplace le nom de la dispatch table dans le runtime
        result = '\n'.join(lines)
        
        # Injecte des dead handlers (opcodes non utilisés)
        dead_handlers = self._generate_dead_handlers()
        result += f"\n    -- Dead handlers (leurres)\n{dead_handlers}"
        
        # Le nom de la dispatch var doit être connu dans le run loop
        # On renomme pour correspondre au runtime template
        return result.replace(dispatch_var, self._gen_var())
    
    def _all_handlers(
        self,
        stk, pc, top, consts, funcs, upvals, locals_, instrs
    ) -> dict:
        """Retourne tous les handlers d'opcodes."""
        ops = self.ops
        
        def push(v):
            return f"{top} = {top} + 1; {stk}[{top}] = {v}"
        
        def pop():
            return f"(function() local __v = {stk}[{top}]; {stk}[{top}] = nil; {top} = {top} - 1; return __v end)()"
        
        def get_byte():
            return f"(function() local __b = {instrs}[{pc}]; {pc} = {pc} + 1; return __b end)()"
        
        def get_word():
            return f"""(function()
                local __h = {instrs}[{pc}]; local __l = {instrs}[{pc}+1]; {pc} = {pc} + 2
                local __w = (__h << 8) | __l
                if __w > 32767 then __w = __w - 65536 end
                return __w
            end)()"""
        
        def get_const():
            return f"""(function()
                local __h = {instrs}[{pc}]; local __l = {instrs}[{pc}+1]; {pc} = {pc} + 2
                return {consts}[((__h << 8) | __l) + 1]
            end)()"""
        
        def binop(lua_op):
            return f"""
            local __b = {stk}[{top}]; {stk}[{top}] = nil; {top} = {top} - 1
            local __a = {stk}[{top}]; {stk}[{top}] = nil; {top} = {top} - 1
            {top} = {top} + 1; {stk}[{top}] = __a {lua_op} __b"""
        
        return {
            'LOAD_CONST': f"""
            local __h = {instrs}[{pc}]; local __l = {instrs}[{pc}+1]; {pc} = {pc}+2
            {top} = {top}+1; {stk}[{top}] = {consts}[((__h<<8)|__l)+1]""",
            
            'LOAD_NIL': f"""
            {top} = {top}+1; {stk}[{top}] = nil""",
            
            'LOAD_TRUE': f"""
            {top} = {top}+1; {stk}[{top}] = true""",
            
            'LOAD_FALSE': f"""
            {top} = {top}+1; {stk}[{top}] = false""",
            
            'LOAD_VAR': f"""
            local __idx = {instrs}[{pc}]; {pc} = {pc}+1
            {top} = {top}+1; {stk}[{top}] = {locals_}[__idx]""",
            
            'STORE_VAR': f"""
            local __idx = {instrs}[{pc}]; {pc} = {pc}+1
            {locals_}[__idx] = {stk}[{top}]; {stk}[{top}] = nil; {top} = {top}-1""",
            
            'LOAD_GLOBAL': f"""
            local __h = {instrs}[{pc}]; local __l = {instrs}[{pc}+1]; {pc} = {pc}+2
            local __k = {consts}[((__h<<8)|__l)+1]
            {top} = {top}+1; {stk}[{top}] = _G[__k]""",
            
            'STORE_GLOBAL': f"""
            local __h = {instrs}[{pc}]; local __l = {instrs}[{pc}+1]; {pc} = {pc}+2
            local __k = {consts}[((__h<<8)|__l)+1]
            _G[__k] = {stk}[{top}]; {stk}[{top}] = nil; {top} = {top}-1""",
            
            'LOAD_UPVAL': f"""
            local __idx = {instrs}[{pc}]; {pc} = {pc}+1
            {top} = {top}+1; {stk}[{top}] = {upvals}[__idx+1]""",
            
            'STORE_UPVAL': f"""
            local __idx = {instrs}[{pc}]; {pc} = {pc}+1
            {upvals}[__idx+1] = {stk}[{top}]; {stk}[{top}] = nil; {top} = {top}-1""",
            
            'GET_TABLE': f"""
            local __k = {stk}[{top}]; {stk}[{top}]=nil; {top}={top}-1
            local __t = {stk}[{top}]; {stk}[{top}]=nil; {top}={top}-1
            {top}={top}+1; {stk}[{top}] = __t[__k]""",
            
            'SET_TABLE': f"""
            local __v = {stk}[{top}]; {stk}[{top}]=nil; {top}={top}-1
            local __k = {stk}[{top}]; {stk}[{top}]=nil; {top}={top}-1
            local __t = {stk}[{top}]; {stk}[{top}]=nil; {top}={top}-1
            __t[__k] = __v""",
            
            'NEW_TABLE': f"""
            {top}={top}+1; {stk}[{top}] = {{}}""",
            
            'ADD':    binop('+'),
            'SUB':    binop('-'),
            'MUL':    binop('*'),
            'DIV':    binop('/'),
            'MOD':    binop('%'),
            'POW':    binop('^'),
            'IDIV':   binop('//'),
            'BAND':   binop('&'),
            'BOR':    binop('|'),
            'BXOR':   binop('~'),
            'SHL':    binop('<<'),
            'SHR':    binop('>>'),
            'CONCAT': binop('..'),
            'EQ':     binop('=='),
            'NEQ':    binop('~='),
            'LT':     binop('<'),
            'LEQ':    binop('<='),
            'GT':     binop('>'),
            'GEQ':    binop('>='),
            
            'NOT': f"""
            {stk}[{top}] = not {stk}[{top}]""",
            
            'BNOT': f"""
            {stk}[{top}] = ~{stk}[{top}]""",
            
            'LEN': f"""
            {stk}[{top}] = #{stk}[{top}]""",
            
            'AND': f"""
            local __b = {stk}[{top}]; {stk}[{top}]=nil; {top}={top}-1
            local __a = {stk}[{top}]
            {stk}[{top}] = __a and __b""",
            
            'OR': f"""
            local __b = {stk}[{top}]; {stk}[{top}]=nil; {top}={top}-1
            local __a = {stk}[{top}]
            {stk}[{top}] = __a or __b""",
            
            'JMP': f"""
            local __h = {instrs}[{pc}]; local __l = {instrs}[{pc}+1]; {pc}={pc}+2
            local __off = (__h<<8)|__l
            if __off > 32767 then __off = __off-65536 end
            {pc} = {pc} + __off""",
            
            'JMP_TRUE': f"""
            local __h = {instrs}[{pc}]; local __l = {instrs}[{pc}+1]; {pc}={pc}+2
            local __off = (__h<<8)|__l
            if __off > 32767 then __off = __off-65536 end
            local __cond = {stk}[{top}]; {stk}[{top}]=nil; {top}={top}-1
            if __cond then {pc} = {pc} + __off end""",
            
            'JMP_FALSE': f"""
            local __h = {instrs}[{pc}]; local __l = {instrs}[{pc}+1]; {pc}={pc}+2
            local __off = (__h<<8)|__l
            if __off > 32767 then __off = __off-65536 end
            local __cond = {stk}[{top}]; {stk}[{top}]=nil; {top}={top}-1
            if not __cond then {pc} = {pc} + __off end""",
            
            'JMP_NIL': f"""
            local __h = {instrs}[{pc}]; local __l = {instrs}[{pc}+1]; {pc}={pc}+2
            local __off = (__h<<8)|__l
            if __off > 32767 then __off = __off-65536 end
            local __cond = {stk}[{top}]; {stk}[{top}]=nil; {top}={top}-1
            if __cond == nil then {pc} = {pc} + __off end""",
            
            'CALL': f"""
            local __nargs = {instrs}[{pc}]; local __keep = {instrs}[{pc}+1]; {pc}={pc}+2
            local __args = {{}}
            for __i = __nargs, 1, -1 do
                __args[__i] = {stk}[{top}]; {stk}[{top}]=nil; {top}={top}-1
            end
            local __fn = {stk}[{top}]; {stk}[{top}]=nil; {top}={top}-1
            if __keep == 1 then
                local __r = {{pcall(__fn, table.unpack(__args))}}
                if __r[1] then
                    {top}={top}+1; {stk}[{top}] = __r[2]
                else
                    error(__r[2], 0)
                end
            else
                pcall(__fn, table.unpack(__args))
            end""",
            
            'CALL_METHOD': f"""
            local __nargs = {instrs}[{pc}]; local __keep = {instrs}[{pc}+1]; {pc}={pc}+2
            local __args = {{}}
            for __i = __nargs, 1, -1 do
                __args[__i] = {stk}[{top}]; {stk}[{top}]=nil; {top}={top}-1
            end
            local __mname = {stk}[{top}]; {stk}[{top}]=nil; {top}={top}-1
            local __obj   = {stk}[{top}]; {stk}[{top}]=nil; {top}={top}-1
            local __fn = __obj[__mname]
            if __keep == 1 then
                local __r = {{pcall(__fn, __obj, table.unpack(__args))}}
                if __r[1] then
                    {top}={top}+1; {stk}[{top}] = __r[2]
                else
                    error(__r[2], 0)
                end
            else
                pcall(__fn, __obj, table.unpack(__args))
            end""",
            
            'RETURN': f"""
            local __n = {instrs}[{pc}]; {pc}={pc}+1
            local __rets = {{}}
            for __i = __n, 1, -1 do
                __rets[__i] = {stk}[{top}]; {stk}[{top}]=nil; {top}={top}-1
            end
            return __rets""",
            
            'RETURN_NONE': """
            return {{}}""",
            
            'MAKE_FUNC': f"""
            local __idx = {instrs}[{pc}]; {pc}={pc}+1
            local __proto_child = {funcs}[__idx+1]
            -- Capture les upvalues du scope courant
            local __captured_upvals = {{}}
            for __uv_name, __uv_idx in pairs(__proto_child.UV) do
                __captured_upvals[__uv_idx+1] = {locals_}[__uv_idx] or {upvals}[__uv_idx+1]
            end
            {top}={top}+1
            {stk}[{top}] = function(...)
                return __vm_exec(__proto_child, __captured_upvals, ...)
            end""".replace('__vm_exec', self._exec_name),
            
            'PUSH_SCOPE': f"""
            -- Scope push : no-op en stack VM (les locals sont indexés directement)""",
            
            'POP_SCOPE': f"""
            local __count = {instrs}[{pc}]; {pc}={pc}+1
            -- Cleanup des locals du scope (GC aid)""",
            
            'FOR_PREP': f"""
            local __h = {instrs}[{pc}]; local __l = {instrs}[{pc}+1]; {pc}={pc}+2
            local __step  = {stk}[{top}]; {stk}[{top}]=nil; {top}={top}-1
            local __limit = {stk}[{top}]; {stk}[{top}]=nil; {top}={top}-1
            local __start = {stk}[{top}]; {stk}[{top}]=nil; {top}={top}-1
            -- Vérifie si la boucle doit s'exécuter
            if (__step > 0 and __start > __limit) or (__step < 0 and __start < __limit) then
                local __off = (__h<<8)|__l
                if __off > 32767 then __off = __off-65536 end
                {pc} = {pc} + __off
            else
                -- Stocke l'état de la boucle for numérique
                {top}={top}+1; {stk}[{top}] = __start
                {top}={top}+1; {stk}[{top}] = __limit
                {top}={top}+1; {stk}[{top}] = __step
            end""",
            
            'FOR_STEP': f"""
            local __var_idx = {instrs}[{pc}]
            local __h = {instrs}[{pc}+1]; local __l = {instrs}[{pc}+2]; {pc}={pc}+3
            local __step  = {stk}[{top}]
            local __limit = {stk}[{top}-1]
            local __val   = {locals_}[__var_idx]
            __val = __val + __step
            if (__step > 0 and __val <= __limit) or (__step < 0 and __val >= __limit) then
                {locals_}[__var_idx] = __val
                local __off = (__h<<8)|__l
                if __off > 32767 then __off = __off-65536 end
                {pc} = {pc} + __off
            else
                -- Fin de boucle : nettoie la stack
                {top}={top}-3
            end""",
            
            'DUP': f"""
            {top}={top}+1; {stk}[{top}] = {stk}[{top}-1]""",
            
            'POP': f"""
            {stk}[{top}]=nil; {top}={top}-1""",
            
            'SWAP': f"""
            {stk}[{top}], {stk}[{top}-1] = {stk}[{top}-1], {stk}[{top}]""",
            
            'NOP': """
            -- NOP : dead code anchor""",
        }
    
    def _generate_dead_handlers(self) -> str:
        """Génère de faux handlers pour des opcodes inexistants."""
        ops   = self.ops
        lines = []
        
        # Opcodes non utilisés par notre VM → handlers leurres
        used_opcodes = set(ops._op_to_byte.values())
        all_opcodes  = set(range(256))
        unused       = list(all_opcodes - used_opcodes)
        
        # Sélectionne quelques-uns pour les faux handlers
        for byte in self.rng.sample(unused, min(10, len(unused))):
            dead_var = self._gen_var()
            lines.append(f"""    -- Dead handler 0x{byte:02X}
    -- [{byte}] = function()
    --     local {dead_var} = {self.rng.randint(0, 0xFFFF)}
    --     {dead_var} = {dead_var} ~ 0x{self.rng.randint(0, 0xFF):02X}
    -- end,""")
        
        return '\n'.join(lines)
    
    def serialize_vmfunction(self, func: VMFunction, depth: int = 0) -> str:
        """
        Sérialise une VMFunction en table Lua.
        
        Format de la table :
        {
            I = {opcodes...},   -- Instructions (bytes)
            K = {consts...},    -- Constantes
            F = {children...},  -- Fonctions filles
            P = n,              -- Nombre de paramètres
            UV = {}             -- Noms des upvalues
        }
        """
        indent = "  " * depth
        
        # Instructions → array de bytes
        instr_bytes = []
        for instr in func.instructions:
            instr_bytes.append(instr.opcode)
            instr_bytes.extend(instr.operands)
        
        instr_str = '{' + ','.join(str(b) for b in instr_bytes) + '}'
        
        # Constantes
        const_parts = []
        for const in func.constants:
            if isinstance(const, str):
                escaped = const.replace('\\', '\\\\').replace('"', '\\"') \
                              .replace('\n', '\\n').replace('\0', '\\0')
                const_parts.append(f'"{escaped}"')
            elif isinstance(const, bool):
                const_parts.append('true' if const else 'false')
            elif const is None:
                const_parts.append('nil')
            elif isinstance(const, float):
                const_parts.append(repr(const))
            else:
                const_parts.append(str(const))
        
        consts_str = '{' + ','.join(const_parts) + '}'
        
        # Fonctions filles
        child_parts = []
        for child in func.children:
            child_parts.append(self.serialize_vmfunction(child, depth + 1))
        
        funcs_str = '{' + ','.join(child_parts) + '}'
        
        # Upvalues
        uv_parts = []
        for i, name in enumerate(func.upvalue_names):
            uv_parts.append(f'["{name}"]={i}')
        uv_str = '{' + ','.join(uv_parts) + '}'
        
        return (f"{{I={instr_str},K={consts_str},"
                f"F={funcs_str},P={func.param_count},"
                f"UV={uv_str}}}")