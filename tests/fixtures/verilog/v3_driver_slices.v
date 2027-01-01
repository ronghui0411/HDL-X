module PairBuf(input wire [1:0] a, output wire [1:0] y);
    assign y = a;
endmodule

module SplitBus #(parameter WIDTH = 4) (
    input wire [3:0] a,
    output wire [3:0] y
);
    PairBuf hi (.y(y[3:2]), .a(a[1:0]));
    assign y[1] = a[3];
    assign y[0] = a[2];
endmodule
