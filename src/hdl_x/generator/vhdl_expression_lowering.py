"""VHDL target 的名称、类型、表达式与条件 lowering。"""

from __future__ import annotations

import re

from hdl_x.diagnostics import GenerationError
from hdl_x.ir import (
    BinaryExpr,
    BinaryOperator,
    BooleanType,
    Concatenation,
    FunctionCall,
    Identifier,
    Index,
    IntegerType,
    Literal,
    LiteralKind,
    RangeDirection,
    RTLType,
    ScalarType,
    Slice,
    TernaryExpr,
    UnaryExpr,
    UnaryOperator,
    VectorRange,
    VectorType,
)
from hdl_x.transformer.identifier_resolver import NameStyle
from hdl_x.transformer.v2v_widths import Affine, width

_VHDL_KEYWORDS = frozenset(
    "abs access after alias all and architecture array assert assume attribute begin "
    "block body buffer bus case component configuration constant context cover default "
    "disconnect downto else elsif end entity exit fair file for force function generate "
    "generic group guarded if impure in inertial inout is label library linkage literal "
    "loop map mod nand new next nor not null of on open or others out package parameter "
    "port postponed procedure process property protected pure range record register reject "
    "release rem report restrict return rol ror select sequence severity shared signal sla "
    "sll sra srl strong subtype then to transport type unaffected units until use variable "
    "view vmode vprop vunit wait when while with xnor xor".split()
)

_BINARY_OPERATORS: dict[BinaryOperator, tuple[str, int]] = {
    BinaryOperator.LOGICAL_OR: ("or", 2),
    BinaryOperator.LOGICAL_AND: ("and", 3),
    BinaryOperator.BITWISE_OR: ("or", 4),
    BinaryOperator.BITWISE_XOR: ("xor", 5),
    BinaryOperator.BITWISE_XNOR: ("xnor", 5),
    BinaryOperator.BITWISE_AND: ("and", 6),
    BinaryOperator.EQUAL: ("=", 7),
    BinaryOperator.NOT_EQUAL: ("/=", 7),
    BinaryOperator.LESS_THAN: ("<", 8),
    BinaryOperator.LESS_EQUAL: ("<=", 8),
    BinaryOperator.GREATER_THAN: (">", 8),
    BinaryOperator.GREATER_EQUAL: (">=", 8),
    BinaryOperator.SHIFT_LEFT: ("sll", 9),
    BinaryOperator.SHIFT_RIGHT: ("srl", 9),
    BinaryOperator.ARITHMETIC_SHIFT_RIGHT: ("sra", 9),
    BinaryOperator.ADD: ("+", 10),
    BinaryOperator.SUBTRACT: ("-", 10),
    BinaryOperator.MULTIPLY: ("*", 11),
    BinaryOperator.DIVIDE: ("/", 11),
    BinaryOperator.MODULO: ("rem", 11),
    BinaryOperator.POWER: ("**", 12),
}

_UNARY_OPERATORS: dict[UnaryOperator, str] = {
    UnaryOperator.LOGICAL_NOT: "not ",
    UnaryOperator.BITWISE_NOT: "not ",
    UnaryOperator.NEGATE: "-",
    UnaryOperator.POSITIVE: "+",
    UnaryOperator.REDUCTION_AND: "and ",
    UnaryOperator.REDUCTION_OR: "or ",
    UnaryOperator.REDUCTION_XOR: "xor ",
}

_COMPARISONS = {
    BinaryOperator.EQUAL,
    BinaryOperator.NOT_EQUAL,
    BinaryOperator.LESS_THAN,
    BinaryOperator.LESS_EQUAL,
    BinaryOperator.GREATER_THAN,
    BinaryOperator.GREATER_EQUAL,
}

_SHIFTS = {
    BinaryOperator.SHIFT_LEFT, BinaryOperator.SHIFT_RIGHT, BinaryOperator.ARITHMETIC_SHIFT_RIGHT,
}


