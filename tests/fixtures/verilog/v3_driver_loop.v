module BitBuf(input wire a, output wire y);
    assign y = a;
endmodule

module LoopBus #(parameter WIDTH = 4) (
    input wire [WIDTH-1:0] a,
    output wire [WIDTH-1:0] y
);
    genvar i;
    generate
        for (i = WIDTH-1; i >= 0; i = i - 1) begin : g_bit
            wire local_bit;
            BitBuf u_bit(a[i], local_bit);
            assign y[i] = ~local_bit;
        end
    endgenerate
endmodule
