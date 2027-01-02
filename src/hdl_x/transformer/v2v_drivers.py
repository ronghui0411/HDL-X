"""按声明作用域、独立驱动源和静态闭区间检查 V2V 写入。"""

from collections.abc import Iterator, Sequence
from typing import NamedTuple

from hdl_x.diagnostics import SemanticError
from hdl_x.ir import (
    BlockStatement,
    CaseStatement,
    CombinationalProcess,
    ContinuousAssignment,
    Design,
    ForGenerate,
    Identifier,
    IfGenerate,
    IfStatement,
    Index,
    Instance,
    Module,
    PortDirection,
    ProceduralAssignment,
    SequentialProcess,
    Signal,
    Slice,
    Variable,
)

from .v2v_widths import Affine, Env, affine, bounds, check_ports

Interval = tuple[Affine, Affine]
Path = tuple[str, ...]


class _Write(NamedTuple):
    owner: object
    interval: Interval | None


def _assignments(body: Sequence[object]) -> Iterator[ProceduralAssignment]:
    for stmt in body:
        if isinstance(stmt, ProceduralAssignment):
            yield stmt
        elif isinstance(stmt, IfStatement):
            yield from _assignments(stmt.then_body)
            yield from _assignments(stmt.else_body)
        elif isinstance(stmt, CaseStatement):
            for alternative in stmt.alternatives:
                yield from _assignments(alternative.body)
            yield from _assignments(stmt.default_body)
        elif isinstance(stmt, BlockStatement):
            yield from _assignments(stmt.statements)


def _outputs(instance: Instance, modules: dict[str, Module]) -> Iterator[tuple[object, object]]:
    unit = modules.get(instance.referenced_unit)
    ports = unit.ports if unit else []
    named = {port.name: port for port in ports}
    for binding in instance.port_bindings:
        port = named.get(binding.formal) if binding.formal is not None else None
        if binding.position is not None and binding.position < len(ports):
            port = ports[binding.position]
        if port is None or port.direction is PortDirection.INOUT:
            raise SemanticError(
                f"实例 {instance.name} 的端口方向未知或为双向，无法证明单驱动",
                code="HDLX-V2V-PORT-DRIVER",
                source_span=instance.source_span,
            )
        if port.direction is PortDirection.OUTPUT and binding.value is not None:
            # 同一实例的不同输出端口也是独立驱动源。
            yield binding, binding.value


def _writes(item: object, modules: dict[str, Module]) -> Iterator[tuple[object, object]]:
    if isinstance(item, Instance):
        yield from _outputs(item, modules)
    elif isinstance(item, ContinuousAssignment):
        yield item, item.target
    elif isinstance(item, SequentialProcess | CombinationalProcess):
        if isinstance(item, SequentialProcess):
            for stmt in _assignments(item.reset_body):
                yield item, stmt.target
        for stmt in _assignments(item.body):
            yield item, stmt.target


def _grid(target: object, loops: tuple[ForGenerate, ...], env: Env) -> Interval | None:
    """从小步长到大步长证明每次平移均越过内层完整包围区间。"""
    names = frozenset(loop.index_name for loop in loops)
    if len(names) != len(loops):
        return None
    symbols = {**env, **{name: Affine(((name, 1),)) for name in names}}
    if isinstance(target, Index):
        low = high = affine(target.index, symbols, names)
    elif isinstance(target, Slice):
        pair = bounds(target, symbols, names)
        if pair is None:
            return None
        low, high = pair
    else:
        return None
    if low is None or high is None or high.before(low):
        return None

    def step(bound: Affine, name: str) -> Affine:
        terms = tuple((k.split(":", 1)[1], n) for k, n in bound.terms if k.startswith(name + ":"))
        return Affine(terms, dict(bound.terms).get(name, 0))

    def base(bound: Affine) -> Affine:
        terms = tuple((k, n) for k, n in bound.terms if k not in names and ":" not in k)
        return Affine(terms, bound.constant)

    strides = {name: step(low, name) for name in names}
    if any(step(high, name) != strides[name] for name in names):
        return None
    low, high = base(low), base(high)

    def order(g: ForGenerate) -> tuple[bool, int]:
        delta = strides[g.index_name]
        return bool(delta.terms), abs(delta.constant)

    for loop in sorted(loops, key=order):
        delta = strides[loop.index_name]
        limits = bounds(loop.range, env)
        if limits is None:
            return None
        if delta.terms:
            # 参数步长必须恰好等于已证明的内层跨度，且循环端点为常数。
            if delta != high.combine(low, -1).combine(Affine((), 1)):
                return None
            if any(limit.terms for limit in limits):
                return None
            low = low.combine(delta, limits[0].constant)
            high = high.combine(delta, limits[1].constant)
            continue
        stride = delta.constant
        if loop.range.width != 1 and not high.before(low.combine(Affine((), abs(stride)))):
            return None
        start, stop = limits if stride >= 0 else limits[::-1]
        low, high = low.combine(start, stride), high.combine(stop, stride)
    return low, high