class VhdlNameAllocator:
    """按 VHDL basic identifier 和大小写不敏感规则稳定分配名称。"""

    def __init__(self, style: NameStyle) -> None:
        self._style = style
        self._used: set[str] = set()

    def reserve(self, name: str) -> None:
        self._used.add(name.casefold())

    def allocate(self, source: str) -> str:
        candidate = re.sub(r"[^A-Za-z0-9_]+", "_", self._apply_style(source))
        candidate = re.sub(r"_+", "_", candidate).strip("_")
        if not candidate or not candidate[0].isalpha():
            candidate = f"hdl_x_{candidate or 'name'}"
        if candidate.casefold() in _VHDL_KEYWORDS:
            candidate = f"{candidate}_hdl_x"
        base = candidate
        suffix = 2
        while candidate.casefold() in self._used:
            candidate = f"{base}_{suffix}"
            suffix += 1
        self.reserve(candidate)
        return candidate

    def _apply_style(self, name: str) -> str:
        if self._style is NameStyle.PRESERVE:
            return name
        words = [
            part
            for part in re.split(r"[_\s]+|(?<=[a-z0-9])(?=[A-Z])", name)
            if part
        ]
        lowered = [word.lower() for word in words]
        if not lowered:
            return name
        if self._style is NameStyle.SNAKE_CASE:
            return "_".join(lowered)
        if self._style is NameStyle.CAMEL_CASE:
            return lowered[0] + "".join(word.capitalize() for word in lowered[1:])
        return "".join(word.capitalize() for word in lowered)


