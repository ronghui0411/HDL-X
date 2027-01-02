"""证明时钟过程中的立即更新只作用于本次执行私有的临时量。"""

from hdl_x.diagnostics import UnsupportedConstructError
from hdl_x.ir import (
    AssignmentKind,
    CaseStatement,
    Identifier,
    IfStatement,
    IRNode,
    Literal,
    Module,
    NullStatement,
    ProceduralAssignment,
    SequentialProcess,
    StatementNode,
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
    """逐路径证明本次执行已定义，不允许跨边沿或从复位继承临时值。"""
    writes = list(_assignments([*process.reset_body, *process.body]))
    immediate = [s for s in writes if s.assignment_kind is AssignmentKind.BLOCKING]
    if not immediate:
        return ()

    def reject(reason: str) -> None:
        raise UnsupportedConstructError(
            f"时序 blocking 临时量不安全：{reason}",
            code="HDLX-V2V-SEQUENTIAL-BLOCKING",
            source_span=immediate[0].source_span,
        )

    if (
        not any(item is process for item in module.items)
        or len(immediate) == len(writes)
        or any(not isinstance(s.target, Identifier) for s in writes)
    ):
        reject("仅支持模块顶层、整对象的混合赋值")
    names = {s.target.name for s in immediate}
    if not names <= {signal.name for signal in module.signals}:
        reject("不能写入公开端口")
    if _references((process.clock, process.reset), names) or any(
        _references(item, names) for item in module.items if item is not process
    ):
        reject("临时量被其他语句或时钟引用")

    def walk(body: list[StatementNode], incoming: set[str]) -> set[str]:
        defined = incoming.copy()
        for stmt in body:
            if isinstance(stmt, ProceduralAssignment):
                if _references(stmt.value, names - defined):
                    reject("本次执行存在先读后写路径")
                if stmt.assignment_kind is AssignmentKind.BLOCKING:
                    defined.add(stmt.target.name)
                elif stmt.target.name in names:
                    reject("同一目标混用立即和延迟更新")
            elif isinstance(stmt, IfStatement):
                if _references(stmt.condition, names - defined):
                    reject("条件读取未定义临时量")
                defined = walk(stmt.then_body, defined) & walk(stmt.else_body, defined)
            elif isinstance(stmt, CaseStatement):
                if _references(stmt.expression, names - defined):
                    reject("case 读取未定义临时量")
                paths = [walk(stmt.default_body, defined)]
                for alt in stmt.alternatives:
                    if not all(isinstance(selector, Literal) for selector in alt.selectors):
                        reject("混合过程的 case 仅支持常量选择项")
                    paths.append(walk(alt.body, defined))
                defined = set.intersection(*paths)
            elif not isinstance(stmt, NullStatement):
                reject("无法证明控制流中的临时量定义")
        return defined

    walk(process.reset_body, set())
    walk(process.body, set())
    return tuple(dict.fromkeys(s.target.name for s in immediate))
