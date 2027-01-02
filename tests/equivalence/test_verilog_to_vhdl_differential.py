"""真实 Icarus 与 GHDL 的 Verilog-2001 到 VHDL-2008 差分仿真。"""

from __future__ import annotations

from pathlib import Path
from random import Random

import pytest

from hdl_x.pipeline import ConversionOptions, convert_file
from hdl_x.verification import (
    DifferentialSimulationCase,
    detect_verification_toolchain,
    run_differential_simulation,
)

pytestmark = [
    pytest.mark.slang_integration,
    pytest.mark.verilog_to_vhdl_equivalence,
]

FIXTURES = Path(__file__).parents[1] / "fixtures" / "verilog"
TOOLS = detect_verification_toolchain()


_COMBINATIONAL_VHDL_TB = """library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity tb_v2v is end entity;
architecture sim of tb_v2v is
    signal a : std_logic := '0';
    signal b : std_logic := '0';
    signal enable : std_logic := '0';
    signal opcode : unsigned(1 downto 0) := (others => '0');
    signal y : std_logic;
begin
    dut : entity work.V3CombCase
        port map (a => a, b => b, enable => enable, opcode => opcode, y => y);

    stimulus : process
    begin
        for i in 0 to 15 loop
            if ((i / 8) mod 2) = 0 then enable <= '0'; else enable <= '1'; end if;
            if ((i / 4) mod 2) = 0 then a <= '0'; else a <= '1'; end if;
            if ((i / 2) mod 2) = 0 then b <= '0'; else b <= '1'; end if;
            opcode <= to_unsigned(i mod 4, opcode'length);
            wait for 1 ns;
            report "HDLX-TRACE " & integer'image(i) & " " & std_logic'image(y);
        end loop;
        wait;
    end process;
end architecture;
"""

_COMBINATIONAL_VERILOG_TB = """module tb_v2v;
    reg a;
    reg b;
    reg enable;
    reg [1:0] opcode;
    wire y;
    integer i;

    V3CombCase dut (.a(a), .b(b), .enable(enable), .opcode(opcode), .y(y));

    initial begin
        a = 0;
        b = 0;
        enable = 0;
        opcode = 0;
        for (i = 0; i < 16; i = i + 1) begin
            enable = (i / 8) % 2;
            a = (i / 4) % 2;
            b = (i / 2) % 2;
            opcode = i % 4;
            #1;
            $display("HDLX-TRACE %0d '%b'", i, y);
        end
        $finish;
    end
endmodule
"""

_RESET_VHDL_TB = """library ieee;
use ieee.std_logic_1164.all;

entity tb_v2v is end entity;
architecture sim of tb_v2v is
    signal clk : std_logic := '0';
    signal rst_n : std_logic := '1';
    signal rst : std_logic := '0';
    signal enable : std_logic := '0';
    signal d : std_logic := '0';
    signal q_async : std_logic;
    signal q_sync : std_logic;
begin
    async_dut : entity work.V3AsyncReset
        port map (clk => clk, rst_n => rst_n, enable => enable, d => d, q => q_async);
    sync_dut : entity work.V3SyncReset
        port map (clk => clk, rst => rst, d => d, q => q_sync);

    stimulus : process
    begin
        wait for 1 ns;
        rst_n <= '0';
        wait for 1 ns;
        report "HDLX-TRACE async-reset " & std_logic'image(q_async);

        rst_n <= '1';
        enable <= '1';
        d <= '1';
        wait for 1 ns;
        clk <= '1';
        wait for 1 ns;
        report "HDLX-TRACE async-load " & std_logic'image(q_async);

        enable <= '0';
        d <= '0';
        clk <= '0';
        wait for 1 ns;
        clk <= '1';
        wait for 1 ns;
        report "HDLX-TRACE async-hold " & std_logic'image(q_async);

        rst <= '1';
        wait for 1 ns;
        clk <= '0';
        wait for 1 ns;
        report "HDLX-TRACE sync-reset " & std_logic'image(q_sync);

        rst <= '0';
        d <= '1';
        wait for 1 ns;
        clk <= '1';
        wait for 1 ns;
        clk <= '0';
        wait for 1 ns;
        report "HDLX-TRACE sync-load " & std_logic'image(q_sync);
        wait;
    end process;
end architecture;
"""

