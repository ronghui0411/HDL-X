from pathlib import Path

import pytest

from hdl_x.diagnostics import SemanticError, UnsupportedConstructError
from hdl_x.pipeline import ConversionOptions, convert_file

pytestmark = pytest.mark.slang_integration
FIXTURES = Path(__file__).parents[1] / "fixtures" / "verilog"


@pytest.mark.ghdl_integration
@pytest.mark.parametrize(
    "fixture",
    ["symbolic_split", "vector_math", "unsupported_mixed_signed", "unsupported_width_sizing"],
)
def test_vector_sizing_compiles(fixture: str) -> None:
    text = convert_file(
        FIXTURES / f"v3_{fixture}.v",
        source_language="verilog",
        target_language="vhdl",
        options=ConversionOptions(validate=True),
    ).text
    if fixture == "symbolic_split":
        assert "N => WIDTH - 2" in text
        assert "y(WIDTH - 1 downto 2)" in text
    else:
        assert "unsigned(a)" in text or "resize(a," in text


@pytest.mark.parametrize("strict", [True, False])
@pytest.mark.parametrize(
    ("body", "code"),
    [
        ("assign y[W-1:2]=a[W-1:2]; assign y[2:0]=a[2:0];", "MULTIPLE-DRIVER"),
        ("assign y[W-1:W-2]=a[W-1:W-2]; assign y[W-2:0]=a[W-2:0];", "MULTIPLE-DRIVER"),
        ("Half #(4) u(a,y);", "PORT-WIDTH"),
        ("Half #(.N(W+1)) u(a,y);", "PORT-WIDTH"),
    ],
)
def test_parameter_conflicts(tmp_path: Path, strict: bool, body: str, code: str) -> None:
    path = tmp_path / "conflict.v"
    path.write_text(
        "module Half #(parameter N=4)(input wire [N-1:0] a,output wire [N-1:0] y);"
        "assign y=a; endmodule\n"
        "module Top #(parameter W=4)(input wire [W-1:0] a,output wire [W-1:0] y);\n"
        + body
        + "\nendmodule\n",
        encoding="utf-8",
    )
    with pytest.raises((SemanticError, UnsupportedConstructError)) as caught:
        convert_file(
            path,
            source_language="verilog",
            target_language="vhdl",
            options=ConversionOptions(strict=strict, best_effort=not strict),
        )
    assert caught.value.code == f"HDLX-V2V-{code}"
    assert caught.value.diagnostic.source_span.start.line == 3


@pytest.mark.parametrize("strict", [True, False])
def test_sizing_exception_is_local(tmp_path: Path, strict: bool) -> None:
    source = tmp_path / "nested.v"
    source.write_text(
        "module Top(input wire signed [3:0] a,input wire [3:0] b,output wire [3:0] y,z);\n"
        "assign y=a+b;\nassign z=(a+b)*b;\nendmodule\n",
        encoding="utf-8",
    )
    with pytest.raises(UnsupportedConstructError) as caught:
        convert_file(
            source,
            source_language="verilog",
            target_language="vhdl",
            options=ConversionOptions(strict=strict, best_effort=not strict),
        )
    assert caught.value.code == "HDLX-V2V-SIGNED-SIZING"
    assert caught.value.diagnostic.source_span.start.line == 3


@pytest.mark.ghdl_integration
def test_moving_boundary(tmp_path: Path) -> None:
    path = tmp_path / "split.v"
    path.write_text(
        "module Split #(parameter W=4)(input wire [2*W-1:0] a,output wire [2*W-1:0] y);\n"
        "assign y[2*W-1:W]=a[2*W-1:W]; assign y[W-1:0]=a[W-1:0];\nendmodule\n",
        encoding="utf-8",
    )
    text = convert_file(
        path,
        source_language="verilog",
        target_language="vhdl",
        options=ConversionOptions(validate=True),
    ).text
    assert "y(2 * W - 1 downto W)" in text
    assert "y(W - 1 downto 0)" in text
