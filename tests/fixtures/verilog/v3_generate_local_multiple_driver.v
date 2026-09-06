module V3LocalMultipleDriver #(parameter ENABLE = 1) (
    input wire a, b,
    output wire y
);
generate
    if (ENABLE) begin : g_inner
        wire value;
        assign value = a;
        assign value = b;
        assign y = value;
    end
endgenerate
endmodule