_RESET_VERILOG_TB = """module tb_v2v;
    reg clk;
    reg rst_n;
    reg rst;
    reg enable;
    reg d;
    wire q_async;
    wire q_sync;

    V3AsyncReset async_dut (
        .clk(clk), .rst_n(rst_n), .enable(enable), .d(d), .q(q_async)
    );
    V3SyncReset sync_dut (.clk(clk), .rst(rst), .d(d), .q(q_sync));

    initial begin
        clk = 0;
        rst_n = 1;
        rst = 0;
        enable = 0;
        d = 0;

        #1;
        rst_n = 0;
        #1;
        $display("HDLX-TRACE async-reset '%b'", q_async);

        rst_n = 1;
        enable = 1;
        d = 1;
        #1;
        clk = 1;
        #1;
        $display("HDLX-TRACE async-load '%b'", q_async);

        enable = 0;
        d = 0;
        clk = 0;
        #1;
        clk = 1;
        #1;
        $display("HDLX-TRACE async-hold '%b'", q_async);

        rst = 1;
        #1;
        clk = 0;
        #1;
        $display("HDLX-TRACE sync-reset '%b'", q_sync);

        rst = 0;
        d = 1;
        #1;
        clk = 1;
        #1;
        clk = 0;
        #1;
        $display("HDLX-TRACE sync-load '%b'", q_sync);
        $finish;
    end
endmodule
"""

_SIGNED_VHDL_TB = """library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity tb_v2v is end entity;
architecture sim of tb_v2v is
    signal a : signed(3 downto 0) := (others => '0');
    signal b : signed(3 downto 0) := (others => '0');
    signal y : signed(3 downto 0);
begin
    dut : entity work.V3SignedParameter
        generic map (WIDTH => 4)
        port map (a => a, b => b, y => y);

    stimulus : process
    begin
        for i in 0 to 15 loop
            a <= to_signed(i - 8, a'length);
            b <= to_signed(((i * 5) mod 16) - 8, b'length);
            wait for 1 ns;
            report "HDLX-TRACE " & integer'image(to_integer(a)) & " " &
                integer'image(to_integer(b)) & " " & integer'image(to_integer(y));
        end loop;
        wait;
    end process;
end architecture;
"""

_SIGNED_VERILOG_TB = """module tb_v2v;
    reg signed [3:0] a;
    reg signed [3:0] b;
    wire signed [3:0] y;
    integer i;

    V3SignedParameter #(.WIDTH(4)) dut (.a(a), .b(b), .y(y));

    initial begin
        a = 0;
        b = 0;
        for (i = 0; i < 16; i = i + 1) begin
            a = i - 8;
            b = ((i * 5) % 16) - 8;
            #1;
            $display("HDLX-TRACE %0d %0d %0d", a, b, y);
        end
        $finish;
    end
endmodule
"""

_HIERARCHY_VHDL_TB = """library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity tb_v2v is end entity;
architecture sim of tb_v2v is
    signal a : unsigned(3 downto 0) := (others => '0');
    signal y : unsigned(3 downto 0);
begin
    dut : entity work.V3Hierarchy
        generic map (WIDTH => 4)
        port map (a => a, y => y);

    stimulus : process
    begin
        for i in 0 to 15 loop
            a <= to_unsigned(i, a'length);
            wait for 1 ns;
            report "HDLX-TRACE " & integer'image(i) & " " & integer'image(to_integer(y));
        end loop;
        wait;
    end process;
end architecture;
"""

_HIERARCHY_VERILOG_TB = """module tb_v2v;
    reg [3:0] a;
    wire [3:0] y;
    integer i;

    V3Hierarchy #(.WIDTH(4)) dut (.a(a), .y(y));

    initial begin
        a = 0;
        for (i = 0; i < 16; i = i + 1) begin
            a = i;
            #1;
            $display("HDLX-TRACE %0d %0d", i, y);
        end
        $finish;
    end
endmodule
"""

