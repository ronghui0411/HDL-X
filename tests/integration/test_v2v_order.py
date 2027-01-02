from pathlib import Path

import pytest

from hdl_x.diagnostics import GenerationError, UnsupportedConstructError
from hdl_x.generator.vhdl_lowering import VhdlLowering
from hdl_x.pipeline import ConversionOptions, convert_file

pytestmark = pytest.mark.slang_integration
FIXTURES = Path(__file__).parents[1] / "fixtures" / "verilog"


@pytest.mark.ghdl_integration
@pytest.mark.parametrize(
    "fixture", ["nested_math", "ordered", "unsupported_nested_signed", "unsupported_nested_sizing"]
)
def test_ordered_expressions(fixture: str) -> None:
    result = convert_file(
        FIXTURES / f"v3_{fixture}.v",
        source_language="verilog",
        target_language="vhdl",
        options=ConversionOptions(validate=True),
    )
    text = result.text
    if fixture == "ordered":
        assert VhdlLowering().lower(result.design).name_mappings["Ordered.tmp"] == "tmp_now"
        assert text.count("private scratch") == 1
        assert "signal tmp" not in text
        assert "variable tmp_now : unsigned" in text
        assert text.index("first <= tmp_now;") < text.index("tmp_now := tmp_now - b;")
        assert text.index("last <= a;") < text.index("last <= tmp_now + a;")
        assert "previous <= first;" in text
    elif fixture == "nested_math":
        assert "resize(unsigned(a), wide'length)" in text
        assert "resize(mid, staged'length)" in text
    else:
        assert "unsigned(a)" in text or "resize(a," in text


@pytest.mark.parametrize("strict", [True, False])
@pytest.mark.parametrize(
    ("body", "extra"),
    [
        ("q<=t; t=d;", ""),
        ("t=d; t<=q; q<=t;", ""),
        ("t=d; q<=t;", "assign y=t;"),
        ("t=d; q<=t;", "always @(negedge clk) r<=t;"),
        ("if(d) t=q; q<=t;", ""),
        ("q=d; t<=q;", ""),
        ("case(d) 1'b0:t=d; default:q<=d; endcase q<=t;", ""),
        ("if(t) t=d; else t=q; q<=t;", ""),
        ("case(t) 1'b0:t=d; default:t=q; endcase q<=t;", ""),
        ("if(d) t=d; else t<=q; q<=t;", ""),
    ],
)
def test_unsafe_mixed_order(tmp_path: Path, strict: bool, body: str, extra: str) -> None:
    path = tmp_path / "order.v"
    path.write_text(
        "module Top(input wire clk,d,output reg q); reg t,r; wire y;\n"
        f"always @(posedge clk) begin {body} end\n{extra}\nendmodule\n",
        encoding="utf-8",
    )
    with pytest.raises(UnsupportedConstructError) as caught:
        convert_file(
            path,
            source_language="verilog",
            target_language="vhdl",
            options=ConversionOptions(strict=strict, best_effort=not strict),
        )
    assert caught.value.code == "HDLX-V2V-SEQUENTIAL-BLOCKING"
    assert caught.value.diagnostic.source_span.start.line == 2


@pytest.mark.ghdl_integration
@pytest.mark.parametrize("async_reset", [False, True])
def test_branch_order(tmp_path: Path, async_reset: bool) -> None:
    path = tmp_path / "flow.v"
    code = (FIXTURES / "v3_path_order.v").read_text(encoding="utf-8")
    path.write_text(code if async_reset else code.replace(" or posedge rst", ""), encoding="utf-8")
    result = convert_file(
        path,
        source_language="verilog",
        target_language="vhdl",
        options=ConversionOptions(validate=True),
    )
    assert "variable tmp_now" in result.text
    assert "tmp_now := d + q;" in result.text
    assert result.text.count("q <= tmp_now;") == 3
    assert ("process(clk, rst)" in result.text) == async_reset


@pytest.mark.parametrize("strict", [False, True])
@pytest.mark.parametrize("reset,normal", [("t=d; q<=t;", "q<=t;"), ("q<=t;", "t=d; q<=t;")])
def test_reset_cannot_supply_scratch(tmp_path: Path, strict: bool, reset: str, normal: str) -> None:
    path = tmp_path / "unsafe.v"
    path.write_text(
        "module Top(input wire clk,rst,d, output reg q); reg t;\n"
        f"always @(posedge clk) if(rst) begin {reset} end else begin {normal} end\nendmodule\n",
        encoding="utf-8",
    )
    with pytest.raises(UnsupportedConstructError) as caught:
        convert_file(
            path,
            source_language="verilog",
            target_language="vhdl",
            options=ConversionOptions(strict=strict, best_effort=not strict),
        )
    assert caught.value.code == "HDLX-V2V-SEQUENTIAL-BLOCKING"
    assert caught.value.diagnostic.source_span.start.line == 2


@pytest.mark.ghdl_integration
def test_vector_ops() -> None:
    result = convert_file(
        FIXTURES / "v3_ops.v",
        source_language="verilog",
        target_language="vhdl",
        options=ConversionOptions(validate=True),
    )
    assert "shift_right(" in result.text and "shift_left(" in result.text
    assert "unsigned(a) * n" in result.text
    assert "HDLX-V2V-OPERATOR-META" in {d.code for d in result.diagnostics}


@pytest.mark.parametrize("strict", [False, True])
@pytest.mark.parametrize("rhs", ["a << n", "(a * a) >> n", "(a >> n) + a"])
def test_unsafe_operator_context(tmp_path: Path, strict: bool, rhs: str) -> None:
    path = tmp_path / "operator.v"
    path.write_text(
        "module T(input wire [3:0] a,input wire [31:0] n,output wire [3:0] y);\n"
        f"assign y={rhs};\nendmodule\n",
        encoding="utf-8",
    )
    with pytest.raises(GenerationError) as caught:
        convert_file(
            path,
            source_language="verilog",
            target_language="vhdl",
            options=ConversionOptions(strict=strict, best_effort=not strict),
        )
    assert caught.value.code == "HDLX-V2V-OPERATOR-SIZING"
    assert caught.value.diagnostic.source_span.start.line == 2
