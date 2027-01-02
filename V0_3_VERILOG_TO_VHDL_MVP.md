# HDL-X v0.3.0-rc1 Verilog-2001 → VHDL-2008 MVP

## 1. Stable baseline and compatibility contract

v0.3 starts from the published `v0.2.0` commit
`f283854d2d059e1bc54174d7f9509430c984bbe7`. The published tag, Release,
wheel, SBOM and golden files are immutable historical artifacts. The working
candidate uses display version `0.3.0-rc1` and PEP 440 version `0.3.0rc1`; it is
published as the `v0.3.0-rc1` GitHub prerelease at commit
`6f49ffa849d49c5ef2e99ec460ec9f53774ada76`. Later workspace changes are
development work and do not replace the published artifacts.

The new path must preserve all of the following:

- VHDL → Verilog-2001 and SystemVerilog → Verilog-2001 output byte-for-byte;
- the public Canonical IR node classes, JSON fields and deprecated compatibility fields;
- `ConversionResult.design` as a Canonical `Design`;
- the existing `VerilogLowering`, `VerilogRenderIR`, renderer and generator facade;
- strict/best-effort policy: best-effort may omit only non-semantic trivia with a warning.

The first v0.3 slice does not require a Canonical IR schema extension. Target-only
decisions are carried by a separate VHDL render IR. If a later slice cannot remain
inside that contract, implementation must stop before changing the public schema.

## 2. Required architecture

```text
Verilog-2001 source
  → pyslang 11.0.0 SyntaxTree + Compilation
  → parser/slang private pure-Python Raw IR
  → VerilogAdapter
  → language-neutral Canonical RTL IR
  → VerilogToVhdl semantic boundary analysis
  → pipeline-owned VhdlLowering
  → VhdlRenderIR
  → VhdlRenderer + Jinja2 layout templates
  → VHDL-2008
  → real GHDL validation
```

pyslang objects may exist only inside `parser/slang`. Raw IR, Canonical IR,
semantic analysis, VHDL lowering and rendering must be recursively free of pyslang
types. Jinja2 receives already-lowered target structures and performs layout only.

## 3. Initial supported subset

- one source file containing one or more `module` declarations;
- ANSI Verilog-2001 ports and integral `parameter` declarations with defaults;
- `wire`, `reg`, `integer`, scalar and one-dimensional packed vectors;
- signed and unsigned packed vectors when operand signedness and sizing are provable;
- continuous `assign` without delay or strength;
- combinational `always @*`, `always @(*)` and simple explicit sensitivity lists;
- edge-triggered `always` with one clock and an optional asynchronous reset event;
- common synchronous/asynchronous, active-high/active-low reset forms;
- combinational blocking assignment and sequential nonblocking assignment;
- `if`/`else`, exact `case`/`default` and simple nested blocks;
- integral literals, index, slice, concatenation, ternary and the documented basic
  arithmetic, logical, comparison and shift operators;
- named or positional parameter and port connections;
- direct entity instantiation for modules available in the same design;
- simple static `for`/`if` generate after the base process/instance slice is green;
- Verilog comments that can be associated safely by parser-derived source spans.

The target uses `std_logic`, `unsigned`, `signed`, `integer`, `ieee.std_logic_1164`
and `ieee.numeric_std`. Verilog packed range direction is retained verbatim as VHDL
`to` or `downto`.

## 4. Assignment and process semantics

Combinational Verilog blocking assignments cannot be rendered as ordinary VHDL
signal assignments without changing read-after-write behavior. VHDL lowering must:

1. create one process-local persistent variable for every procedurally assigned
   signal in a combinational process;
2. rewrite reads and writes of those objects to the local variables;
3. use VHDL variable assignment (`:=`) inside the translated statements;
4. copy each local variable to its corresponding signal with `<=` at process end.

The persistent variable also preserves intentional latch state when a source branch
does not assign the object. Sequential nonblocking assignments map directly to VHDL
signal assignments inside the detected clock/reset process. The development
branch also accepts blocking scratch registers in top-level clocked processes
with nonblocking updates. Definitions are intersected at if/else and constant
case joins, including an implicit empty path for missing branches. Synchronous
and asynchronous reset bodies start with no inherited definitions, as does
the normal body. Each scratch must be
private, assigned as a whole and written before every read on that edge.
Process variables update immediately; signal reads still see the previous
value and the final scheduled write wins. Shared or mixed-target scratch
registers fail with `HDLX-V2V-SEQUENTIAL-BLOCKING` in both modes.

## 5. Conservative semantic boundaries

The following structures are unsafe in the initial MVP and must fail in strict and
best-effort modes with an `HDLX-V2V-*` diagnostic:

- non-ANSI ports, implicit nets or unsupported declaration dimensions;
- `initial`, `final`, delay/event/wait/testbench constructs, force/release and UDPs;
- functions/tasks, specify blocks, primitives, package/import and any include flow;
- multiple drivers, mixed continuous/procedural drivers and ambiguous process writes;
- tri-state/resolved-net behavior, drive strengths and charge/storage semantics;
- ordinary level-sensitive always blocks that cannot be proven combinational;
- mixed edge and level events, multiple clocks or ambiguous reset classification;
- sequential blocking outside the private scratch profile or combinational nonblocking;
- `casex`/`casez`, wildcard matching or target-dependent X optimism;
- implicit mixed sizing outside the direct vector assignment profile below,
  including division in mixed arithmetic and unsupported literal sizing;
