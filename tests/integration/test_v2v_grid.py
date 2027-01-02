from pathlib import Path

import pytest

from hdl_x.diagnostics import SemanticError
from hdl_x.pipeline import ConversionOptions, convert_file

pytestmark = pytest.mark.slang_integration
FIXTURES = Path(__file__).parents[1] / "fixtures" / "verilog"


@pytest.mark.ghdl_integration
@pytest.mark.parametrize(
    "fixture", ["mixed_tree", "grid", "unsupported_product_signed", "unsupported_product_sizing"]
)
def test_tree_or_grid(fixture: str) -> None:
    result = convert_file(
        FIXTURES / f"v3_{fixture}.v",
        source_language="verilog",
        target_language="vhdl",
        options=ConversionOptions(validate=True),
    )
    if fixture == "grid":
        assert result.text.count("end generate") == 2
        assert "4 * i + 2 * j" in result.text
    else:
        assert " * " in result.text and "resize(" in result.text
        assert "HDLX-V2V-OPERATOR-META" in {d.code for d in result.diagnostics}


@pytest.mark.parametrize("strict", [False, True])
@pytest.mark.parametrize("target", ["3*i+2*j+1:3*i+2*j", "4*i+j+1:4*i+j", "i+j", "i*j"])
def test_colliding_grid(tmp_path: Path, strict: bool, target: str) -> None:
    path = tmp_path / "bad.v"
    value = "a[1:0]" if ":" in target else "a[0]"
    path.write_text(
        "module T(input wire [7:0] a,output wire [7:0] y); genvar i,j; generate\n"
        "for(i=0;i<2;i=i+1) begin : rows_g for(j=0;j<2;j=j+1) begin : lanes\n"
        f"assign y[{target}]={value};\nend end endgenerate endmodule\n",
        encoding="utf-8",
    )
    with pytest.raises(SemanticError) as caught:
        convert_file(
            path,
            source_language="verilog",
            target_language="vhdl",
            options=ConversionOptions(strict=strict, best_effort=not strict),
        )
    assert caught.value.code == "HDLX-V2V-GENERATE-DRIVER"
    assert caught.value.diagnostic.source_span.start.line == 3


@pytest.mark.ghdl_integration
@pytest.mark.parametrize("rhs", ["(a * a) + a", "(a >> 1) + a", "(a+b)*b"])
@pytest.mark.parametrize("strict", [False, True])
def test_new_arithmetic(tmp_path: Path, rhs: str, strict: bool) -> None:
    path = tmp_path / "tree.v"
    path.write_text(
        "module T(input wire signed [3:0] a,input wire [3:0] b,output wire [3:0] y);\n"
        f"assign y={rhs};\nendmodule\n",
        encoding="utf-8",
    )
    result = convert_file(
        path,
        source_language="verilog",
        target_language="vhdl",
        options=ConversionOptions(validate=True, strict=strict, best_effort=not strict),
    )
    assert "resize(" in result.text and "y'length" in result.text
    assert "HDLX-V2V-OPERATOR-META" in {d.code for d in result.diagnostics}


@pytest.mark.ghdl_integration
@pytest.mark.parametrize("target", ["i*W+j", "W*i+j", "i*W+W-1:i*W"])
def test_parametric_stride(tmp_path: Path, target: str) -> None:
    path = tmp_path / "stride.v"
    inner = "for(j=0;j<W;j=j+1) begin : cols" if ":" not in target else ""
    path.write_text(
        "module T #(parameter W=3)(input wire [2*W-1:0] a,output wire [2*W-1:0] y);"
        "genvar i,j; generate for(i=0;i<2;i=i+1) begin : rows_g\n"
        f"{inner}\nassign y[{target}]=a[{target}];\n"
        + ("end\n" if inner else "")
        + "end endgenerate endmodule\n",
        encoding="utf-8",
    )
    result = convert_file(
        path,
        source_language="verilog",
        target_language="vhdl",
        options=ConversionOptions(validate=True),
    )
    assert "for i in" in result.text
    assert result.text.count("end generate") == 1 + bool(inner)


@pytest.mark.parametrize("strict", [False, True])
@pytest.mark.parametrize("step", ["W-1", "3"])
def test_stride_cannot_rely_on_defaults(tmp_path: Path, strict: bool, step: str) -> None:
    path = tmp_path / "bad_stride.v"
    path.write_text(
        "module T #(parameter W=3)(input wire a,output wire [2*W-1:0] y); genvar i,j;\n"
        "generate for(i=0;i<2;i=i+1) begin : rows_g for(j=0;j<W;j=j+1) begin : cols\n"
        f"assign y[i*({step})+j]=a;\nend end endgenerate endmodule\n",
        encoding="utf-8",
    )
    with pytest.raises(SemanticError) as caught:
        convert_file(
            path,
            source_language="verilog",
            target_language="vhdl",
            options=ConversionOptions(strict=strict, best_effort=not strict),
        )
    assert caught.value.code == "HDLX-V2V-GENERATE-DRIVER"
    assert caught.value.diagnostic.source_span.start.line == 3
