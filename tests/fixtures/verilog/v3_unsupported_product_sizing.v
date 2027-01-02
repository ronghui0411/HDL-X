module ProductSizing(input wire [7:0] a,b, output wire [3:0] y);
    assign y = (a + b) * a;
endmodule