- cross-file compilation units or unresolved external interfaces;
- unlabeled/case generate, if-generate with independently labeled else hierarchy,
  dynamic bounds or unsupported generate-local declarations.

Warnings are required for boundaries that preserve the declared synthesis structure
but not the complete language-level simulation model:

- `HDLX-V2V-TIME-ZERO`: VHDL sensitivity processes execute once at time zero;
- `HDLX-V2V-EDGE-META`: Verilog and VHDL edge functions differ for X/Z transitions;
- `HDLX-V2V-INITIAL-STATE`: Verilog `X` and VHDL `U` initial states are not identical;
- `HDLX-V2V-META-VALUE`: explicit X is representable but propagation is not declared
  cycle-for-cycle equivalent;
- `HDLX-V2V-UNSIZED-SIZING`: unsized integer rules and VHDL overload/target sizing
  are not declared generally equivalent.

Post-RC reset coverage hardening adds `HDLX-V2V-RESET-COVERAGE` when a reset
branch cannot be proven to assign every state object on every control path.
Both modes emit the warning without changing generated HDL. Whole-object writes
are tracked through blocks and if/case branch intersections; slice coverage is
not inferred. This is a write-coverage check, not proof that the assigned values
are known, independent of previous state, or simulation-equivalent.

## 6. Naming, hierarchy and comments

Verilog identifiers are case-sensitive; VHDL basic identifiers are not. VHDL
lowering therefore owns a deterministic, case-insensitive target allocator. It must
handle VHDL reserved words, illegal underscore placement, illegal characters and
collisions such as `Data` versus `data` without changing Canonical source names.
Named instance formals are rewritten using the referenced unit's target interface.

Source locations exposed by the new path remain 1-based. Slang source ranges are
copied into private Raw spans before parser objects are released. Comments are mapped
only to nodes with a safe source-span association; strict mode fails on the remainder,
while best-effort reports exactly which comments were omitted.

Driver identity is scoped to the declaration, not just its spelling. Sibling
generate locals and shadowed declarations remain distinct, while unshadowed
references to an ancestor declaration share its driver identity. Named and
positional output connections are independent drivers. Static bit and slice
intervals may coexist when disjoint. Combinational copy-back drives the whole
object. Replicated affine writes are checked in order of increasing absolute
stride. Each dimension must separate the full inner interval. Parameter strides
must match the inner span symbolically and have constant loop bounds. Holes
in the enclosing interval are not reused. Unproven overlaps fail in both modes.
Real GHDL/Icarus differential cases cover sibling scopes and shadowing.

### Development branch: vector widths and arithmetic

Named and positional overrides are substituted in the parent scope. Omitted
generics use child defaults in declaration order. Vector identifiers and slices
must match formal widths after affine normalization (+, −, constant factors);
otherwise conversion fails with `HDLX-V2V-PORT-WIDTH`. Slice endpoints with
identical symbolic coefficients can be ordered by their constant offsets.
External overrides must preserve valid nonempty ranges, direction and bounds
without integer overflow. This is not a solver for arbitrary parameter domains.

For continuous assignments between whole vector identifiers, including nested
addition and subtraction, any unsigned leaf makes the entire arithmetic tree
unsigned. Parentheses preserve evaluation order but do not truncate; an
intervening declared vector imposes its own width before the next assignment.
Otherwise widening sign-extends. Computing modulo the destination width keeps
exactly the low bits even for negative values; VHDL signed resize alone would
retain the original sign on narrowing. Destination signedness is applied last.
The differential gate compares 128 binary operand pairs and 16 inputs with
a non-default parent width. No X/Z equivalence is claimed.

Direct packed-vector products use full numeric_std product width and retain
low bits after extension. Mixed products and comparisons reinterpret both
operands as unsigned; comparisons return a scalar. Shift data is extended
before shifting, then truncated. Only signed arithmetic right shifts replicate
the sign. Shift counts are nonnegative decimal integers within the VHDL integer
range or static unsigned vectors up to 31 bits. Nested vector shifts/products
and sums use the maximum of destination and data widths, excluding count operands.
Products wrap at this width before subsequent shifts; final narrowing keeps low
bits. The operator profile assumes binary inputs, not X/Z propagation.

## 7. Verification gates

The implementation is accepted only when all of these are true:

- real pyslang parses every positive and negative Verilog fixture;
- generated VHDL is analyzed by real GHDL/libghdl in local integration tests;
- CI with standalone GHDL and Icarus runs compile/differential scenarios with zero
  test skips;
- combination, register, reset, signed arithmetic, parameter and instance scenarios
  have end-to-end coverage;
- v0.2 VHDL and SystemVerilog golden files have zero diff;
- full pytest, Ruff, compileall, pip check and isolated wheelhouse smoke pass;
- version metadata, SBOM and v0.3 release checklist remain synchronized.

The published RC passed the original Verilog→VHDL gate (`7/7 passed, 0 skipped`).
The development branch adds sibling and shadowed generate scopes and requires
`19/19 passed, 0 skipped`. The two scope cases compare all four binary input
combinations. Mixed instance/slice drivers and descending generated instances
each compare all 16 four-bit inputs.
Local frontend analysis alone does not establish trace equivalence.
The six randomized benches share seed `0xAD03`, four directed samples and
256 random samples. The clocked bench omits the first edge from comparison
to initialize the previous-value output (259 versus 260 arithmetic samples).

Formal v0.3.0 requires separate owner approval.
