module V3SiblingScope #(parameter ENABLE = 1) (
    input wire a, b,
    output wire y, z
);
generate
    if (ENABLE) begin : g_left
        wire value;
        assign value = a;
        assign y = value;
    end
    if (ENABLE) begin : g_right
        wire value;
        assign value = b;
        assign z = value;
    end
endgenerate
endmodule