def _region(
    target: object, loops: tuple[ForGenerate, ...], item: object, key: Path, env: Env
) -> Interval | None:
    # 组合过程在末尾回写整个局部变量，不能按源语句位片拆分驱动。
    if isinstance(item, CombinationalProcess):
        target = None
    repeated = [loop for loop in loops if loop.range.width != 1]
    if repeated:
        region = _grid(target, loops, env)
        if region is not None:
            return region
        raise SemanticError(
            f"generate {repeated[0].label} 无法证明各次迭代对 {'.'.join(key)!r} 的写入互斥",
            code="HDLX-V2V-GENERATE-DRIVER",
            source_span=item.source_span,
            suggestion="使用循环局部信号，或用互不重叠的仿射索引或分片。",
        )
    if isinstance(target, Index):
        index = affine(target.index, env)
        return None if index is None else (index, index)
    if isinstance(target, Slice):
        return bounds(target, env)
    return None


def analyze_drivers(design: Design) -> None:
    """每个模块独立检查，不展开符号循环或用默认参数猜测实际范围。"""
    modules = {module.name: module for module in design.modules}
    for module in design.modules:
        for port in module.ports:
            if port.direction is PortDirection.INOUT:
                raise SemanticError(
                    f"双向端口 {port.name} 需要未支持的驱动分辨语义",
                    code="HDLX-V2V-PORT-DRIVER",
                    source_span=port.source_span,
                )
        drivers: dict[Path, list[_Write]] = {}
        for port in module.ports:
            if port.direction is PortDirection.INPUT:
                drivers[(port.name,)] = [_Write(port, None)]
        env = {p.name: Affine(((p.name, 1),)) for p in module.parameters}
        types = {p.name: p.rtl_type for p in module.ports}
        _scope(module.items, modules, drivers, {}, (), (), env, types)


def _scope(
    items: Sequence[object],
    modules: dict[str, Module],
    drivers: dict[Path, list[_Write]],
    bindings: dict[str, tuple[Path, int]],
    path: Path,
    loops: tuple[ForGenerate, ...],
    env: Env,
    types: dict[str, object],
) -> None:
    local = dict(bindings)
    env, types = dict(env), dict(types)
    for loop in loops:
        env.pop(loop.index_name, None)
    for item in items:
        if isinstance(item, Signal | Variable):
            env.pop(item.name, None)
            types[item.name] = item.rtl_type
            local[item.name] = ((*path, item.name), len(loops))
    for item in items:
        if isinstance(item, ForGenerate):
            _scope(
                item.body, modules, drivers, local, (*path, item.label), (*loops, item), env, types
            )
        elif isinstance(item, IfGenerate):
            _scope(item.then_body, modules, drivers, local, (*path, item.label), loops, env, types)
            _scope(
                item.else_body,
                modules,
                drivers,
                local,
                (*path, item.label, "else"),
                loops,
                env,
                types,
            )
        elif isinstance(item, Instance) and item.referenced_unit in modules:
            check_ports(item, modules[item.referenced_unit], env, types)
        for owner, target in _writes(item, modules):
            root = target.value if isinstance(target, Index | Slice) else target
            if not isinstance(root, Identifier):
                raise SemanticError(
                    "无法证明复合写入目标的独立驱动范围",
                    code="HDLX-V2V-DRIVER-TARGET",
                    source_span=item.source_span,
                )
            key, depth = local.get(root.name, ((root.name,), 0))
            if isinstance(target, Index | Slice):
                if any(loop.index_name in local for loop in loops[depth:]):
                    raise SemanticError(
                        f"无法确认 {root.name!r} 的索引绑定到未遮蔽的 genvar",
                        code="HDLX-V2V-GENERATE-DRIVER",
                        source_span=item.source_span,
                    )
            region = _region(target, loops[depth:], item, key, env)
            previous = drivers.setdefault(key, [])
            for other, interval in previous:
                if other is owner and not any(g.range.width != 1 for g in loops[depth:]):
                    continue
                if (
                    region
                    and interval
                    and (region[1].before(interval[0]) or interval[1].before(region[0]))
                ):
                    continue
                raise SemanticError(
                    f"signal {'.'.join(key)!r} 有独立驱动重叠或无法证明范围互斥",
                    code="HDLX-V2V-MULTIPLE-DRIVER",
                    source_span=item.source_span,
                    suggestion="合并驱动或使用可证明互不重叠的静态位片。",
                )
            previous.append(_Write(owner, region))