_FOR_GENERATE_VHDL_TB = """library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity tb_v2v is end entity;
architecture sim of tb_v2v is
    signal a : unsigned(3 downto 0) := (others => '0');
    signal y : unsigned(3 downto 0);
begin
    dut : entity work.V3Generate
        generic map (WIDTH => 4)
        port map (a => a, y => y);

    stimulus : process
    begin
        for i in 0 to 15 loop
            a <= to_unsigned(i, a'length);
            wait for 1 ns;
            report "HDLX-TRACE " & integer'image(i) & " " & integer'image(to_integer(y));
        end loop;
        wait;
    end process;
end architecture;
"""

_FOR_GENERATE_VERILOG_TB = """module tb_v2v;
    reg [3:0] a;
    wire [3:0] y;
    integer i;

    V3Generate #(.WIDTH(4)) dut (.a(a), .y(y));

    initial begin
        a = 0;
        for (i = 0; i < 16; i = i + 1) begin
            a = i;
            #1;
            $display("HDLX-TRACE %0d %0d", i, y);
        end
        $finish;
    end
endmodule
"""

_IF_GENERATE_VHDL_TB = """library ieee;
use ieee.std_logic_1164.all;

entity tb_v2v is end entity;
architecture sim of tb_v2v is
    signal a : std_logic := '0';
    signal y : std_logic;
begin
    dut : entity work.V3IfGenerate
        generic map (ENABLE => 1)
        port map (a => a, y => y);

    stimulus : process
    begin
        for i in 0 to 7 loop
            if (i mod 2) = 0 then a <= '0'; else a <= '1'; end if;
            wait for 1 ns;
            report "HDLX-TRACE " & integer'image(i) & " " & std_logic'image(y);
        end loop;
        wait;
    end process;
end architecture;
"""

_IF_GENERATE_VERILOG_TB = """module tb_v2v;
    reg a;
    wire y;
    integer i;

    V3IfGenerate #(.ENABLE(1)) dut (.a(a), .y(y));

    initial begin
        a = 0;
        for (i = 0; i < 8; i = i + 1) begin
            a = i % 2;
            #1;
            $display("HDLX-TRACE %0d '%b'", i, y);
        end
        $finish;
    end
endmodule
"""

_INTEGER_VHDL_TB = """library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity tb_v2v is end entity;
architecture sim of tb_v2v is
    signal clk : std_logic := '0';
    signal rst : std_logic := '1';
    signal count : signed(31 downto 0);
begin
    dut : entity work.V3IntegerCounter
        port map (clk => clk, rst => rst, count => count);

    stimulus : process
    begin
        wait for 1 ns;
        clk <= '1';
        wait for 1 ns;
        report "HDLX-TRACE reset " & integer'image(to_integer(count));
        rst <= '0';
        for i in 1 to 4 loop
            clk <= '0';
            wait for 1 ns;
            clk <= '1';
            wait for 1 ns;
            report "HDLX-TRACE count " & integer'image(to_integer(count));
        end loop;
        wait;
    end process;
end architecture;
"""

_INTEGER_VERILOG_TB = """module tb_v2v;
    reg clk;
    reg rst;
    wire signed [31:0] count;
    integer i;

    V3IntegerCounter dut (.clk(clk), .rst(rst), .count(count));

    initial begin
        clk = 0;
        rst = 1;
        #1;
        clk = 1;
        #1;
        $display("HDLX-TRACE reset %0d", count);
        rst = 0;
        for (i = 1; i <= 4; i = i + 1) begin
            clk = 0;
            #1;
            clk = 1;
            #1;
            $display("HDLX-TRACE count %0d", count);
        end
        $finish;
    end
endmodule
"""

_SCOPE_VHDL_TB = """library ieee;
use ieee.std_logic_1164.all;
entity tb_v2v is end entity;
architecture sim of tb_v2v is
    signal a, b : std_logic := '0';
    signal y, z : std_logic;
begin
    dut : entity work.V3SiblingScope port map (a => a, b => b, y => y, z => z);
    stimulus : process
    begin
        for i in 0 to 3 loop
            if (i mod 2) = 0 then a <= '0'; else a <= '1'; end if;
            if (i / 2) = 0 then b <= '0'; else b <= '1'; end if;
            wait for 1 ns;
            assert y = a and z = b severity failure;
            report "HDLX-TRACE " & integer'image(i) & " " &
                std_logic'image(y) & " " & std_logic'image(z);
        end loop;
        wait;
    end process;
end architecture;
"""

