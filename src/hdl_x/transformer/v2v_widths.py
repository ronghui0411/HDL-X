"""以仿射式比较参数范围；不把可覆盖的父参数折叠为默认值。"""

from collections import Counter
from typing import NamedTuple

from hdl_x.diagnostics import SemanticError
from hdl_x.ir import (
    BinaryExpr,
    BinaryOperator,
    Identifier,
    Instance,
    Literal,
    Module,
    RangeDirection,
    Slice,
    VectorRange,
    VectorType,
)


class Affine(NamedTuple):
    terms: tuple[tuple[str, int], ...] = ()
    constant: int = 0

    def combine(self, other: "Affine", scale: int = 1) -> "Affine":
        terms = Counter(dict(self.terms))
        for name, factor in other.terms:
            terms[name] += scale * factor
        return Affine(
            tuple(sorted((name, n) for name, n in terms.items() if n)),
            self.constant + scale * other.constant,
        )

    def before(self, other: "Affine") -> bool:
        return self.terms == other.terms and self.constant < other.constant


Env = dict[str, Affine | None]


def affine(node: object, env: Env) -> Affine | None:
    if isinstance(node, Identifier):
        return env.get(node.name)
    if isinstance(node, Literal):
        node = node.value
    if type(node) is int:
        return Affine((), node)
    if isinstance(node, BinaryExpr):
        a, b = affine(node.left, env), affine(node.right, env)
        if a is not None and b is not None:
            if node.operator is BinaryOperator.ADD:
                return a.combine(b)
            if node.operator is BinaryOperator.SUBTRACT:
                return a.combine(b, -1)
            if node.operator is BinaryOperator.MULTIPLY:
                if not a.terms:
                    return Affine().combine(b, a.constant)
                if not b.terms:
                    return Affine().combine(a, b.constant)
    return None


def bounds(node: Slice | VectorRange, env: Env) -> tuple[Affine, Affine] | None:
    left, right = affine(node.left, env), affine(node.right, env)
    if left is None or right is None:
        return None
    if node.direction is RangeDirection.ASCENDING:
        return left, right
    return right, left


def width(node: Slice | VectorRange, env: Env) -> Affine | None:
    pair = bounds(node, env)
    if pair is None:
        return None
    return pair[1].combine(pair[0], -1).combine(Affine((), 1))


def check_ports(instance: Instance, child: Module, env: Env, types: dict[str, object]) -> None:
    overrides = {
        binding.formal
        if binding.position is None
        else child.parameters[binding.position].name: affine(binding.value, env)
        for binding in instance.parameter_bindings
    }
    inner: Env = {}
    for param in child.parameters:
        inner[param.name] = overrides.get(param.name, affine(param.default, inner))
    ports = {port.name: port for port in child.ports}
    for binding in instance.port_bindings:
        port = (
            ports.get(binding.formal) if binding.position is None else child.ports[binding.position]
        )
        if port is None or not isinstance(port.rtl_type, VectorType):
            continue
        actual = binding.value
        if isinstance(actual, Identifier) and isinstance(t := types.get(actual.name), VectorType):
            actual = t.range
        if not isinstance(actual, Slice | VectorRange):
            continue
        expected = width(port.rtl_type.range, inner)
        if (
            expected is None
            or expected != width(actual, env)
            or (not expected.terms and expected.constant <= 0)
        ):
            raise SemanticError(
                f"实例 {instance.name} 端口 {port.name} 参数代入后无法证明位宽相等且有效",
                code="HDLX-V2V-PORT-WIDTH",
                source_span=binding.source_span or instance.source_span,
            )
