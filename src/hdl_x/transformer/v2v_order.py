"""证明时钟过程中的立即更新只作用于本次执行私有的临时量。"""

from hdl_x.diagnostics import UnsupportedConstructError
from hdl_x.ir import (
    AssignmentKind,
    Identifier,
    IRNode,
    Module,
    ProceduralAssignment,
    SequentialProcess,
)

from .v2v_drivers import _assignments


def _references(node: object, names: set[str]) -> bool:
    if isinstance(node, Identifier):
        return node.name in names
    if isinstance(node, IRNode):
        return any(_references(getattr(node, key), names) for key in type(node).model_fields)
    if isinstance(node, list | tuple):
        return any(_references(item, names) for item in node)
    return False


def private_temporaries(module: Module, process: SequentialProcess) -> tuple[str, ...]:
    """仅接受模块顶层无复位的直线时序过程；跨边沿状态必须使用延迟更新。"""
    statements = [*process.reset_body, *process.body]
    immediate = [
        s for s in _assignments(statements) if s.assignment_kind is AssignmentKind.BLOCKING
    ]
    if not immediate:
        return ()

    def reject(reason: str) -> None:
        raise UnsupportedConstructError(
            f"时序 blocking 临时量不安全：{reason}",
            code="HDLX-V2V-SEQUENTIAL-BLOCKING",
            source_span=immediate[0].source_span,
        )

    if (
        process.reset is not None
        or not any(item is process for item in module.items)
        or len(immediate) == len(statements)
        or any(
            not isinstance(s, ProceduralAssignment) or not isinstance(s.target, Identifier)
            for s in statements
        )
    ):
        reject("仅支持顶层、无复位、整对象的直线混合赋值")
    names = {s.target.name for s in immediate}
    if not names <= {signal.name for signal in module.signals}:
        reject("不能写入公开端口")
    if _references(process.clock, names) or any(
        _references(item, names) for item in module.items if item is not process
    ):
        reject("临时量被其他语句或时钟引用")
    defined: dict[str, None] = {}
    for stmt in statements:
        if _references(stmt.value, names - defined.keys()):
            reject("本次时钟边沿内先读后写")
        if stmt.assignment_kind is AssignmentKind.BLOCKING:
            defined[stmt.target.name] = None
        elif stmt.target.name in names:
            reject("同一目标混用立即和延迟更新")
    return tuple(defined)