_SCOPE_VERILOG_TB = """module tb_v2v;
    reg a, b;
    wire y, z;
    integer i;
    V3SiblingScope dut (.a(a), .b(b), .y(y), .z(z));
    initial begin
        for (i = 0; i < 4; i = i + 1) begin
            a = i % 2;
            b = i / 2;
            #1;
            $display("HDLX-TRACE %0d '%b' '%b'", i, y, z);
        end
        $finish;
    end
endmodule
"""

_MATH_VHDL_TB = """library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
entity tb_v2v is end entity;
architecture sim of tb_v2v is
    signal a : signed(3 downto 0);
    signal b : unsigned(2 downto 0);
    signal sum, ext : unsigned(5 downto 0);
    signal diff, cut : signed(1 downto 0);
    signal twice : signed(5 downto 0);
begin
    dut : entity work.VectorMath port map (a, b, sum, diff, ext, cut, twice);
    process
    begin
        for i in 0 to 127 loop
            a <= to_signed(i / 8 - 8, 4);
            b <= to_unsigned(i mod 8, 3);
            wait for 1 ns;
            report "HDLX-TRACE " & integer'image(i) & " " & to_string(sum) & " " &
                to_string(diff) & " " & to_string(ext) & " " & to_string(cut) &
                " " & to_string(twice);
        end loop;
        wait;
    end process;
end architecture;
"""

_MATH_VERILOG_TB = """module tb_v2v;
    reg signed [3:0] a;
    reg [2:0] b;
    wire [5:0] sum, ext;
    wire signed [1:0] diff, cut;
    wire signed [5:0] twice;
    integer i;
    VectorMath dut(a, b, sum, diff, ext, cut, twice);
    initial begin
        for (i=0; i<128; i=i+1) begin
            a = i / 8 - 8;
            b = i % 8;
            #1;
            $display("HDLX-TRACE %0d %b %b %b %b %b", i, sum, diff, ext, cut, twice);
        end
        $finish;
    end
endmodule
"""


