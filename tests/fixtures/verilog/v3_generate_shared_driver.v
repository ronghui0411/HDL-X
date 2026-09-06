module V3SharedDriver #(parameter ENABLE = 1) (
    input wire a, b,
    output wire y
);
wire value;
assign y = value;
generate
    if (ENABLE) begin : g_left
        assign value = a;
    end
    if (ENABLE) begin : g_right
        assign value = b;
    end
endgenerate
endmodule