class VhdlExpressionLowering:
    """在一个 module scope 内完成 target expression/type 决策。"""

    def __init__(
        self,
        names: dict[str, str],
        rtl_types: dict[str, RTLType],
    ) -> None:
        self.names = names
        self.rtl_types = rtl_types

    def type_text(self, rtl_type: object) -> str:
        if isinstance(rtl_type, ScalarType):
            if rtl_type.signed:
                raise GenerationError(
                    "signed scalar 不能在不改变位宽语义时映射到 VHDL",
                    code="HDLX-V2V-SIGNED-SCALAR",
                    source_span=rtl_type.source_span,
                )
            return "std_logic"
        if isinstance(rtl_type, VectorType):
            base = "signed" if rtl_type.signed else "unsigned"
            return f"{base}({self.range_text(rtl_type.range)})"
        if isinstance(rtl_type, IntegerType):
            if rtl_type.minimum is not None and rtl_type.maximum is not None:
                return f"integer range {rtl_type.minimum} to {rtl_type.maximum}"
            return "integer"
        if isinstance(rtl_type, BooleanType):
            return "boolean"
        raise GenerationError(
            f"无法映射 RTL 类型 {type(rtl_type).__name__}",
            code="HDLX-V2V-TYPE",
            source_span=getattr(rtl_type, "source_span", None),
        )

    def range_text(self, value: VectorRange) -> str:
        direction = "to" if value.direction is RangeDirection.ASCENDING else "downto"
        return (
            f"{self.bound_text(value.left)} {direction} "
            f"{self.bound_text(value.right)}"
        )

    def bound_text(self, value: object) -> str:
        if isinstance(value, int) and not isinstance(value, bool):
            return str(value)
        return self.expression(value)

    def expression(
        self,
        expression: object,
        *,
        replacements: dict[str, str] | None = None,
        parent: int = 0,
    ) -> str:
        replacements = replacements or {}
        if isinstance(expression, Identifier):
            return replacements.get(
                expression.name,
                self.names.get(expression.name, expression.name),
            )
        if isinstance(expression, Literal):
            return self._literal(expression)
        if isinstance(expression, UnaryExpr):
            precedence = 13
            operand = self.expression(
                expression.operand,
                replacements=replacements,
                parent=precedence,
            )
            text = _UNARY_OPERATORS[expression.operator] + operand
            return f"({text})" if precedence < parent else text
        if isinstance(expression, BinaryExpr):
            if expression.operator in {
                BinaryOperator.MULTIPLY, BinaryOperator.SHIFT_LEFT,
                BinaryOperator.SHIFT_RIGHT, BinaryOperator.ARITHMETIC_SHIFT_RIGHT,
            } and self._contains_vector(expression):
                raise GenerationError(
                    "嵌套向量乘法或移位需要独立的中间位宽，请拆成独立赋值",
                    code="HDLX-V2V-OPERATOR-SIZING",
                    source_span=expression.source_span,
                )
            if expression.operator in {
                BinaryOperator.CASE_EQUAL,
                BinaryOperator.CASE_NOT_EQUAL,
            }:
                raise GenerationError(
                    "Verilog case equality 对 X/Z 的结果无法直接映射到 VHDL",
                    code="HDLX-V2V-CASE-EQUALITY",
                    source_span=expression.source_span,
                )
            operator, precedence = _BINARY_OPERATORS[expression.operator]
            left = self.expression(
                expression.left,
                replacements=replacements,
                parent=precedence,
            )
            right = self.expression(
                expression.right,
                replacements=replacements,
                parent=precedence + 1,
            )
            text = f"{left} {operator} {right}"
            return f"({text})" if precedence < parent else text
        if isinstance(expression, TernaryExpr):
            precedence = 1
            condition = self.condition(expression.condition, replacements=replacements)
            when_true = self.expression(
                expression.when_true,
                replacements=replacements,
                parent=precedence,
            )
            when_false = self.expression(
                expression.when_false,
                replacements=replacements,
                parent=precedence,
            )
            text = f"{when_true} when {condition} else {when_false}"
            return f"({text})" if precedence < parent else text
        if isinstance(expression, Concatenation):
            return " & ".join(
                self.expression(item, replacements=replacements, parent=7)
                for item in expression.parts
            )
        if isinstance(expression, Index):
            value = self.expression(expression.value, replacements=replacements, parent=14)
            index = self.expression(expression.index, replacements=replacements)
            return f"{value}({index})"
        if isinstance(expression, Slice):
            value = self.expression(expression.value, replacements=replacements, parent=14)
            direction = (
                "to" if expression.direction is RangeDirection.ASCENDING else "downto"
            )
            left = self.expression(expression.left, replacements=replacements)
            right = self.expression(expression.right, replacements=replacements)
            return f"{value}({left} {direction} {right})"
        if isinstance(expression, FunctionCall):
            raise GenerationError(
                "function call 不在 v0.3 MVP 内",
                code="HDLX-V2V-FUNCTION",
                source_span=expression.source_span,
            )
        raise GenerationError(
            f"无法渲染表达式 {type(expression).__name__}",
            code="HDLX-V2V-EXPRESSION",
            source_span=getattr(expression, "source_span", None),
        )

    def condition(
        self,
        expression: object,
        *,
        replacements: dict[str, str] | None = None,
    ) -> str:
        replacements = replacements or {}
        if isinstance(expression, UnaryExpr) and expression.operator is UnaryOperator.LOGICAL_NOT:
            if self._is_bit_expression(expression.operand):
                return f"{self.expression(expression.operand, replacements=replacements)} = '0'"
            nested = self.condition(expression.operand, replacements=replacements)
            return f"not ({nested})"
        if isinstance(expression, BinaryExpr):
            if expression.operator is BinaryOperator.LOGICAL_AND:
                left = self.condition(expression.left, replacements=replacements)
                right = self.condition(expression.right, replacements=replacements)
                return f"({left}) and ({right})"
            if expression.operator is BinaryOperator.LOGICAL_OR:
                left = self.condition(expression.left, replacements=replacements)
                right = self.condition(expression.right, replacements=replacements)
                return f"({left}) or ({right})"
            if expression.operator in _COMPARISONS:
                return self.expression(expression, replacements=replacements)
        if self._is_bit_expression(expression):
            value = self.expression(expression, replacements=replacements)
            return f"{value} = '1'"
        if isinstance(self.target_type(expression), IntegerType):
            value = self.expression(expression, replacements=replacements)
            return f"{value} /= 0"
        raise GenerationError(
            "Verilog integral condition 缺少可证明的一位/boolean 类型",
            code="HDLX-V2V-CONDITION-TYPE",
            source_span=getattr(expression, "source_span", None),
        )

    def assignment_value(
        self,
        value: object,
        target: object,
        *,
        target_text: str,
        replacements: dict[str, str] | None = None,
    ) -> str:
        rtl_type = self.target_type(target)
        if (
            isinstance(target, Identifier) and isinstance(rtl_type, VectorType)
            and isinstance(value, BinaryExpr)
            and (isinstance(value.left, BinaryExpr) or isinstance(value.right, BinaryExpr))
        ):
            nested = self._mixed_tree(value, rtl_type, target_text, replacements)
            if nested is not None:
                return f"signed({nested})" if rtl_type.signed else nested
        if isinstance(value, BinaryExpr) and value.operator in _COMPARISONS | {
            BinaryOperator.MULTIPLY, BinaryOperator.SHIFT_LEFT, BinaryOperator.SHIFT_RIGHT,
            BinaryOperator.ARITHMETIC_SHIFT_RIGHT,
        }:
            return self._sized_operator(value, target, target_text, replacements)
        if isinstance(target, Identifier) and isinstance(rtl_type, VectorType):
            sized = self._vector_value(value, rtl_type, target_text, replacements)
            if sized is not None:
                return sized
        if isinstance(value, Literal) and type(value.value) is int:
            integer = value.value
            if isinstance(rtl_type, ScalarType):
                if integer not in {0, 1}:
                    raise GenerationError(
                        "unsized integer 无法无损赋给单比特 target",
                        code="HDLX-V2V-UNSIZED-LITERAL",
                        source_span=value.source_span,
                    )
                return f"'{integer}'"
            if isinstance(rtl_type, VectorType):
                function = "to_signed" if rtl_type.signed else "to_unsigned"
                return f"{function}({integer}, {target_text}'length)"
        return self.expression(value, replacements=replacements)

    def _contains_vector(self, node: object) -> bool:
        if isinstance(node, BinaryExpr):
            return self._contains_vector(node.left) or self._contains_vector(node.right)
        if isinstance(node, UnaryExpr):
            return self._contains_vector(node.operand)
        if isinstance(node, Concatenation | TernaryExpr):
            return True
        return isinstance(self.target_type(node), VectorType)

    def _mixed_tree(
        self, value: BinaryExpr, target: VectorType, name: str, replacements: dict[str, str] | None
    ) -> str | None:
        leaves: dict[str, VectorType] = {}
        special = False

        def collect(node: object) -> bool:
            nonlocal special
            if isinstance(node, Identifier):
                typ = self.target_type(node)
                if not isinstance(typ, VectorType):
                    return False
                leaves[node.name] = typ
                return True
            if not isinstance(node, BinaryExpr):
                return False
            if node.operator in _SHIFTS:
                special = True
                return collect(node.left)
            if node.operator == BinaryOperator.MULTIPLY:
                special = True
            elif node.operator not in (BinaryOperator.ADD, BinaryOperator.SUBTRACT):
                return False
            return collect(node.left) and collect(node.right)

        if not collect(value) or not special:
            return None
        signed = all(t.signed for t in leaves.values())
        widths = [target.width, *(t.width for t in leaves.values())]
        if all(width is not None for width in widths):
            size = str(max(widths))
        else:
            size = f"{name}'length"
            for key in leaves:
                source = (replacements or {}).get(key, self.names.get(key, key))
                size = f"maximum({size}, {source}'length)"

        def lower(node: Identifier | BinaryExpr) -> str:
            # 每个节点保留共同宽度的位模式；仅扩展和算术右移需要有符号解释。
            if isinstance(node, Identifier):
                text = self.expression(node, replacements=replacements)
                if signed:
                    return f"unsigned(resize({text}, {size}))"
                if leaves[node.name].signed:
                    text = f"unsigned({text})"
                return f"resize({text}, {size})"
            x = lower(node.left)
            op = node.operator
            if op in _SHIFTS:
                count = self._shift_count(node.right, replacements)
                if signed and op is BinaryOperator.ARITHMETIC_SHIFT_RIGHT:
                    return f"unsigned(shift_right(signed({x}), {count}))"
                fn = "shift_left" if op is BinaryOperator.SHIFT_LEFT else "shift_right"
                return f"{fn}({x}, {count})"
            y = lower(node.right)
            if op == BinaryOperator.MULTIPLY:
                return f"resize({x} * {y}, {size})"
            return f"({x} {_BINARY_OPERATORS[op][0]} {y})"

        return f"resize({lower(value)}, {name}'length)"

    def _shift_count(self, node: object, replacements: dict[str, str] | None) -> str:
        typ = self.target_type(node)
        if isinstance(node, Identifier) and isinstance(typ, VectorType):
            if not typ.signed and typ.width is not None and 1 <= typ.width <= 31:
                return f"to_integer({self.expression(node, replacements=replacements)})"
        if isinstance(node, Literal) and type(node.value) is int and 0 <= node.value <= 2147483647:
            return str(node.value)
        raise GenerationError(
            "移位量必须是非负整数或至多 31 位的 unsigned 向量",
            code="HDLX-V2V-OPERATOR-SIZING", source_span=getattr(node, "source_span", None),
        )

    def _sized_operator(
        self, value: BinaryExpr, target: object, name: str, replacements: dict[str, str] | None
    ) -> str:
        def unsupported() -> GenerationError:
            return GenerationError(
                "仅支持整向量直接运算、标量比较结果和非负常量或至多 31 位的 unsigned 移位量",
                code="HDLX-V2V-OPERATOR-SIZING", source_span=value.source_span,
            )

        left, right = value.left, value.right
        a, b = self.target_type(left), self.target_type(right)
        dest = self.target_type(target)
        if not isinstance(target, Identifier) or not isinstance(left, Identifier) or not isinstance(
            a, VectorType
        ):
            raise unsupported()
        x = self.expression(left, replacements=replacements)
        op = value.operator
        if op in _COMPARISONS or op is BinaryOperator.MULTIPLY:
            y = self.expression(right, replacements=replacements)
            if not isinstance(right, Identifier) or not isinstance(b, VectorType):
                raise unsupported()
            signed = a.signed and b.signed
            if not signed:
                x = f"unsigned({x})" if a.signed else x
                y = f"unsigned({y})" if b.signed else y
            if op in _COMPARISONS:
                if not isinstance(dest, ScalarType):
                    raise unsupported()
                # numeric_std 同类型比较按较宽操作数对齐，与结果标量无关。
                return f"'1' when {x} {_BINARY_OPERATORS[op][0]} {y} else '0'"
            # numeric_std 乘积为两个操作数的总宽；缩窄必须截低位。
            result = f"{x} * {y}"
            if signed:
                size = f"maximum({x}'length + {y}'length, {name}'length)"
                result = f"unsigned(resize({result}, {size}))"
        else:
            y = self._shift_count(right, replacements)
            # 先按左操作数符号扩展，完成移位后才截断；右操作数不参与结果宽度。
            extended = f"resize({x}, maximum({x}'length, {name}'length))"
            arithmetic = a.signed and op is BinaryOperator.ARITHMETIC_SHIFT_RIGHT
            if a.signed and not arithmetic:
                extended = f"unsigned({extended})"
            function = "shift_left" if op is BinaryOperator.SHIFT_LEFT else "shift_right"
            result = f"{function}({extended}, {y})"
            if arithmetic:
                result = f"unsigned({result})"
        if not isinstance(dest, VectorType):
            raise unsupported()
        result = f"resize({result}, {name}'length)"
        return f"signed({result})" if dest.signed else result

    def _vector_value(
        self, value: object, target: VectorType, name: str, replacements: dict[str, str] | None
    ) -> str | None:
        args: list[Identifier] = []

        def collect(node: object) -> bool:
            if isinstance(node, Identifier):
                args.append(node)
                return isinstance(self.rtl_types.get(node.name), VectorType)
            return (
                isinstance(node, BinaryExpr)
                and node.operator in {BinaryOperator.ADD, BinaryOperator.SUBTRACT}
                and collect(node.left) and collect(node.right)
            )

        if not collect(value):
            return None
        vectors = [self.rtl_types[arg.name] for arg in args]
        env = {key: Affine(((key, 1),)) for key in self.rtl_types}
        dest = width(target.range, env)
        signed = all(t.signed for t in vectors)
        parts = {}
        for arg, typ in zip(args, vectors, strict=True):
            text = self.expression(arg, replacements=replacements)
            src = width(typ.range, env)
            if typ.signed and not signed:
                text = f"unsigned({text})"
            if src is None or dest is None or src != dest:
                # 加减法对低 N 位封闭。signed resize 缩窄会保留符号位，
                # 因此只用它扩展，再用 unsigned 截取低位。
                if signed and src is not None and dest is not None and src.before(dest):
                    text = f"resize({text}, {name}'length)"
                elif signed:
                    size = f"maximum({text}'length, {name}'length)"
                    text = f"signed(resize(unsigned(resize({text}, {size})), {name}'length))"
                else:
                    text = f"resize({text}, {name}'length)"
            parts[arg.name] = text
        # 纯加减树共享上下文；沿用表达式渲染的结合性，不能逐层改变符号性。
        result = self.expression(value, replacements=parts)
        if signed != target.signed:
            result = f"{'signed' if target.signed else 'unsigned'}({result})"
        return result

    def target_type(self, target: object) -> RTLType | None:
        name = self.root_name(target)
        return None if name is None else self.rtl_types.get(name)

    def _is_bit_expression(self, expression: object) -> bool:
        rtl_type = self.target_type(expression)
        if isinstance(rtl_type, ScalarType | BooleanType):
            return True
        if isinstance(expression, Literal):
            return expression.literal_kind is LiteralKind.BIT or expression.bit_width == 1
        if isinstance(expression, Index):
            return True
        return False

    @classmethod
    def root_name(cls, target: object) -> str | None:
        if isinstance(target, Identifier):
            return target.name
        if isinstance(target, Index | Slice):
            return cls.root_name(target.value)
        return None

    @staticmethod
    def _literal(literal: Literal) -> str:
        value = literal.value
        if type(value) is bool:
            return "true" if value else "false"
        if type(value) is int:
            return str(value)
        unquoted = (
            value[1:-1]
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\""
            else value
        )
        bits = unquoted.replace("_", "").upper()
        if literal.literal_kind is LiteralKind.BIT or len(bits) == 1:
            return f"'{bits}'"
        if (
            literal.literal_kind in {LiteralKind.BIT_VECTOR, LiteralKind.UNSPECIFIED}
            and re.fullmatch(r"[01XZ]+", bits)
        ):
            return f'"{bits}"'
        raise GenerationError(
            f"literal {value!r} 无法安全映射到 VHDL",
            code="HDLX-V2V-LITERAL",
            source_span=literal.source_span,
        )


__all__ = ["VhdlExpressionLowering", "VhdlNameAllocator"]