def _random_benches(
    *, clocked: bool, extended: bool = False, grid: bool = False, math_unit: str = "NestedMath"
) -> tuple[str, str, int]:
    rng = Random(0xAD03)
    words = [0, 65535, 0x8080, 0x7FFF] + [rng.getrandbits(16) for _ in range(256)]
    data = ", ".join(f'x"{word:04X}"' for word in words)
    init = "\n".join(f"words[{i}] = 16'h{word:04x};" for i, word in enumerate(words))
    if grid:
        declarations = "signal y : unsigned(15 downto 0);"
        dut = "Grid generic map(ROWS => 4) port map(x, y)"
        verilog = """wire [15:0] y;
    Grid #(.ROWS(4)) dut(x, y);"""
        outputs = ["y"]
    elif extended and clocked:
        declarations = """signal clk : std_logic := '0';
    signal q, previous : unsigned(7 downto 0);"""
        dut = ("PathOrder port map(clk, not x(15), x(14), x(13 downto 12), "
               "x(7 downto 0), q, previous)")
        verilog = """reg clk;
    wire [7:0] q, previous;
    PathOrder dut(clk, ~x[15], x[14], x[13:12], x[7:0], q, previous);"""
        outputs = ["q", "previous"]
    elif extended:
        declarations = """signal product : signed(10 downto 0);
    signal low, unsigned_r : unsigned(3 downto 0);
    signal lsh : unsigned(7 downto 0);
    signal logical_r : unsigned(2 downto 0);
    signal arith_r : signed(2 downto 0);
    signal lt, ge, eq : std_logic;"""
        dut = ("Ops port map(signed(x(12 downto 8)), signed(x(7 downto 4)), x(3 downto 0), "
               "product, low, lsh, logical_r, arith_r, unsigned_r, lt, ge, eq)")
        verilog = """wire signed [10:0] product;
    wire [3:0] low, unsigned_r;
    wire [7:0] lsh;
    wire [2:0] logical_r;
    wire signed [2:0] arith_r;
    wire lt, ge, eq;
    Ops dut(x[12:8], x[7:4], x[3:0], product, low, lsh, logical_r, arith_r,
            unsigned_r, lt, ge, eq);"""
        outputs = ["product", "low", "lsh", "logical_r", "arith_r", "unsigned_r", "lt", "ge", "eq"]
    elif clocked:
        declarations = """signal clk : std_logic := '0';
    signal first, last, previous : unsigned(7 downto 0);"""
        dut = "Ordered port map(clk, x(15 downto 8), x(7 downto 0), first, last, previous)"
        verilog = """reg clk;
    wire [7:0] first, last, previous;
    Ordered dut(clk, x[15:8], x[7:0], first, last, previous);"""
        outputs = ["first", "last", "previous"]
    else:
        declarations = """signal wide, staged : unsigned(8 downto 0);
    signal cut : unsigned(2 downto 0);
    signal negative : signed(8 downto 0);"""
        dut = (f"{math_unit} port map(signed(x(13 downto 9)), signed(x(8 downto 4)), "
               "x(3 downto 0), wide, cut, negative, staged)")
        verilog = f"""wire [8:0] wide, staged;
    wire [2:0] cut;
    wire signed [8:0] negative;
    {math_unit} dut(x[13:9], x[8:4], x[3:0], wide, cut, negative, staged);"""
        outputs = ["wide", "cut", "negative", "staged"]
    report = ' & " " & '.join(f"to_string({name})" for name in outputs)
    if extended and not clocked:
        for flag in ("lt", "ge", "eq"):
            report = report.replace(f"to_string({flag})", f"std_logic'image({flag})")
    pulse = "clk <= '1'; wait for 1 ns; clk <= '0'; wait for 1 ns;" if clocked else ""
    verilog_pulse = "clk=1; #1; clk=0; #1;" if clocked else ""
    if extended and clocked:
        # 复位有效时不产生时钟，确保真正验证异步复位。
        pulse = f"if x(15) = '1' then {pulse} end if;"
        verilog_pulse = f"if (x[15]) begin {verilog_pulse} end"
    start = int(clocked)
    formats = " %b" * len(outputs)
    if extended and not clocked:
        formats = " %b" * 6 + " '%b'" * 3
    vhdl = f"""library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
entity tb_v2v is end entity;
architecture sim of tb_v2v is
    type samples is array (0 to {len(words)-1}) of unsigned(15 downto 0);
    constant words : samples := ({data});
    signal x : unsigned(15 downto 0);
    {declarations}
begin
    dut : entity work.{dut};
    process
    begin
        for i in words'range loop
            x <= words(i); wait for 1 ns;
            {pulse}
            if i >= {start} then
                report "HDLX-TRACE " & integer'image(i) & " " & {report};
            end if;
        end loop;
        wait;
    end process;
end architecture;
"""
    reference = f"""module tb_v2v;
    integer i;
    reg [15:0] x, words[0:{len(words)-1}];
    {verilog}
    initial begin
        {init}
        {"clk=0;" if clocked else ""}
        for (i=0; i<{len(words)}; i=i+1) begin
            x=words[i]; #1;
            {verilog_pulse}
            if (i >= {start})
                $display("HDLX-TRACE %0d{formats}", i, {", ".join(outputs)});
        end
        $finish;
    end
endmodule
"""
    return vhdl, reference, len(words) - start


