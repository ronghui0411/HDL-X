module V3ShadowScope #(parameter ENABLE = 1) (
    input wire a, b,
    output wire y, z
);
wire value;
assign value = a;
assign y = value;
generate
    if (ENABLE) begin : g_inner
        wire value;
        assign value = b;
        assign z = value;
    end
endgenerate
endmodule
