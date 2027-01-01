module Half #(parameter N=3) (input wire [N-1:0] a, output wire [N-1:0] y);
    assign y = ~a;
endmodule

module SymbolicSplit #(parameter WIDTH=6) (
    input wire [WIDTH-1:0] a, output wire [WIDTH-1:0] y
);
    Half #(.N(WIDTH-2)) hi (.a(a[WIDTH-1:2]), .y(y[WIDTH-1:2]));
    Half #(2) lo (a[1:0], y[1:0]);
endmodule
