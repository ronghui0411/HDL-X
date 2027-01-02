from pathlib import Path

import pytest

from hdl_x.diagnostics import UnsupportedConstructError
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
