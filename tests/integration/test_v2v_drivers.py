from pathlib import Path

import pytest

from hdl_x.diagnostics import FrontendError, SemanticError
from hdl_x.pipeline import ConversionOptions, convert_file

pytestmark = pytest.mark.slang_integration
FIXTURES = Path(__file__).parents[1] / "fixtures" / "verilog"


@pytest.mark.ghdl_integration
@pytest.mark.parametrize("fixture", ["slices", "loop"])
def test_driver_profiles_compile(fixture: str) -> None:
    result = convert_file(
        FIXTURES / f"v3_driver_{fixture}.v",
        source_language="verilog",
        target_language="vhdl",
        options=ConversionOptions(validate=True),
    )
    assert "entity work." in result.text
    if fixture == "loop":
        assert "y(i) <= not local_bit;" in result.text
    else:
        assert "y => y(3 downto 2)" in result.text


CHILD = """module Buf1(input wire a, output wire y);
assign y = a;
endmodule
module Top(input wire [3:0] a, output wire [3:0] y);
"""
LOOP = "genvar i; generate for (i=0; i<4; i=i+1) begin : g "
END = " end endgenerate"


@pytest.mark.parametrize("strict", [True, False])
@pytest.mark.parametrize(
    ("body", "code"),
    [
        ("Buf1 u(.y(y[0]), .a(a[0])); Buf1 v(a[1], y[0]);", "MULTIPLE-DRIVER"),
        ("Buf1 u(a[0], y[1]); assign y[2:0] = a[2:0];", "MULTIPLE-DRIVER"),
        ("assign y = a; Buf1 u(.a(a[1]), .y(y[1]));", "MULTIPLE-DRIVER"),
        ("assign y[3:1] = a[3:1]; assign y[1:0] = a[1:0];", "MULTIPLE-DRIVER"),
        (LOOP + "assign y[0] = a[i];" + END, "GENERATE-DRIVER"),
        (LOOP + "assign y = a;" + END, "GENERATE-DRIVER"),
        (LOOP + "Buf1 u(a[i], y[0]);" + END, "GENERATE-DRIVER"),
        (LOOP + "assign y[i] = a[i];" + END + " assign y[0] = a[1];", "MULTIPLE-DRIVER"),
        (
            "genvar j; " + LOOP + "for (j=0;j<2;j=j+1) begin : h assign y[i] = a[j]; end" + END,
            "GENERATE-DRIVER",
        ),
    ],
)
def test_unsafe_drivers_fail(tmp_path: Path, body: str, code: str, strict: bool) -> None:
    source = tmp_path / "drivers.v"
    source.write_text(CHILD + body + "\nendmodule\n", encoding="utf-8")
    with pytest.raises(SemanticError) as error:
        convert_file(
            source,
            source_language="verilog",
            target_language="vhdl",
            options=ConversionOptions(strict=strict, best_effort=not strict),
        )
    assert error.value.code == f"HDLX-V2V-{code}"
    assert error.value.diagnostic.source_span.start.line == 5
    assert "'y'" in error.value.diagnostic.message


@pytest.mark.parametrize("strict", [True, False])
@pytest.mark.parametrize(
    ("source", "code"),
    [
        (
            "module Dual(input wire a, output wire x, y); assign x=a; assign y=a; endmodule\n"
            "module Top(input wire a, output wire y); Dual u(a,y,y); endmodule",
            "MULTIPLE-DRIVER",
        ),
        ("module Top(input wire a, inout wire y); assign y=a; endmodule", "PORT-DRIVER"),
        (
            "module Top(input wire a,b, output wire y); assign a=b; assign y=a; endmodule",
            "MULTIPLE-DRIVER",
        ),
        (
            "module Top #(parameter P=1)(input wire a, output wire [3:0] y); "
            "assign y[P]=a; assign y[0]=a; endmodule",
            "MULTIPLE-DRIVER",
        ),
        (
            "module Top(input wire clk, d, output reg [3:0] y); "
            "always @(posedge clk) y[1] <= d; always @(posedge clk) y[1] <= ~d; endmodule",
            "MULTIPLE-DRIVER",
        ),
        (
            "module Top(input wire a,b, output reg [1:0] y); "
            "always @* y[0]=a; always @* y[1]=b; endmodule",
            "MULTIPLE-DRIVER",
        ),
        (CHILD + LOOP + "assign y[i%2] = a[i];" + END + "\nendmodule", "GENERATE-DRIVER"),
    ],
)
def test_unproven_or_conflicting_writes(
    tmp_path: Path, source: str, code: str, strict: bool
) -> None:
    path = tmp_path / "unsafe.v"
    path.write_text(source + "\n", encoding="utf-8")
    with pytest.raises(SemanticError) as caught:
        convert_file(
            path,
            source_language="verilog",
            target_language="vhdl",
            options=ConversionOptions(strict=strict, best_effort=not strict),
        )
    assert caught.value.code == f"HDLX-V2V-{code}"
    assert caught.value.diagnostic.source_span.start.column > 0


@pytest.mark.parametrize("strict", [True, False])
def test_shadowed_genvar_is_not_a_constant_index(tmp_path: Path, strict: bool) -> None:
    source = tmp_path / "shadow.v"
    source.write_text(
        CHILD + LOOP + "if (1) begin : inner wire i; assign i=a[0]; "
        "assign y[i]=a[1]; end" + END + "\nendmodule\n",
        encoding="utf-8",
    )
    with pytest.raises(FrontendError) as caught:
        convert_file(
            source,
            source_language="verilog",
            target_language="vhdl",
            options=ConversionOptions(strict=strict, best_effort=not strict),
        )
    assert caught.value.code == "HDLX-V2V-SYNTAX"
    assert "ConstEvalNonConstVariable" in caught.value.diagnostic.message
    assert caught.value.diagnostic.source_span.start.line == 5


@pytest.mark.ghdl_integration
@pytest.mark.parametrize(
    "source",
    [
        CHILD + "Buf1 u(a[0],y[0]); Buf1 v(.y(y[1]),.a(a[0])); assign y[3:2]=a[3:2];\nendmodule",
        CHILD + LOOP + "Buf1 u(a[i],y[i]);" + END + "\nendmodule",
        CHILD + LOOP.replace("i<4", "i<1") + "assign y=a;" + END + "\nendmodule",
        "module Top(input wire clk, d, output reg [1:0] y); "
        "always @(posedge clk) y[0] <= d; always @(posedge clk) y[1] <= ~d; endmodule",
        "module Top(input wire [0:3] a, output wire [0:3] y); "
        "assign y[0:1]=a[0:1]; assign y[2:3]=a[2:3]; endmodule",
        "module Top(input wire [3:0] a, output wire [3:0] y); genvar i; generate "
        "for(i=0;i<2;i=i+1) begin : g assign y[i]=a[i]; end endgenerate "
        "assign y[3:2]=a[3:2]; endmodule",
    ],
)
def test_independent_drivers_compile(tmp_path: Path, source: str) -> None:
    path = tmp_path / "independent.v"
    path.write_text(source + "\n", encoding="utf-8")
    result = convert_file(
        path,
        source_language="verilog",
        target_language="vhdl",
        options=ConversionOptions(validate=True),
    )
    assert "entity Top is" in result.text
