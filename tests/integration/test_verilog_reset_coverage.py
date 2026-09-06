from pathlib import Path

import pytest

from hdl_x.diagnostics import DiagnosticSeverity
from hdl_x.pipeline import ConversionOptions, convert_file

pytestmark = [pytest.mark.slang_integration, pytest.mark.ghdl_integration]


@pytest.mark.parametrize("strict", [True, False])
@pytest.mark.parametrize("event", ["posedge clk", "posedge clk or posedge rst"])
@pytest.mark.parametrize(
    ("reset_body", "unproven"),
    [
        ("q <= 1'b0;", {"r"}),
        ("q <= 1'b0; if (enable) r <= 1'b0;", {"r"}),
        ("q <= 1'b0; case (enable) 1'b0: r <= 1'b0; default: ; endcase", {"r"}),
        ("q <= 1'b0; if (enable) r <= 1'b0; else r <= 1'b1;", set()),
        ("q <= 1'b0; case (enable) 1'b0: r <= 1'b0; default: r <= 1'b1; endcase", set()),
        ("q <= 1'b0; if (enable) r <= 1'b1; r <= 1'b0;", set()),
    ],
)
def test_reset_coverage_diagnostic_with_real_frontends(
    tmp_path: Path, strict: bool, event: str, reset_body: str, unproven: set[str]
) -> None:
    source = tmp_path / "reset_coverage.v"
    source.write_text(
        "module ResetCoverage(input wire clk, rst, enable, d, output reg q, r);\n"
        f"always @({event}) begin\n"
        f"    if (rst) begin {reset_body} end\n"
        "    else begin q <= d; r <= d; end\n"
        "end\nendmodule\n",
        encoding="utf-8",
    )
    result = convert_file(
        source,
        source_language="verilog",
        target_language="vhdl",
        options=ConversionOptions(strict=strict, best_effort=not strict, validate=True),
    )
    warnings = [
        diagnostic for diagnostic in result.diagnostics
        if diagnostic.code == "HDLX-V2V-RESET-COVERAGE"
    ]
    assert len(warnings) == bool(unproven)
    if unproven:
        warning = warnings[0]
        assert warning.severity is DiagnosticSeverity.WARNING
        assert warning.source_span == result.design.modules[0].processes[0].source_span
        assert warning.source_span.start.line == 2
        assert warning.source_span.start.column == 1
        assert "状态：r；" in warning.message
        assert warning.suggestion
    assert "r <= d;" in result.text