@pytest.mark.parametrize(
    ("fixture_name", "vhdl_testbench", "verilog_testbench", "trace_count"),
    [
        pytest.param("v3_nested_math.v", *_random_benches(clocked=False), id="random-add-tree"),
        pytest.param(
            "v3_mixed_tree.v",
            *_random_benches(clocked=False, math_unit="MixedTree"),
            id="random-mixed-tree",
        ),
        pytest.param("v3_grid.v", *_random_benches(clocked=False, grid=True), id="random-grid"),
        pytest.param("v3_ordered.v", *_random_benches(clocked=True), id="random-order"),
        pytest.param("v3_ops.v", *_random_benches(clocked=False, extended=True), id="random-ops"),
        pytest.param("v3_path_order.v", *_random_benches(clocked=True, extended=True),
                     id="random-path-order"),
        pytest.param(
            "v3_vector_math.v", _MATH_VHDL_TB, _MATH_VERILOG_TB, 128,
            id="mixed-extension-low-bit-truncation",
        ),
        pytest.param(
            "v3_symbolic_split.v",
            _HIERARCHY_VHDL_TB.replace("V3Hierarchy", "SymbolicSplit"),
            _HIERARCHY_VERILOG_TB.replace("V3Hierarchy", "SymbolicSplit"),
            16,
            id="overridden-symbolic-slices",
        ),
        pytest.param(
            "v3_comb_case.v",
            _COMBINATIONAL_VHDL_TB,
            _COMBINATIONAL_VERILOG_TB,
            16,
            id="combinational-if-case",
        ),
        pytest.param(
            "v3_resets.v",
            _RESET_VHDL_TB,
            _RESET_VERILOG_TB,
            5,
            id="clock-reset-enable",
        ),
        pytest.param(
            "v3_signed_parameter.v",
            _SIGNED_VHDL_TB,
            _SIGNED_VERILOG_TB,
            16,
            id="signed-arithmetic-parameter",
        ),
        pytest.param(
            "v3_hierarchy.v",
            _HIERARCHY_VHDL_TB,
            _HIERARCHY_VERILOG_TB,
            16,
            id="named-positional-instances",
        ),
        pytest.param(
            "v3_driver_slices.v",
            _FOR_GENERATE_VHDL_TB.replace("V3Generate", "SplitBus"),
            _FOR_GENERATE_VERILOG_TB.replace("V3Generate", "SplitBus"),
            16,
            id="instance-and-disjoint-slices",
        ),
        pytest.param(
            "v3_driver_loop.v",
            _FOR_GENERATE_VHDL_TB.replace("V3Generate", "LoopBus"),
            _FOR_GENERATE_VERILOG_TB.replace("V3Generate", "LoopBus"),
            16,
            id="descending-generate-instance",
        ),
        pytest.param(
            "v3_generate_for.v",
            _FOR_GENERATE_VHDL_TB,
            _FOR_GENERATE_VERILOG_TB,
            16,
            id="for-generate-local-signal",
        ),
        pytest.param(
            "v3_generate_if.v",
            _IF_GENERATE_VHDL_TB,
            _IF_GENERATE_VERILOG_TB,
            8,
            id="if-generate",
        ),
        pytest.param(
            "v3_generate_sibling_scope.v",
            _SCOPE_VHDL_TB,
            _SCOPE_VERILOG_TB,
            4,
            id="generate-sibling-scope",
        ),
        pytest.param(
            "v3_generate_shadow_scope.v",
            _SCOPE_VHDL_TB.replace("V3SiblingScope", "V3ShadowScope"),
            _SCOPE_VERILOG_TB.replace("V3SiblingScope", "V3ShadowScope"),
            4,
            id="generate-shadow-scope",
        ),
        pytest.param(
            "v3_integer_counter.v",
            _INTEGER_VHDL_TB,
            _INTEGER_VERILOG_TB,
            5,
            id="integer-register",
        ),
    ],
)
def test_verilog_to_vhdl_trace_matches(
    fixture_name: str,
    vhdl_testbench: str,
    verilog_testbench: str,
    trace_count: int,
    tmp_path: Path,
) -> None:
    _require_differential_tools()
    source = FIXTURES / fixture_name
    generated = tmp_path / f"{source.stem}.vhd"
    generated.write_text(
        convert_file(
            source,
            source_language="verilog",
            target_language="vhdl",
            options=ConversionOptions(strict=True, validate=True),
        ).text,
        encoding="utf-8",
        newline="\n",
    )
    vhdl_tb = tmp_path / "tb_v2v.vhd"
    verilog_tb = tmp_path / "tb_v2v.v"
    vhdl_tb.write_text(vhdl_testbench, encoding="utf-8", newline="\n")
    verilog_tb.write_text(verilog_testbench, encoding="utf-8", newline="\n")

    result = run_differential_simulation(
        DifferentialSimulationCase(
            vhdl_sources=(generated,),
            vhdl_testbench=vhdl_tb,
            vhdl_top="tb_v2v",
            verilog_sources=(source,),
            verilog_testbench=verilog_tb,
            verilog_top="tb_v2v",
        ),
        tmp_path / "simulation",
        toolchain=TOOLS,
    )

    assert result.matched
    assert len(result.vhdl_trace) == trace_count


def _require_differential_tools() -> None:
    if TOOLS.differential_available:
        return
    pytest.skip(
        "Verilog to VHDL equivalence not run; missing external tools: "
        + ", ".join(TOOLS.missing_differential)
    )
