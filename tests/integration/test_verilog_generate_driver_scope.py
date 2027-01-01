from pathlib import Path

import pytest

from hdl_x.diagnostics import SemanticError
from hdl_x.generator import VhdlLowering
from hdl_x.pipeline import ConversionOptions, convert_file

pytestmark = pytest.mark.slang_integration
FIXTURES = Path(__file__).parents[1] / "fixtures" / "verilog"


@pytest.mark.ghdl_integration
@pytest.mark.parametrize("strict", [True, False])
@pytest.mark.parametrize("fixture", ["sibling", "shadow"])
def test_generate_local_names_have_distinct_drivers(fixture: str, strict: bool) -> None:
    result = convert_file(
        FIXTURES / f"v3_generate_{fixture}_scope.v",
        source_language="verilog", target_language="vhdl",
        options=ConversionOptions(strict=strict, best_effort=not strict, validate=True),
    )
    assert result.diagnostics == ()
    names = VhdlLowering().lower(result.design).name_mappings
    if fixture == "sibling":
        assert names["V3SiblingScope.g_left.value"] == "value"
        assert names["V3SiblingScope.g_right.value"] == "value"
        assert result.text.count("signal value : std_logic;") == 2
    else:
        assert names["V3ShadowScope.value"] == "value"
        assert names["V3ShadowScope.g_inner.value"] == "value_2"
        assert "z <= value_2;" in result.text


@pytest.mark.parametrize("strict", [True, False])
@pytest.mark.parametrize(
    ("fixture", "line", "target"),
    [("shared_driver", 12, "value"), ("local_multiple_driver", 9, "g_inner.value")],
)
def test_generate_actual_multiple_drivers_still_fail(
    fixture: str, line: int, target: str, strict: bool
) -> None:
    with pytest.raises(SemanticError) as caught:
        convert_file(
            FIXTURES / f"v3_generate_{fixture}.v",
            source_language="verilog", target_language="vhdl",
            options=ConversionOptions(strict=strict, best_effort=not strict),
        )
    assert caught.value.code == "HDLX-V2V-MULTIPLE-DRIVER"
    span = caught.value.diagnostic.source_span
    assert span is not None
    assert span.start.line == line
    assert span.start.column == 16
    assert f"signal '{target}'" in caught.value.diagnostic.message
